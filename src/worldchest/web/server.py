"""Loopback-only HTTP server and REST API for the WorldChest Parent Companion UI."""

from __future__ import annotations

import base64
import binascii
import contextlib
import html
import json
import re
import secrets
import shutil
import socket
import tempfile
import threading
from collections.abc import Callable, Iterator, Mapping, Sequence
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from worldchest.app.service import WorldChestService
from worldchest.brand import OFFICIAL_DISCLAIMER
from worldchest.domain.models import (
    BedrockVersion,
    ConsentRequiredError,
    DeviceAccessError,
    IntegrityMismatchError,
    SnapshotNotFoundError,
    UnsafeArchiveError,
    VersionIncompatibleError,
    WorldChestError,
)
from worldchest.web.ui import render_dashboard_html

_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost"})
_MAX_BODY_BYTES = 128 * 1024 * 1024
_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._\-]")
_CSRF_HEADER = "X-WorldChest-Token"
_UNEXPECTED_RUNTIME_ERRORS = (
    RuntimeError,
    LookupError,
    ArithmeticError,
    TypeError,
    AttributeError,
    AssertionError,
)


def _build_csp_header(script_nonce: str | None) -> str:
    script_directive = (
        f"script-src 'self' 'nonce-{script_nonce}'" if script_nonce else "script-src 'none'"
    )
    return (
        f"default-src 'self'; {script_directive}; "
        "style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
        "connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
    )


def _encode_xss_safe_json(payload: Mapping[str, object]) -> bytes:
    """Serialize JSON while neutralizing HTML markup chars as RFC 8259 Unicode escapes."""
    escaped = html.escape(json.dumps(payload, ensure_ascii=True), quote=False)
    safe_json = (
        escaped.replace("&lt;", "\\u003c").replace("&gt;", "\\u003e").replace("&amp;", "\\u0026")
    )
    return safe_json.encode("utf-8")


_VERIFY_ROUTE_RE = re.compile(r"^/api/snapshots/([^/]+)/verify$")
_CONFIRM_LOAD_ROUTE_RE = re.compile(r"^/api/receipts/([^/]+)/confirm-load$")
_MCWORLD_EXPORT_ROUTE_RE = re.compile(r"^/api/snapshots/([^/]+)/worlds/([^/]+)/mcworld$")


class _PayloadTooLargeError(Exception):
    """Raised when an HTTP request body exceeds _MAX_BODY_BYTES."""


class _ServerShuttingDownError(Exception):
    """Raised when a POST arrives while server_close is draining active mutations."""


class WorldChestHTTPServer(ThreadingHTTPServer):
    """Threaded loopback HTTP server carrying WorldChestService and CSRF token."""

    allow_reuse_address = True
    daemon_threads = True

    def __init__(
        self,
        server_address: tuple[str, int],
        service: WorldChestService,
        csrf_token: str,
    ) -> None:
        self.service = service
        self.csrf_token = csrf_token
        self._mutation_cond = threading.Condition()
        self._active_mutations = 0
        self._shutting_down = False
        super().__init__(server_address, WorldChestRequestHandler)

    @contextlib.contextmanager
    def track_mutation(self) -> Iterator[None]:
        """Track an in-flight POST request so graceful shutdown waits for completion."""
        with self._mutation_cond:
            if self._shutting_down:
                raise _ServerShuttingDownError(
                    "Server is shutting down; operation was not started."
                )
            self._active_mutations += 1
        try:
            yield
        finally:
            with self._mutation_cond:
                self._active_mutations -= 1
                if self._active_mutations == 0:
                    self._mutation_cond.notify_all()

    def server_close(self) -> None:
        """Drain any in-flight state-changing requests before closing the server socket."""
        with self._mutation_cond:
            self._shutting_down = True
            while self._active_mutations > 0:
                self._mutation_cond.wait()
        super().server_close()

    def server_bind(self) -> None:
        """Bind loopback socket directly without blocking on reverse DNS via getfqdn."""
        if self.allow_reuse_address and hasattr(socket, "SO_REUSEADDR"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.socket.bind(self.server_address)
        self.server_address = self.socket.getsockname()
        host, port = self.server_address[:2]
        self.server_name = str(host)
        self.server_port = int(port)

    def handle_error(self, request: object, client_address: object) -> None:
        """Suppress raw stderr tracebacks on socket disconnects to avoid path leakage."""
        _ = (request, client_address)


def _validate_loopback_host(host: str) -> str:
    normalized = host.strip().lower()
    if normalized not in _LOOPBACK_HOSTS:
        raise ValueError(f"WorldChest web server must bind to a loopback host only, got {host!r}")
    return normalized


def _effective_http_port(scheme: str, port: int | None) -> int | None:
    if port is not None:
        return port
    return 80 if scheme == "http" else None


def _is_allowed_origin(origin: str, port: int) -> bool:
    if "," in origin or any(ch.isspace() for ch in origin):
        return False
    try:
        parsed = urlsplit(origin)
        origin_port = _effective_http_port(parsed.scheme, parsed.port)
    except ValueError:
        return False
    hostname = (parsed.hostname or "").lower()
    return (
        parsed.scheme == "http"
        and hostname in _LOOPBACK_HOSTS
        and origin_port == port
        and parsed.path == ""
        and parsed.query == ""
        and parsed.fragment == ""
        and parsed.username is None
        and parsed.password is None
    )


def _is_allowed_referer(referer: str, port: int) -> bool:
    if "," in referer or any(ch.isspace() for ch in referer):
        return False
    try:
        parsed = urlsplit(referer)
        referer_port = _effective_http_port(parsed.scheme, parsed.port)
    except ValueError:
        return False
    hostname = (parsed.hostname or "").lower()
    return (
        parsed.scheme == "http"
        and hostname in _LOOPBACK_HOSTS
        and referer_port == port
        and parsed.username is None
        and parsed.password is None
    )


def _parse_body_length(raw_te: Sequence[str], raw_cl: Sequence[str]) -> int:
    if raw_te and raw_cl:
        raise ValueError(
            "Simultaneous Transfer-Encoding and Content-Length headers are not allowed"
        )
    if len(raw_te) > 1:
        raise ValueError("Multiple Transfer-Encoding headers are not allowed")
    if len(raw_te) == 1 and raw_te[0].strip().lower() != "identity":
        raise ValueError("Unsupported Transfer-Encoding; send a Content-Length header")
    if len(raw_cl) > 1:
        raise ValueError("Multiple Content-Length headers are not allowed")
    if not raw_cl:
        return 0
    cl_token = raw_cl[0].strip()
    if not cl_token or not cl_token.isascii() or not cl_token.isdigit():
        raise ValueError(f"Invalid Content-Length header: {raw_cl[0]!r}")
    return int(cl_token)


def _has_control_chars(value: str) -> bool:
    return any(ord(ch) < 32 or ord(ch) == 127 for ch in value)


def _decode_path_segment(raw_segment: str, label: str) -> str:
    decoded = unquote(raw_segment)
    if (
        not decoded
        or "/" in decoded
        or "\\" in decoded
        or _has_control_chars(decoded)
        or decoded in (".", "..")
    ):
        raise UnsafeArchiveError(f"Invalid {label} in request path: {raw_segment!r}")
    return decoded


def _safe_download_filename(world_id: str) -> str:
    cleaned = _SAFE_FILENAME_RE.sub("_", world_id).strip("._") or "world"
    return f"{cleaned}.mcworld"


def _error_status(exc: Exception) -> HTTPStatus:
    if isinstance(exc, ConsentRequiredError):
        return HTTPStatus.FORBIDDEN
    if isinstance(exc, VersionIncompatibleError):
        return HTTPStatus.CONFLICT
    if isinstance(exc, (IntegrityMismatchError, UnsafeArchiveError, ValueError)):
        return HTTPStatus.UNPROCESSABLE_ENTITY
    if isinstance(exc, SnapshotNotFoundError):
        return HTTPStatus.NOT_FOUND
    if isinstance(exc, DeviceAccessError):
        return HTTPStatus.BAD_GATEWAY
    if isinstance(exc, WorldChestError):
        return HTTPStatus.BAD_REQUEST
    return HTTPStatus.INTERNAL_SERVER_ERROR


def _parse_json_object(raw_body: bytes) -> dict[str, object]:
    if not raw_body:
        return {}
    try:
        text = raw_body.decode("utf-8")
        decoded: object = json.loads(text)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Invalid JSON request body: {exc}") from exc
    if not isinstance(decoded, dict):
        raise ValueError("JSON request body must be an object")
    return decoded


def _require_str(payload: Mapping[str, object], key: str, *, allow_empty: bool = False) -> str:
    value = payload.get(key)
    if not isinstance(value, str):
        raise ValueError(f"Field '{key}' must be a string")
    if not allow_empty and not value.strip():
        raise ValueError(f"Field '{key}' must not be empty")
    return value


def _optional_str(payload: Mapping[str, object], key: str) -> str | None:
    value = payload.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"Field '{key}' must be a string or null")
    return value


def _optional_bool(payload: Mapping[str, object], key: str, *, default: bool = False) -> bool:
    value = payload.get(key)
    if value is None:
        return default
    if not isinstance(value, bool):
        raise ValueError(f"Field '{key}' must be a boolean")
    return value


def _require_str_list(payload: Mapping[str, object], key: str) -> list[str]:
    value = payload.get(key)
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ValueError(f"Field '{key}' must be a list of strings")
    return list(value)


def _optional_str_list(payload: Mapping[str, object], key: str) -> list[str] | None:
    value = payload.get(key)
    if value is None:
        return None
    items = _require_str_list(payload, key)
    if not items:
        raise ValueError(f"Field '{key}' must not be empty when specified")
    return items


def _first_query_param(query: Mapping[str, list[str]], key: str) -> str | None:
    values = query.get(key)
    if not values:
        return None
    cleaned = values[0].strip()
    return cleaned or None


def _optional_query_bool(query: Mapping[str, list[str]], key: str) -> bool:
    raw = _first_query_param(query, key)
    if raw is None:
        return False
    lowered = raw.lower()
    if lowered in ("true", "1"):
        return True
    if lowered in ("false", "0"):
        return False
    raise ValueError(f"Query parameter '{key}' must be a boolean ('true' or 'false')")


def _decode_base64_archive(raw_b64: str) -> bytes:
    try:
        decoded = base64.b64decode(raw_b64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError(f"Field 'archive_base64' is not valid base64: {exc}") from exc
    if not decoded:
        raise ValueError("Uploaded .mcworld archive must not be empty")
    return decoded


class WorldChestRequestHandler(BaseHTTPRequestHandler):
    """HTTP request handler enforcing CSRF, Origin, CSP, and payload limits."""

    protocol_version = "HTTP/1.1"
    timeout = 30.0

    @property
    def _wc_server(self) -> WorldChestHTTPServer:
        if not isinstance(self.server, WorldChestHTTPServer):
            raise TypeError("Unexpected HTTP server type for WorldChestRequestHandler")
        return self.server

    def log_message(self, format: str, *args: object) -> None:
        """Suppress default stderr access logging to avoid leaking local identifiers."""
        _ = (format, args)

    def _apply_security_headers(self, *, script_nonce: str | None = None) -> None:
        self.send_header("Content-Security-Policy", _build_csp_header(script_nonce))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")

    def _send_html(self, html_bytes: bytes, *, script_nonce: str) -> None:
        self.send_response(int(HTTPStatus.OK))
        self._apply_security_headers(script_nonce=script_nonce)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(html_bytes)))
        self.end_headers()
        self.wfile.write(html_bytes)

    def _send_json(
        self,
        status: HTTPStatus,
        payload: Mapping[str, object],
        *,
        close_conn: bool = False,
    ) -> None:
        body_dict = dict(payload)
        body_dict["disclaimer"] = OFFICIAL_DISCLAIMER
        encoded = _encode_xss_safe_json(body_dict)
        self.send_response(int(status))
        self._apply_security_headers(script_nonce=None)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        if close_conn:
            self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(encoded)

    def _send_error_json(self, status: HTTPStatus, message: str, error_type: str) -> None:
        # Request bodies may be unread on error paths; close to avoid keep-alive poisoning.
        self.close_connection = True
        self._send_json(
            status,
            {"error": message, "error_type": error_type},
            close_conn=True,
        )

    def send_error(
        self,
        code: int,
        message: str | None = None,
        explain: str | None = None,
    ) -> None:
        """Override stdlib error HTML with JSON, security headers, and Connection: close."""
        _ = (message, explain)
        self.close_connection = True
        try:
            phrase = HTTPStatus(code).phrase
        except ValueError:
            phrase = "HTTP Error"
        encoded = _encode_xss_safe_json(
            {
                "error": phrase,
                "error_type": "HTTPError",
                "disclaimer": OFFICIAL_DISCLAIMER,
            }
        )
        omit_body = self.command == "HEAD" or code in (204, 304) or code < 200
        self.send_response(code)
        self._apply_security_headers(script_nonce=None)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", "0" if omit_body else str(len(encoded)))
        self.send_header("Connection", "close")
        self.end_headers()
        if not omit_body:
            self.wfile.write(encoded)

    def _read_request_body(self) -> bytes:
        raw_te = self.headers.get_all("Transfer-Encoding") or []
        raw_cl = self.headers.get_all("Content-Length") or []
        length = _parse_body_length(raw_te, raw_cl)
        if length > _MAX_BODY_BYTES:
            raise _PayloadTooLargeError(
                f"Request body exceeds maximum size of {_MAX_BODY_BYTES} bytes"
            )
        if length == 0:
            return b""
        data = self.rfile.read(length)
        if len(data) != length:
            raise ValueError("Truncated HTTP request body")
        return data

    def _reject_get_with_body(self) -> None:
        raw_te = self.headers.get_all("Transfer-Encoding") or []
        raw_cl = self.headers.get_all("Content-Length") or []
        if raw_te or _parse_body_length(raw_te, raw_cl) > 0:
            raise ValueError("GET requests must not include a request body")

    def _check_host_security(self) -> bool:
        host_headers = self.headers.get_all("Host") or []
        if len(host_headers) != 1 or "," in host_headers[0]:
            self._send_error_json(
                HTTPStatus.FORBIDDEN,
                "Forbidden Host header: localhost requests only.",
                "HostRejected",
            )
            return False
        bound_port = int(self._wc_server.server_address[1])
        allowed = {
            "127.0.0.1",
            f"127.0.0.1:{bound_port}",
            "localhost",
            f"localhost:{bound_port}",
        }
        if host_headers[0].strip().lower() not in allowed:
            self._send_error_json(
                HTTPStatus.FORBIDDEN,
                "Forbidden Host header: localhost requests only.",
                "HostRejected",
            )
            return False
        return True

    def _validate_origin_and_referer(self, bound_port: int) -> bool:
        origins = self.headers.get_all("Origin") or []
        if len(origins) > 1 or (
            len(origins) == 1 and not _is_allowed_origin(origins[0].strip(), bound_port)
        ):
            self._send_error_json(
                HTTPStatus.FORBIDDEN,
                "Cross-origin POST requests are rejected.",
                "OriginRejected",
            )
            return False
        if not origins:
            referers = self.headers.get_all("Referer") or []
            if len(referers) > 1 or (
                len(referers) == 1 and not _is_allowed_referer(referers[0].strip(), bound_port)
            ):
                self._send_error_json(
                    HTTPStatus.FORBIDDEN,
                    "Cross-origin POST requests are rejected.",
                    "OriginRejected",
                )
                return False
        return True

    def _check_post_security(self) -> bool:
        bound_port = int(self._wc_server.server_address[1])
        if not self._validate_origin_and_referer(bound_port):
            return False
        tokens = self.headers.get_all(_CSRF_HEADER) or []
        expected_token = self._wc_server.csrf_token
        if (
            len(tokens) != 1
            or "," in tokens[0]
            or not tokens[0]
            or not secrets.compare_digest(
                tokens[0].encode("utf-8"),
                expected_token.encode("utf-8"),
            )
        ):
            self._send_error_json(
                HTTPStatus.FORBIDDEN,
                f"Missing or invalid {_CSRF_HEADER} CSRF token.",
                "CsrfValidationError",
            )
            return False
        return True

    def _run_safely(self, handler: Callable[[], None]) -> None:
        try:
            handler()
        except _PayloadTooLargeError as exc:
            self._send_error_json(
                HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                str(exc),
                "PayloadTooLargeError",
            )
        except _ServerShuttingDownError as exc:
            self._send_error_json(
                HTTPStatus.SERVICE_UNAVAILABLE,
                str(exc),
                "ServerShuttingDownError",
            )
        except WorldChestError as exc:
            self._send_error_json(_error_status(exc), str(exc), type(exc).__name__)
        except ValueError as exc:
            self._send_error_json(HTTPStatus.UNPROCESSABLE_ENTITY, str(exc), "ValueError")
        except OSError as exc:
            self._send_error_json(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                f"Filesystem error: {exc.strerror or type(exc).__name__}",
                type(exc).__name__,
            )
        except _UNEXPECTED_RUNTIME_ERRORS as exc:
            self._send_error_json(_error_status(exc), "Internal server error.", type(exc).__name__)

    def do_GET(self) -> None:
        """Validate Host header and route GET requests for dashboard HTML and API reads."""
        if not self._check_host_security():
            return
        parsed = urlsplit(self.path)
        query = parse_qs(parsed.query)

        def _handle() -> None:
            self._reject_get_with_body()
            self._dispatch_get(parsed.path, query)

        self._run_safely(_handle)

    def do_POST(self) -> None:
        """Validate Host, Origin, and CSRF token before dispatching POST API requests."""
        if not self._check_host_security():
            return
        if not self._check_post_security():
            return
        parsed = urlsplit(self.path)
        query = parse_qs(parsed.query)

        def _handle() -> None:
            with self._wc_server.track_mutation():
                self._dispatch_post(parsed.path, query)

        self._run_safely(_handle)

    def _dispatch_get(self, path: str, query: Mapping[str, list[str]]) -> None:
        if path == "/":
            nonce = secrets.token_urlsafe(16)
            html_bytes = render_dashboard_html(self._wc_server.csrf_token, csp_nonce=nonce).encode(
                "utf-8"
            )
            self._send_html(html_bytes, script_nonce=nonce)
            return
        if path == "/api/status":
            self._send_json(HTTPStatus.OK, self._wc_server.service.get_status())
            return
        if path == "/api/adb/doctor":
            serial = _first_query_param(query, "serial")
            diagnoses = self._wc_server.service.diagnose_adb(serial=serial)
            self._send_json(HTTPStatus.OK, {"devices": [item.to_dict() for item in diagnoses]})
            return
        if path == "/api/snapshots":
            snapshots = self._wc_server.service.list_snapshots()
            self._send_json(HTTPStatus.OK, {"snapshots": [item.to_dict() for item in snapshots]})
            return
        if path == "/api/snapshots/diff":
            from_id = _first_query_param(query, "from")
            to_id = _first_query_param(query, "to")
            if from_id is None or to_id is None:
                raise ValueError("Query parameters 'from' and 'to' are required")
            report = self._wc_server.service.diff_snapshots(from_id, to_id)
            self._send_json(HTTPStatus.OK, report.to_dict())
            return
        if path == "/api/receipts":
            receipts = self._wc_server.service.list_receipts()
            self._send_json(HTTPStatus.OK, {"receipts": [item.to_dict() for item in receipts]})
            return
        export_match = _MCWORLD_EXPORT_ROUTE_RE.match(path)
        if export_match is not None:
            snapshot_id = _decode_path_segment(export_match.group(1), "snapshot_id")
            world_id = _decode_path_segment(export_match.group(2), "world_id")
            self._handle_mcworld_export(snapshot_id, world_id, query)
            return
        self._send_error_json(HTTPStatus.NOT_FOUND, "Requested route was not found.", "NotFound")

    def _dispatch_post(self, path: str, query: Mapping[str, list[str]]) -> None:
        exact_handlers: dict[str, Callable[[], None]] = {
            "/api/consent": self._handle_consent,
            "/api/adb/pair": self._handle_adb_pair,
            "/api/scan": self._handle_scan,
            "/api/audit": self._handle_audit,
            "/api/backup": self._handle_backup,
            "/api/restore": self._handle_restore,
            "/api/vault/verify": self._handle_verify_vault,
        }
        if path == "/api/mcworld/import":
            self._handle_mcworld_import(query)
            return
        exact_handler = exact_handlers.get(path)
        if exact_handler is not None:
            exact_handler()
            return
        verify_match = _VERIFY_ROUTE_RE.match(path)
        if verify_match is not None:
            snapshot_id = _decode_path_segment(verify_match.group(1), "snapshot_id")
            self._handle_verify_snapshot(snapshot_id)
            return
        confirm_match = _CONFIRM_LOAD_ROUTE_RE.match(path)
        if confirm_match is not None:
            receipt_id = _decode_path_segment(confirm_match.group(1), "receipt_id")
            self._handle_confirm_load(receipt_id)
            return
        self._send_error_json(HTTPStatus.NOT_FOUND, "Requested route was not found.", "NotFound")

    def _handle_consent(self) -> None:
        payload = _parse_json_object(self._read_request_body())
        if _optional_bool(payload, "revoke", default=False):
            self._wc_server.service.revoke_consent()
            self._send_json(HTTPStatus.OK, {"revoked": True, "consent": None})
            return
        confirmed = _optional_bool(payload, "guardian_confirmed_adult", default=False)
        label = _optional_str(payload, "guardian_label") or ""
        record = self._wc_server.service.grant_consent(
            guardian_confirmed_adult=confirmed,
            guardian_label=label,
        )
        self._send_json(HTTPStatus.OK, {"revoked": False, "consent": record.to_dict()})

    def _handle_adb_pair(self) -> None:
        payload = _parse_json_object(self._read_request_body())
        host_port = _require_str(payload, "host_port")
        pairing_code = _require_str(payload, "pairing_code")
        connect_host_port = _optional_str(payload, "connect_host_port")
        result = self._wc_server.service.pair_adb_wireless(
            host_port,
            pairing_code,
            connect_host_port=connect_host_port,
        )
        self._send_json(HTTPStatus.OK, result)

    def _handle_scan(self) -> None:
        payload = _parse_json_object(self._read_request_body())
        source_kind = _require_str(payload, "source_kind")
        source_target = _require_str(payload, "source_path_or_serial")
        result = self._wc_server.service.scan_source(
            source_kind=source_kind,
            source_path_or_serial=source_target,
        )
        self._send_json(HTTPStatus.OK, result)

    def _handle_audit(self) -> None:
        payload = _parse_json_object(self._read_request_body())
        source_kind = _require_str(payload, "source_kind")
        target_key = (
            "source_path_or_serial"
            if "source_path_or_serial_or_id" not in payload and "source_path_or_serial" in payload
            else "source_path_or_serial_or_id"
        )
        source_target = _require_str(payload, target_key)
        target_version = BedrockVersion.from_optional_raw(payload.get("target_version"))
        result = self._wc_server.service.audit_library(
            source_kind=source_kind,
            source_path_or_serial_or_id=source_target,
            target_version=target_version,
        )
        self._send_json(HTTPStatus.OK, result)

    def _handle_backup(self) -> None:
        payload = _parse_json_object(self._read_request_body())
        source_kind = _require_str(payload, "source_kind")
        source_target = _require_str(payload, "source_path_or_serial")
        note = _optional_str(payload, "note") or ""
        include_media = _optional_bool(payload, "include_media", default=False)
        source_version = BedrockVersion.from_optional_raw(payload.get("source_version"))
        world_ids = _optional_str_list(payload, "world_ids")

        if source_kind == "folder":
            manifest = self._wc_server.service.backup_from_folder(
                Path(source_target),
                note=note,
                include_media=include_media,
                source_version=source_version,
                world_ids=world_ids,
            )
        elif source_kind == "adb":
            if source_version is not None:
                raise ValueError(
                    "Field 'source_version' is only supported when source_kind is 'folder'"
                )
            manifest = self._wc_server.service.backup_from_adb(
                source_target,
                note=note,
                include_media=include_media,
                world_ids=world_ids,
            )
        else:
            raise WorldChestError(f"Unsupported backup source kind: {source_kind!r}")
        self._send_json(HTTPStatus.OK, {"snapshot": manifest.to_dict()})

    def _handle_verify_snapshot(self, snapshot_id: str) -> None:
        _ = self._read_request_body()
        errors = self._wc_server.service.verify_snapshot(snapshot_id)
        self._send_json(
            HTTPStatus.OK,
            {"snapshot_id": snapshot_id, "ok": len(errors) == 0, "errors": errors},
        )

    def _handle_verify_vault(self) -> None:
        _ = self._read_request_body()
        report = self._wc_server.service.verify_vault()
        self._send_json(HTTPStatus.OK, report)

    def _handle_mcworld_import(self, query: Mapping[str, list[str]]) -> None:
        raw_content_type = self.headers.get("Content-Type", "")
        media_type = raw_content_type.split(";", 1)[0].strip().lower()
        body = self._read_request_body()
        if media_type == "application/octet-stream":
            if not body:
                raise ValueError("Uploaded .mcworld archive must not be empty")
            archive_bytes = body
            filename = _first_query_param(query, "filename") or "upload.mcworld"
            world_id = _first_query_param(query, "world_id")
            note = _first_query_param(query, "note") or ""
        else:
            payload = _parse_json_object(body)
            filename = _optional_str(payload, "filename") or "upload.mcworld"
            archive_bytes = _decode_base64_archive(_require_str(payload, "archive_base64"))
            world_id = _optional_str(payload, "world_id")
            note = _optional_str(payload, "note") or ""

        manifest = self._wc_server.service.import_mcworld_bytes(
            archive_bytes,
            filename=filename,
            world_id=world_id,
            note=note,
        )
        self._send_json(HTTPStatus.OK, {"snapshot": manifest.to_dict()})

    def _handle_mcworld_export(
        self,
        snapshot_id: str,
        world_id: str,
        query: Mapping[str, list[str]],
    ) -> None:
        raw_target_ver = _first_query_param(query, "target_version")
        target_version = (
            BedrockVersion.parse(raw_target_ver) if raw_target_ver is not None else None
        )
        override_param = (
            "allow_version_override"
            if _first_query_param(query, "allow_version_override") is not None
            else "allow_downgrade"
        )
        allow_override = _optional_query_bool(query, override_param)
        with tempfile.TemporaryDirectory(prefix="worldchest-export-") as tmp_dir:
            output_path = Path(tmp_dir) / _safe_download_filename(world_id)
            exported_path = self._wc_server.service.export_mcworld(
                snapshot_id,
                world_id,
                output_path,
                target_version=target_version,
                allow_version_override=allow_override,
            )
            file_size = exported_path.stat().st_size
            disposition = f'attachment; filename="{_safe_download_filename(world_id)}"'
            self.send_response(int(HTTPStatus.OK))
            self._apply_security_headers()
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(file_size))
            self.send_header("Content-Disposition", disposition)
            self.end_headers()
            with exported_path.open("rb") as handle:
                shutil.copyfileobj(handle, self.wfile)

    def _handle_restore(self) -> None:
        payload = _parse_json_object(self._read_request_body())
        snapshot_id = _require_str(payload, "snapshot_id")
        target_kind = _require_str(payload, "target_kind")
        target_path = _require_str(payload, "target_path_or_serial")
        world_ids = _optional_str_list(payload, "world_ids")
        target_version = BedrockVersion.from_optional_raw(payload.get("target_version"))
        allow_override = _optional_bool(payload, "allow_version_override", default=False)
        receipt, compat_report = self._wc_server.service.restore_snapshot_with_report(
            snapshot_id,
            target_kind=target_kind,
            target_path_or_serial=target_path,
            world_ids=world_ids,
            target_version=target_version,
            allow_version_override=allow_override,
        )
        warnings = self._wc_server.service.compatibility_warnings(compat_report)
        self._send_json(
            HTTPStatus.OK,
            {
                "receipt": receipt.to_dict(),
                "compatibility_fully_verified": compat_report.fully_verified,
                "compatibility_warnings": warnings,
                "downgrade_override_used": bool(allow_override and not compat_report.compatible),
            },
        )

    def _handle_confirm_load(self, receipt_id: str) -> None:
        payload = _parse_json_object(self._read_request_body())
        verified_world_ids = _require_str_list(payload, "verified_world_ids")
        replace = _optional_bool(payload, "replace", default=False)
        receipt = self._wc_server.service.confirm_in_game_load(
            receipt_id, verified_world_ids, replace=replace
        )
        self._send_json(HTTPStatus.OK, {"receipt": receipt.to_dict()})


def create_server(
    service: WorldChestService,
    host: str = "127.0.0.1",
    port: int = 8765,
    *,
    csrf_token: str | None = None,
) -> tuple[ThreadingHTTPServer, str]:
    """Create a loopback-locked ThreadingHTTPServer and return (server, csrf_token)."""
    validated_host = _validate_loopback_host(host)
    if csrf_token is None:
        token = secrets.token_urlsafe(32)
    else:
        if not csrf_token.strip():
            raise ValueError("CSRF token must not be empty")
        token = csrf_token
    server = WorldChestHTTPServer((validated_host, port), service, token)
    return server, token
