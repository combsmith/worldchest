"""End-to-end tests against a live loopback WorldChest HTTP server and vault."""

from __future__ import annotations

import base64
import http.client
import json
import re
import threading
import zipfile
from collections.abc import Iterator
from contextlib import contextmanager
from io import BytesIO
from pathlib import Path

import pytest

from worldchest.adapters.adb import FakeAdbDevice, FakeAdbRunner
from worldchest.app.service import WorldChestService
from worldchest.brand import OFFICIAL_DISCLAIMER, PUBLISHER_NAME, SUPPORT_EMAIL
from worldchest.domain.nbt import build_bedrock_level_dat, parse_bedrock_level_dat
from worldchest.web.server import create_server

pytestmark = pytest.mark.e2e


@contextmanager
def _live_server(
    vault_dir: Path,
    *,
    devices: list[FakeAdbDevice] | None = None,
) -> Iterator[tuple[int, str, FakeAdbRunner]]:
    runner = FakeAdbRunner(devices or [])
    service = WorldChestService(vault_dir, adb_runner=runner)
    server, csrf_token = create_server(service, host="127.0.0.1", port=0)
    bound_port = int(server.server_address[1])
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield bound_port, csrf_token, runner
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5.0)


def _request(
    port: int,
    method: str,
    path: str,
    *,
    body: bytes | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict[str, str], bytes]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        conn.request(method, path, body=body, headers=headers or {})
        resp = conn.getresponse()
        raw = resp.read()
        resp_headers = {k.lower(): v for k, v in resp.getheaders()}
        return resp.status, resp_headers, raw
    finally:
        conn.close()


def _as_dict(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    return value


def _post_json(
    port: int,
    path: str,
    payload: dict[str, object],
    *,
    header_value: str | None = None,
    origin: str | None = None,
) -> tuple[int, dict[str, str], dict[str, object]]:
    headers = {"Content-Type": "application/json"}
    if header_value is not None:
        headers["X-WorldChest-Token"] = header_value
    if origin is not None:
        headers["Origin"] = origin
    status, resp_headers, raw = _request(
        port,
        "POST",
        path,
        body=json.dumps(payload).encode("utf-8"),
        headers=headers,
    )
    return status, resp_headers, _as_dict(json.loads(raw.decode("utf-8")))


def _build_mcworld_bytes(
    *,
    level_name: str,
    min_version: tuple[int, ...] = (26, 70, 0, 0, 0),
    extra_entries: dict[str, bytes] | None = None,
) -> bytes:
    buf = BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "level.dat",
            build_bedrock_level_dat(level_name=level_name, min_compatible_version=min_version),
        )
        zf.writestr("levelname.txt", level_name.encode("utf-8"))
        zf.writestr("db/000001.ldb", b"immutable-ldb-bytes-" + level_name.encode("utf-8"))
        for name, data in (extra_entries or {}).items():
            zf.writestr(name, data)
    return buf.getvalue()


def _assert_security_headers(
    headers: dict[str, str],
    *,
    expect_script_nonce: bool = False,
) -> str | None:
    csp = headers["content-security-policy"]
    assert "default-src 'self'" in csp
    assert "connect-src 'self'" in csp
    assert "frame-ancestors 'none'" in csp
    assert "base-uri 'none'" in csp
    assert "form-action 'self'" in csp
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["x-frame-options"] == "DENY"
    assert headers["cache-control"] == "no-store"
    assert headers["referrer-policy"] == "no-referrer"
    script_match = re.search(r"script-src ([^;]+)", csp)
    assert script_match is not None
    script_src = script_match.group(1)
    assert "'unsafe-inline'" not in script_src
    if expect_script_nonce:
        nonce_match = re.search(r"'nonce-([A-Za-z0-9_\-]+)'", script_src)
        assert nonce_match is not None
        return nonce_match.group(1)
    assert "'none'" in script_src
    return None


def test_dashboard_html_disclosures_headers_and_testids(tmp_path: Path) -> None:
    # Functional requirement: Dashboard serves compliant copy, CSRF meta, CSP nonce, and test IDs.
    with _live_server(tmp_path / "vault") as (port, csrf_token, _runner):
        status, headers, raw = _request(port, "GET", "/")
        assert status == 200
        assert headers["content-type"].startswith("text/html")
        nonce1 = _assert_security_headers(headers, expect_script_nonce=True)
        assert nonce1 is not None

        page = raw.decode("utf-8")
        assert f'<script nonce="{nonce1}">' in page
        assert "replace: true" in page
        assert "Cleared in-game load confirmations" in page
        assert "compatibility_warnings" in page
        assert "Failed to load" in page
        assert "[OK] Snapshot checksums verified & files copied" in page
        assert "Vault snapshot checksums are verified before copying" in page
        assert OFFICIAL_DISCLAIMER in page
        assert PUBLISHER_NAME in page
        assert SUPPORT_EMAIL in page
        meta_match = re.search(
            r'<meta name="worldchest-csrf-token" content="([^"]+)">',
            page,
        )
        assert meta_match is not None
        assert meta_match.group(1) == csrf_token

        status2, headers2, _raw2 = _request(port, "GET", "/")
        assert status2 == 200
        nonce2 = _assert_security_headers(headers2, expect_script_nonce=True)
        assert nonce2 is not None and nonce2 != nonce1

        for testid in (
            "official-disclaimer",
            "publisher-footer",
            "consent-form",
            "adult-confirm-checkbox",
            "guardian-label-input",
            "grant-consent-btn",
            "revoke-consent-btn",
            "status-summary",
            "device-wizard",
            "backup-form",
            "backup-btn",
            "snapshots-list",
            "restore-form",
            "load-verification-list",
            "status-live-region",
        ):
            assert f'data-testid="{testid}"' in page

        assert "innerHTML" not in page


def test_security_boundaries_bind_csrf_origin_and_consent(tmp_path: Path) -> None:
    # Functional requirement: Reject non-loopback binds, missing CSRF, bad Origin, and pre-consent.
    vault_dir = tmp_path / "vault"
    service = WorldChestService(vault_dir, adb_runner=FakeAdbRunner())
    all_interfaces = ".".join(("0", "0", "0", "0"))
    blank_value = " " * 3
    with pytest.raises(ValueError, match="loopback"):
        create_server(service, host=all_interfaces, port=0)
    with pytest.raises(ValueError, match="loopback"):
        create_server(service, host="192.168.1.50", port=0)
    with pytest.raises(ValueError, match="CSRF"):
        create_server(service, host="127.0.0.1", port=0, csrf_token=blank_value)

    with _live_server(vault_dir) as (port, csrf_token, _runner):
        # Missing token -> 403
        status, headers, data = _post_json(
            port,
            "/api/consent",
            {"guardian_confirmed_adult": True, "guardian_label": "Parent"},
            header_value=None,
        )
        assert status == 403
        _assert_security_headers(headers)
        assert data["disclaimer"] == OFFICIAL_DISCLAIMER

        # Wrong token -> 403
        bad_header = "-".join(("invalid", "header"))
        status, _h, _d = _post_json(
            port,
            "/api/consent",
            {"guardian_confirmed_adult": True, "guardian_label": "Parent"},
            header_value=bad_header,
        )
        assert status == 403

        # Cross-site Origin -> 403
        status, _h, _d = _post_json(
            port,
            "/api/consent",
            {"guardian_confirmed_adult": True, "guardian_label": "Parent"},
            header_value=csrf_token,
            origin="https://evil.example",
        )
        assert status == 403

        # DNS-rebinding Host header -> 403 on GET /, GET /api/snapshots, and POST /api/consent.
        rebind_host = f"evil.example:{port}"
        for method, path, body, hdrs in (
            ("GET", "/", None, {"Host": rebind_host}),
            ("GET", "/api/snapshots", None, {"Host": rebind_host}),
            (
                "POST",
                "/api/consent",
                json.dumps({"guardian_confirmed_adult": True, "guardian_label": "Parent"}).encode(),
                {
                    "Host": rebind_host,
                    "X-WorldChest-Token": csrf_token,
                    "Content-Type": "application/json",
                },
            ),
        ):
            status, _h, raw = _request(port, method, path, body=body, headers=hdrs)
            assert status == 403
            err_body = json.loads(raw.decode("utf-8"))
            assert err_body["error_type"] == "HostRejected"
            assert csrf_token not in raw.decode("utf-8")

        # Same-origin loopback with valid token works; backup before consent -> 403.
        status, _h, backup_err = _post_json(
            port,
            "/api/backup",
            {"source_kind": "folder", "source_path_or_serial": str(tmp_path)},
            header_value=csrf_token,
            origin=f"http://127.0.0.1:{port}",
        )
        assert status == 403
        assert backup_err["error_type"] == "ConsentRequiredError"
        assert not (vault_dir / "snapshots").exists()

        # Declared body exceeding 128 MiB -> 413 without allocating payload.
        status, _h, raw = _request(
            port,
            "POST",
            "/api/consent",
            body=b"",
            headers={
                "X-WorldChest-Token": csrf_token,
                "Content-Length": str(200 * 1024 * 1024),
            },
        )
        assert status == 413
        assert json.loads(raw.decode("utf-8"))["error_type"] == "PayloadTooLargeError"


def test_full_parent_http_round_trip(tmp_path: Path) -> None:
    # Functional requirement: Complete consent, ADB doctor/pair/scan/backup, .mcworld import/export,
    # Android 15 restore, and Criterion (c) in-game load confirmation over live HTTP.
    vault_dir = tmp_path / "vault"
    src_dev = FakeAdbDevice(
        serial="SRC-S22",
        model="SM-S901U",
        android_release="14",
        minecraft_version="26.70.0",
        files={
            "minecraftWorlds/worldA/level.dat": build_bedrock_level_dat(
                level_name="Sky Base", min_compatible_version=(26, 70, 0, 0, 0)
            ),
            "minecraftWorlds/worldA/db/000010.ldb": b"chunk-table-alpha",
            "minecraftWorlds/worldA/db/LOCK": b"runtime-lock",
            "minecraftWorlds/worldB/level.dat": build_bedrock_level_dat(
                level_name="My World", min_compatible_version=(26, 70, 0, 0, 0)
            ),
            "ud123456.dat": b"smart-switch-crash-risk",
            "minecraftpe/options.txt": b"crash-settings",
            "archive.zip": b"stale-bundle",
            "resource_packs/rp1/manifest.json": b"marketplace-asset",
        },
    )
    dst_dev = FakeAdbDevice(
        serial="DST-S24",
        model="SM-S921U",
        android_release="15",
        minecraft_version="26.70.0",
        games_locked_owner_only=True,
        files={"minecraftWorlds/oldPlaceholder/level.dat": b"old-data"},
    )

    with _live_server(vault_dir, devices=[src_dev, dst_dev]) as (port, token, runner):
        # 1. Grant consent and inspect status.
        status, _h, consent_res = _post_json(
            port,
            "/api/consent",
            {"guardian_confirmed_adult": True, "guardian_label": "Parent Test"},
            header_value=token,
        )
        assert status == 200
        assert consent_res["revoked"] is False

        status, _h, raw = _request(port, "GET", "/api/status")
        assert status == 200
        status_json = json.loads(raw.decode("utf-8"))
        assert status_json["consent"]["guardian_label"] == "Parent Test"

        # 2. Doctor & wireless pair.
        status, _h, raw = _request(port, "GET", "/api/adb/doctor?serial=SRC-S22")
        assert status == 200
        doc = json.loads(raw.decode("utf-8"))
        assert doc["devices"][0]["world_count"] == 2

        status, _h, pair_res = _post_json(
            port,
            "/api/adb/pair",
            {
                "host_port": "192.168.1.20:37123",
                "pairing_code": "123456",
                "connect_host_port": "192.168.1.20:41235",
            },
            header_value=token,
        )
        assert status == 200
        assert "192.168.1.20:37123" in runner.paired_hosts
        assert "192.168.1.20:41235" in runner.connected_hosts
        assert "Successfully paired" in str(pair_res["pair_output"])

        # 3. Scan & backup from ADB (excluding crash/Marketplace files).
        status, _h, scan_res = _post_json(
            port,
            "/api/scan",
            {"source_kind": "adb", "source_path_or_serial": "SRC-S22"},
            header_value=token,
        )
        assert status == 200
        assert scan_res["world_count"] == 2
        assert scan_res["prunable_world_ids"] == ["worldB"]

        status, _h, backup_res = _post_json(
            port,
            "/api/backup",
            {"source_kind": "adb", "source_path_or_serial": "SRC-S22", "note": "pre-upgrade"},
            header_value=token,
        )
        assert status == 200
        snap = backup_res["snapshot"]
        assert isinstance(snap, dict)
        snap_id = str(snap["snapshot_id"])
        saved_paths = {entry["relative_path"] for entry in snap["files"]}
        assert "minecraftWorlds/worldA/level.dat" in saved_paths
        assert "minecraftWorlds/worldA/db/000010.ldb" in saved_paths
        assert "ud123456.dat" not in saved_paths
        assert "minecraftpe/options.txt" not in saved_paths
        assert "archive.zip" not in saved_paths
        assert "minecraftWorlds/worldA/db/LOCK" not in saved_paths
        assert "resource_packs/rp1/manifest.json" not in saved_paths

        # 4. Import .mcworld via base64 JSON and raw octet-stream.
        b64_archive = _build_mcworld_bytes(level_name="Sky Import JSON")
        status, _h, imp_json = _post_json(
            port,
            "/api/mcworld/import",
            {
                "filename": "sky-json.mcworld",
                "archive_base64": base64.b64encode(b64_archive).decode("ascii"),
                "world_id": "impJson1",
                "note": "json import",
            },
            header_value=token,
        )
        assert status == 200
        imp_json_snap = _as_dict(imp_json["snapshot"])
        assert isinstance(imp_json_snap["worlds"], list)
        assert imp_json_snap["worlds"][0]["world_id"] == "impJson1"

        bin_archive = _build_mcworld_bytes(level_name="Sky Import Binary")
        status, _h, raw = _request(
            port,
            "POST",
            "/api/mcworld/import?filename=sky-bin.mcworld&world_id=impBin1&note=bin",
            body=bin_archive,
            headers={
                "X-WorldChest-Token": token,
                "Content-Type": "application/octet-stream",
            },
        )
        assert status == 200
        imp_bin = json.loads(raw.decode("utf-8"))
        assert imp_bin["snapshot"]["worlds"][0]["world_id"] == "impBin1"

        # 5. List snapshots & download .mcworld export.
        status, _h, raw = _request(port, "GET", "/api/snapshots")
        assert status == 200
        assert len(json.loads(raw.decode("utf-8"))["snapshots"]) == 3

        status, dl_headers, dl_bytes = _request(
            port, "GET", f"/api/snapshots/{snap_id}/worlds/worldA/mcworld"
        )
        assert status == 200
        assert dl_headers["content-type"] == "application/octet-stream"
        assert 'filename="worldA.mcworld"' in dl_headers["content-disposition"]
        with zipfile.ZipFile(BytesIO(dl_bytes), mode="r") as zf:
            parsed = parse_bedrock_level_dat(zf.read("level.dat"))
            assert parsed["LevelName"] == "Sky Base"

        # 6. Restore onto locked Android 15 device & verify staging backup + files.
        status, _h, restore_res = _post_json(
            port,
            "/api/restore",
            {
                "snapshot_id": snap_id,
                "target_kind": "adb",
                "target_path_or_serial": "DST-S24",
            },
            header_value=token,
        )
        assert status == 200
        receipt = restore_res["receipt"]
        assert isinstance(receipt, dict)
        receipt_id = str(receipt["receipt_id"])
        staged_path = str(receipt["staged_backup_path"])
        assert dst_dev.force_stopped is True
        assert staged_path in dst_dev.staged_games_dirs
        assert "minecraftWorlds/worldA/level.dat" in dst_dev.files
        assert "minecraftWorlds/worldA/db/000010.ldb" in dst_dev.files

        # 7. Confirm Criterion (c) in-game load and inspect persisted receipt on disk.
        status, _h, confirm_res = _post_json(
            port,
            f"/api/receipts/{receipt_id}/confirm-load",
            {"verified_world_ids": ["worldA", "worldB"]},
            header_value=token,
        )
        assert status == 200
        confirm_receipt = _as_dict(confirm_res["receipt"])
        assert confirm_receipt["verified_world_ids"] == ["worldA", "worldB"]

        receipt_file = vault_dir / "receipts" / f"{receipt_id}.json"
        assert receipt_file.is_file()
        persisted = json.loads(receipt_file.read_text(encoding="utf-8"))
        assert persisted["verified_world_ids"] == ["worldA", "worldB"]

        status, _h, raw = _request(port, "GET", "/api/receipts")
        assert status == 200
        assert json.loads(raw.decode("utf-8"))["receipts"][0]["receipt_id"] == receipt_id


def test_error_paths_version_conflict_zip_slip_and_tamper_detection(tmp_path: Path) -> None:
    # Functional requirement: Return 409 on version mismatch, 404 unknown, 422 zip-slip/bad JSON,
    # and detect tampered vault blobs on verify.
    vault_dir = tmp_path / "vault"
    src_dir = tmp_path / "src_mojang"
    world_dir = src_dir / "minecraftWorlds" / "futureWorld"
    world_dir.mkdir(parents=True)
    (world_dir / "level.dat").write_bytes(
        build_bedrock_level_dat(
            level_name="Future Build",
            min_compatible_version=(27, 0, 0, 0, 0),
        )
    )
    restore_dir = tmp_path / "restore_target"

    with _live_server(vault_dir) as (port, token, _runner):
        status, _h, _res = _post_json(
            port,
            "/api/consent",
            {"guardian_confirmed_adult": True, "guardian_label": "Parent Test"},
            header_value=token,
        )
        assert status == 200

        # Backup newer world from local folder.
        status, _h, backup_res = _post_json(
            port,
            "/api/backup",
            {
                "source_kind": "folder",
                "source_path_or_serial": str(src_dir),
                "source_version": "27.0",
            },
            header_value=token,
        )
        assert status == 200
        snap = backup_res["snapshot"]
        assert isinstance(snap, dict)
        snap_id = str(snap["snapshot_id"])
        blob_hash = str(snap["files"][0]["content_hash"])

        # 409 on newer-to-older version mismatch without override.
        status, _h, conflict = _post_json(
            port,
            "/api/restore",
            {
                "snapshot_id": snap_id,
                "target_kind": "folder",
                "target_path_or_serial": str(restore_dir),
                "target_version": "26.70",
            },
            header_value=token,
        )
        assert status == 409
        assert conflict["error_type"] == "VersionIncompatibleError"

        # 200 when parent explicitly overrides.
        status, _h, override_ok = _post_json(
            port,
            "/api/restore",
            {
                "snapshot_id": snap_id,
                "target_kind": "folder",
                "target_path_or_serial": str(restore_dir),
                "target_version": "26.70",
                "allow_version_override": True,
            },
            header_value=token,
        )
        assert status == 200
        assert (restore_dir / "minecraftWorlds" / "futureWorld" / "level.dat").is_file()
        assert _as_dict(override_ok["receipt"])["snapshot_id"] == snap_id

        # 404 on unknown snapshot and unknown routes.
        status, _h, not_found = _post_json(
            port, "/api/snapshots/does-not-exist/verify", {}, header_value=token
        )
        assert status == 404
        assert not_found["error_type"] == "SnapshotNotFoundError"

        status, _h, _raw = _request(port, "GET", "/api/does-not-exist")
        assert status == 404

        status, _h, _missing_post = _post_json(port, "/api/does-not-exist", {}, header_value=token)
        assert status == 404

        # 422 on zip-slip malicious .mcworld upload.
        evil_zip = _build_mcworld_bytes(
            level_name="Bad Zip",
            extra_entries={"../../evil.txt": b"escape"},
        )
        status, _h, zip_err = _post_json(
            port,
            "/api/mcworld/import",
            {
                "filename": "evil.mcworld",
                "archive_base64": base64.b64encode(evil_zip).decode("ascii"),
            },
            header_value=token,
        )
        assert status == 422
        assert zip_err["error_type"] == "UnsafeArchiveError"

        # 422 on invalid JSON body.
        status, _h, raw = _request(
            port,
            "POST",
            "/api/scan",
            body=b"{not-valid-json",
            headers={
                "X-WorldChest-Token": token,
                "Content-Type": "application/json",
            },
        )
        assert status == 422
        assert json.loads(raw.decode("utf-8"))["error_type"] == "ValueError"

        # Verify succeeds before tamper, then catches corrupted blob.
        status, _h, verify_ok = _post_json(
            port, f"/api/snapshots/{snap_id}/verify", {}, header_value=token
        )
        assert status == 200
        assert verify_ok["ok"] is True

        blob_path = vault_dir / "blobs" / blob_hash[:2] / blob_hash
        blob_path.write_bytes(b"corrupted-bytes")

        status, _h, verify_bad = _post_json(
            port, f"/api/snapshots/{snap_id}/verify", {}, header_value=token
        )
        assert status == 200
        assert verify_bad["ok"] is False
        assert verify_bad["errors"]


def test_input_validation_revoke_and_edge_error_statuses(tmp_path: Path) -> None:
    # Functional requirement: Enforce strict payload validation, revoke consent, and map errors.
    vault_dir = tmp_path / "vault"
    sample_dev = FakeAdbDevice(serial="DEV-1", files={})
    explicit_header = "custom-session-value-xyz"
    server, returned_value = create_server(
        WorldChestService(vault_dir, adb_runner=FakeAdbRunner([sample_dev])),
        host="127.0.0.1",
        port=0,
        csrf_token=explicit_header,
    )
    assert returned_value == explicit_header
    port = int(server.server_address[1])
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        # Malformed Origin header -> 403.
        status, _h, _d = _post_json(
            port,
            "/api/consent",
            {"guardian_confirmed_adult": True, "guardian_label": "Parent"},
            header_value=explicit_header,
            origin="http://127.0.0.1:notaport",
        )
        assert status == 403

        # Grant consent, then inspect all devices via doctor without ?serial.
        status, _h, _d = _post_json(
            port,
            "/api/consent",
            {"guardian_confirmed_adult": True, "guardian_label": "Parent"},
            header_value=explicit_header,
        )
        assert status == 200
        status, _h, raw = _request(port, "GET", "/api/adb/doctor")
        assert status == 200
        assert len(json.loads(raw.decode("utf-8"))["devices"]) == 1

        # Encoded slash in path segment -> 422 UnsafeArchiveError.
        status, _h, seg_err = _post_json(
            port, "/api/snapshots/bad%2Fseg/verify", {}, header_value=explicit_header
        )
        assert status == 422
        assert seg_err["error_type"] == "UnsafeArchiveError"

        # Unsupported Transfer-Encoding and invalid/negative Content-Length -> 422.
        for bad_headers in (
            {"X-WorldChest-Token": explicit_header, "Transfer-Encoding": "chunked"},
            {"X-WorldChest-Token": explicit_header, "Content-Length": "abc"},
            {"X-WorldChest-Token": explicit_header, "Content-Length": "-5"},
        ):
            status, _h, raw = _request(port, "POST", "/api/consent", body=b"", headers=bad_headers)
            assert status == 422

        # Non-object JSON, missing/invalid field types, empty upload, and invalid base64 -> 422.
        status, _h, raw = _request(
            port,
            "POST",
            "/api/scan",
            body=b"[]",
            headers={"X-WorldChest-Token": explicit_header, "Content-Type": "application/json"},
        )
        assert status == 422

        bad_payloads: list[tuple[str, dict[str, object]]] = [
            ("/api/scan", {"source_kind": 123, "source_path_or_serial": "x"}),
            ("/api/scan", {"source_kind": "   ", "source_path_or_serial": "x"}),
            (
                "/api/consent",
                {"guardian_confirmed_adult": "yes", "guardian_label": "Parent"},
            ),
            (
                "/api/consent",
                {"guardian_confirmed_adult": True, "guardian_label": 42},
            ),
            (
                "/api/restore",
                {
                    "snapshot_id": "s1",
                    "target_kind": "folder",
                    "target_path_or_serial": str(tmp_path),
                    "world_ids": [],
                },
            ),
            (
                "/api/receipts/r1/confirm-load",
                {"verified_world_ids": "not-a-list"},
            ),
            (
                "/api/mcworld/import",
                {"archive_base64": "!!!not-base64!!!"},
            ),
            (
                "/api/mcworld/import",
                {"archive_base64": ""},
            ),
        ]
        for path, payload in bad_payloads:
            status, _h, _err = _post_json(port, path, payload, header_value=explicit_header)
            assert status == 422, f"Expected 422 for {path} with {payload}"

        # Empty raw octet-stream upload -> 422.
        status, _h, _raw = _request(
            port,
            "POST",
            "/api/mcworld/import",
            body=b"",
            headers={
                "X-WorldChest-Token": explicit_header,
                "Content-Type": "application/octet-stream",
            },
        )
        assert status == 422

        # Unsupported backup source kind -> 400 WorldChestError.
        status, _h, kind_err = _post_json(
            port,
            "/api/backup",
            {"source_kind": "ftp", "source_path_or_serial": "invalid"},
            header_value=explicit_header,
        )
        assert status == 400
        assert kind_err["error_type"] == "WorldChestError"

        # Revoke consent clears active consent on disk and blocks subsequent backup.
        status, _h, revoke_res = _post_json(
            port, "/api/consent", {"revoke": True}, header_value=explicit_header
        )
        assert status == 200
        assert revoke_res["revoked"] is True
        assert revoke_res["consent"] is None

        status, _h, blocked = _post_json(
            port,
            "/api/backup",
            {"source_kind": "folder", "source_path_or_serial": str(tmp_path)},
            header_value=explicit_header,
        )
        assert status == 403
        assert blocked["error_type"] == "ConsentRequiredError"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5.0)


def test_filesystem_error_returns_structured_json_error(tmp_path: Path) -> None:
    vault_path = tmp_path / "vault-is-a-file"
    vault_path.write_text("not a directory", encoding="utf-8")
    with _live_server(vault_path) as (port, token, _runner):
        status, headers, data = _post_json(
            port,
            "/api/consent",
            {"guardian_confirmed_adult": True, "guardian_label": "Parent"},
            header_value=token,
        )
        assert status == 500
        assert "error" in data
        assert headers.get("connection", "").lower() == "close"
        _assert_security_headers(headers)


def test_http_hardening_send_error_headers_smuggling_xss_and_confirm_replace(
    tmp_path: Path,
) -> None:
    import socket
    from unittest.mock import patch

    from worldchest.web.server import _encode_xss_safe_json, _is_allowed_origin

    # XSS-safe JSON escaping is lossless under json.loads and escapes markup chars on the wire.
    tricky = {"msg": "<script>alert(1)</script>&\"'&lt;", "ok": True}
    wire = _encode_xss_safe_json(tricky).decode("utf-8")
    assert "<script>" not in wire
    assert "\\u003c" in wire
    assert "\\u003e" in wire
    assert "\\u0026" in wire
    assert json.loads(wire) == tricky
    assert _is_allowed_origin("http://127.0.0.1", 80) is True
    assert _is_allowed_origin("http://localhost", 80) is True
    assert _is_allowed_origin("http://127.0.0.1:8080", 80) is False

    vault_dir = tmp_path / "vault"
    src_dir = tmp_path / "src"
    world_dir = src_dir / "minecraftWorlds" / "w1"
    world_dir.mkdir(parents=True)
    (world_dir / "level.dat").write_bytes(
        build_bedrock_level_dat(level_name="Safe World", min_compatible_version=(26, 70, 0, 0, 0))
    )
    restore_dir = tmp_path / "restore_dest"

    with _live_server(vault_dir) as (port, token, _runner):
        # Unsupported verb returns JSON 501 with full security headers + Connection: close.
        status, headers, raw = _request(port, "OPTIONS", "/api/status")
        assert status == 501
        _assert_security_headers(headers)
        assert headers.get("connection", "").lower() == "close"
        err_501 = json.loads(raw.decode("utf-8"))
        assert err_501["disclaimer"] == OFFICIAL_DISCLAIMER
        assert err_501["error_type"] == "HTTPError"

        # HEAD omits body on send_error.
        status, headers, raw = _request(port, "HEAD", "/api/status")
        assert status == 501
        assert raw == b""
        _assert_security_headers(headers)

        # Grant consent with valid loopback Referer when Origin is absent.
        status, _h, _d = _request(
            port,
            "POST",
            "/api/consent",
            body=json.dumps(
                {"guardian_confirmed_adult": True, "guardian_label": "Parent"}
            ).encode(),
            headers={
                "Content-Type": "application/json",
                "X-WorldChest-Token": token,
                "Referer": f"http://127.0.0.1:{port}/",
            },
        )
        assert status == 200

        # Invalid Referer when Origin is absent -> 403.
        status, _h, _d = _request(
            port,
            "POST",
            "/api/consent",
            body=json.dumps(
                {"guardian_confirmed_adult": True, "guardian_label": "Parent"}
            ).encode(),
            headers={
                "Content-Type": "application/json",
                "X-WorldChest-Token": token,
                "Referer": "https://evil.example/",
            },
        )
        assert status == 403

        # Duplicate headers and non-RFC Content-Length -> 403 / 422 with Connection: close.
        raw_cases = [
            (
                f"POST /api/consent HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n"
                f"X-WorldChest-Token: {token}\r\nOrigin: http://127.0.0.1:{port}\r\n"
                f"Origin: http://127.0.0.1:{port}\r\nContent-Length: 2\r\n\r\n{{}}",
                403,
            ),
            (
                f"POST /api/consent HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n"
                f"X-WorldChest-Token: {token}\r\nX-WorldChest-Token: {token}\r\n"
                f"Content-Length: 2\r\n\r\n{{}}",
                403,
            ),
            (
                f"POST /api/consent HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n"
                f"X-WorldChest-Token: {token}\r\nTransfer-Encoding: identity\r\n"
                f"Content-Length: 2\r\n\r\n{{}}",
                422,
            ),
            (
                f"POST /api/consent HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n"
                f"X-WorldChest-Token: {token}\r\nTransfer-Encoding: identity\r\n"
                f"Transfer-Encoding: chunked\r\n\r\n",
                422,
            ),
            (
                f"POST /api/consent HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n"
                f"X-WorldChest-Token: {token}\r\n"
                f"Content-Length: 2\r\nContent-Length: 2\r\n\r\n{{}}",
                422,
            ),
            (
                f"POST /api/consent HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n"
                f"X-WorldChest-Token: {token}\r\nContent-Length: +2\r\n\r\n{{}}",
                422,
            ),
            (
                f"GET /api/status HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n"
                f"Content-Length: 5\r\n\r\nhello",
                422,
            ),
        ]
        for wire_req, expected_status in raw_cases:
            with socket.create_connection(("127.0.0.1", port), timeout=5) as sock:
                sock.sendall(wire_req.encode("ascii"))
                resp = sock.recv(4096).decode("utf-8", errors="replace")
            assert f" {expected_status} " in resp.splitlines()[0], resp
            assert "connection: close" in resp.lower()

        # Rejected 403 POST with pipelined body closes connection cleanly (no smuggling).
        with socket.create_connection(("127.0.0.1", port), timeout=5) as sock:
            smuggle = (
                f"POST /api/consent HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n"
                f"Content-Length: 36\r\n\r\n"
                f"GET /api/status HTTP/1.1\r\nHost: x\r\n\r\n"
            )
            sock.sendall(smuggle.encode("ascii"))
            first = sock.recv(4096).decode("utf-8", errors="replace")
            assert " 403 " in first.splitlines()[0]
            assert "connection: close" in first.lower()
            remainder = sock.recv(4096)
            assert remainder == b"" or b"200 OK" not in remainder

        # ADB backup with source_version -> 422.
        status, _h, adb_ver_err = _post_json(
            port,
            "/api/backup",
            {
                "source_kind": "adb",
                "source_path_or_serial": "S1",
                "source_version": "26.70",
            },
            header_value=token,
        )
        assert status == 422
        assert adb_ver_err["error_type"] == "ValueError"

        # Backup, verify unknown export world_id -> 404, dot-dot -> 422, control char -> 422.
        status, _h, b_res = _post_json(
            port,
            "/api/backup",
            {"source_kind": "folder", "source_path_or_serial": str(src_dir)},
            header_value=token,
        )
        assert status == 200
        snap_id = str(_as_dict(b_res["snapshot"])["snapshot_id"])

        status, _h, _raw = _request(port, "GET", f"/api/snapshots/{snap_id}/worlds/nope/mcworld")
        assert status == 404
        status, _h, _raw = _request(port, "GET", f"/api/snapshots/{snap_id}/worlds/%2e%2e/mcworld")
        assert status == 422
        status, _h, _raw = _request(
            port, "GET", f"/api/snapshots/{snap_id}/worlds/bad%0Aid/mcworld"
        )
        assert status == 422

        # Folder restore without target_version surfaces compatibility warnings.
        status, _h, r_res = _post_json(
            port,
            "/api/restore",
            {
                "snapshot_id": snap_id,
                "target_kind": "folder",
                "target_path_or_serial": str(restore_dir),
            },
            header_value=token,
        )
        assert status == 200
        assert r_res["compatibility_fully_verified"] is False
        assert r_res["compatibility_warnings"]
        assert r_res["downgrade_override_used"] is False
        rcpt_id = str(_as_dict(r_res["receipt"])["receipt_id"])

        # confirm-load rejects [] when replace omitted/false; accepts [] when replace=true.
        status, _h, empty_err = _post_json(
            port,
            f"/api/receipts/{rcpt_id}/confirm-load",
            {"verified_world_ids": []},
            header_value=token,
        )
        assert status == 422
        assert empty_err["error_type"] == "ValueError"

        status, _h, ok_add = _post_json(
            port,
            f"/api/receipts/{rcpt_id}/confirm-load",
            {"verified_world_ids": ["w1"]},
            header_value=token,
        )
        assert status == 200
        assert _as_dict(ok_add["receipt"])["verified_world_ids"] == ["w1"]

        status, _h, ok_clear = _post_json(
            port,
            f"/api/receipts/{rcpt_id}/confirm-load",
            {"verified_world_ids": [], "replace": True},
            header_value=token,
        )
        assert status == 200
        assert _as_dict(ok_clear["receipt"])["verified_world_ids"] == []

        # Unexpected RuntimeError returns sanitized 500 JSON without leaking detail.
        with patch.object(
            WorldChestService,
            "get_status",
            side_effect=RuntimeError("/secret/local/path boom"),
        ):
            status, headers, raw = _request(port, "GET", "/api/status")
        assert status == 500
        assert "/secret/local/path" not in raw.decode("utf-8")
        assert headers.get("connection", "").lower() == "close"
        assert json.loads(raw.decode("utf-8"))["error"] == "Internal server error."


def test_server_close_waits_for_active_restore_thread(tmp_path: Path) -> None:
    import time
    from unittest.mock import patch

    vault_dir = tmp_path / "vault"
    service = WorldChestService(vault_dir, adb_runner=FakeAdbRunner())
    service.init_vault()
    service.grant_consent(guardian_confirmed_adult=True, guardian_label="Parent")
    src = tmp_path / "src"
    w = src / "minecraftWorlds" / "w1"
    w.mkdir(parents=True)
    (w / "level.dat").write_bytes(
        build_bedrock_level_dat(level_name="W1", min_compatible_version=(26, 70, 0, 0, 0))
    )
    snap = service.backup_from_folder(src)
    dest = tmp_path / "dest"

    server, token = create_server(service, host="127.0.0.1", port=0)
    assert server.daemon_threads is True
    port = int(server.server_address[1])
    serve_thread = threading.Thread(target=server.serve_forever, daemon=True)
    serve_thread.start()

    from collections.abc import Sequence

    from worldchest.domain.compatibility import CompatibilityReport
    from worldchest.domain.models import BedrockVersion, RestoreReceipt
    from worldchest.web.server import WorldChestHTTPServer, _ServerShuttingDownError

    entered = threading.Event()
    finished = threading.Event()
    orig_restore = service.restore_snapshot_with_report

    def _slow_restore(
        snapshot_id: str,
        *,
        target_kind: str,
        target_path_or_serial: str,
        world_ids: Sequence[str] | None = None,
        target_version: BedrockVersion | None = None,
        allow_version_override: bool = False,
        verify_integrity: bool = True,
    ) -> tuple[RestoreReceipt, CompatibilityReport]:
        entered.set()
        time.sleep(0.15)
        result = orig_restore(
            snapshot_id,
            target_kind=target_kind,
            target_path_or_serial=target_path_or_serial,
            world_ids=world_ids,
            target_version=target_version,
            allow_version_override=allow_version_override,
            verify_integrity=verify_integrity,
        )
        finished.set()
        return result

    client_result: list[int] = []

    def _client() -> None:
        status, _h, _d = _post_json(
            port,
            "/api/restore",
            {
                "snapshot_id": snap.snapshot_id,
                "target_kind": "folder",
                "target_path_or_serial": str(dest),
            },
            header_value=token,
        )
        client_result.append(status)

    with patch.object(service, "restore_snapshot_with_report", side_effect=_slow_restore):
        client_thread = threading.Thread(target=_client)
        client_thread.start()
        assert entered.wait(timeout=5.0)
        server.shutdown()
        server.server_close()
        assert finished.is_set()
        serve_thread.join(timeout=5.0)
        client_thread.join(timeout=5.0)
    assert client_result == [200]
    assert (dest / "minecraftWorlds" / "w1" / "level.dat").is_file()
    assert len(service.list_receipts()) == 1
    assert isinstance(server, WorldChestHTTPServer)
    with pytest.raises(_ServerShuttingDownError), server.track_mutation():
        pass

    # Verify HTTP 503 ServerShuttingDownError when a POST arrives during shutdown drain.
    server2, token2 = create_server(service, host="127.0.0.1", port=0)
    assert isinstance(server2, WorldChestHTTPServer)
    port2 = int(server2.server_address[1])
    t2 = threading.Thread(target=server2.serve_forever, daemon=True)
    t2.start()
    try:
        server2._shutting_down = True
        status, headers, body = _post_json(
            port2,
            "/api/consent",
            {"guardian_confirmed_adult": True, "guardian_label": "Parent"},
            header_value=token2,
        )
        assert status == 503
        assert body["error_type"] == "ServerShuttingDownError"
        assert headers.get("connection", "").lower() == "close"
    finally:
        server2.shutdown()
        server2.server_close()
        t2.join(timeout=5.0)


def test_create_server_rejects_ipv6_loopback_host(tmp_path: Path) -> None:
    # AGENTS.md: the parent UI binds strictly to 127.0.0.1.
    service = WorldChestService(tmp_path / "vault", adb_runner=FakeAdbRunner())
    with pytest.raises(ValueError, match="loopback"):
        create_server(service, host="::1", port=0)
