"""Local vault initialization and adult parent/guardian consent persistence."""

from __future__ import annotations

import contextlib
import errno
import json
import os
import stat
import sys
import tempfile
import threading
import weakref
from collections.abc import Iterator, Mapping
from datetime import UTC, datetime
from pathlib import Path

if sys.platform != "win32":
    import fcntl

from worldchest.brand import BRAND_NAME, OFFICIAL_DISCLAIMER, PUBLISHER_NAME, SUPPORT_EMAIL
from worldchest.domain.models import (
    ConsentRequiredError,
    ParentConsentRecord,
    UnsafeArchiveError,
    WorldChestError,
)

SCHEMA_VERSION = 1
_STRING_METADATA_KEYS = ("brand", "publisher", "support_email", "disclaimer", "created_at")
_REQUIRED_METADATA_KEYS = ("schema_version", *_STRING_METADATA_KEYS, "consent")
_PROCESS_LOCKS_GUARD = threading.Lock()
_PROCESS_LOCKS: weakref.WeakValueDictionary[str, threading.RLock] = weakref.WeakValueDictionary()
_HELD_LOCKS = threading.local()


def _get_process_lock(vault_dir: Path) -> threading.RLock:
    key = os.path.realpath(str(vault_dir))
    with _PROCESS_LOCKS_GUARD:
        lock = _PROCESS_LOCKS.get(key)
        if lock is None:
            lock = threading.RLock()
            _PROCESS_LOCKS[key] = lock
        return lock


def _get_thread_lock_depths() -> dict[str, int]:
    depths: object = getattr(_HELD_LOCKS, "depths", None)
    if not isinstance(depths, dict):
        depths = {}
        _HELD_LOCKS.depths = depths
    return depths


def _acquire_flock(vault_dir: Path) -> int | None:
    if sys.platform == "win32":
        return None
    lock_path = vault_dir / ".vault.lock"
    flags = os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)
    try:
        fd = os.open(lock_path, flags, 0o600)
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise UnsafeArchiveError(f"Refusing symlinked vault lock file: {lock_path}") from exc
        raise
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise UnsafeArchiveError(f"Refusing non-regular vault lock file: {lock_path}")
        with contextlib.suppress(OSError):
            os.fchmod(fd, 0o600)
        fcntl.flock(fd, fcntl.LOCK_EX)
    except BaseException:
        os.close(fd)
        raise
    return fd


def _release_flock(lock_fd: int | None) -> None:
    if lock_fd is None or sys.platform == "win32":
        return
    try:
        with contextlib.suppress(OSError):
            fcntl.flock(lock_fd, fcntl.LOCK_UN)
    finally:
        os.close(lock_fd)


def _mkdir_private(directory: Path) -> None:
    if directory.is_symlink():
        raise UnsafeArchiveError(f"Refusing symlinked vault directory: {directory}")
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        os.chmod(directory, 0o700)
    except OSError as exc:
        if os.name == "posix" and (directory.stat().st_mode & 0o077) != 0:
            raise WorldChestError(
                f"Failed to set private permissions (0700) on vault directory {directory}: {exc}"
            ) from exc


def utc_now_iso() -> str:
    """Return the current UTC timestamp in ISO-8601 format."""
    return datetime.now(UTC).isoformat()


def atomic_write_bytes(target: Path, data: bytes) -> None:
    """Write bytes to target atomically via a same-directory temporary file."""
    if target.is_symlink() or target.parent.is_symlink():
        raise UnsafeArchiveError(f"Refusing symlink target or parent: {target}")
    _mkdir_private(target.parent)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=target.parent,
            prefix=f".{target.name}.",
            suffix=".tmp",
            delete=False,
        ) as handle:
            tmp_path = Path(handle.name)
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        with contextlib.suppress(OSError):
            os.chmod(tmp_path, 0o600)
        if target.is_symlink():
            raise UnsafeArchiveError(f"Refusing to replace symlink target: {target}")
        os.replace(tmp_path, target)
    except BaseException:
        if tmp_path is not None:
            with contextlib.suppress(OSError):
                tmp_path.unlink()
        raise


def atomic_write_json(target: Path, payload: Mapping[str, object]) -> None:
    """Serialize a mapping as UTF-8 JSON and persist it atomically."""
    encoded = (json.dumps(payload, indent=2) + "\n").encode("utf-8")
    atomic_write_bytes(target, encoded)


class ParentConsentManager:
    """Manages vault directory layout, metadata, and parental consent gates."""

    def __init__(self, vault_dir: Path) -> None:
        self.vault_dir = vault_dir
        self.metadata_path = vault_dir / "vault.json"

    def _check_vault_paths(self) -> None:
        if self.vault_dir.is_symlink():
            raise UnsafeArchiveError(f"Refusing symlinked vault directory: {self.vault_dir}")
        if self.metadata_path.is_symlink():
            raise UnsafeArchiveError(f"Refusing symlinked vault metadata: {self.metadata_path}")

    @contextlib.contextmanager
    def vault_lock(self) -> Iterator[None]:
        """Acquire an exclusive re-entrant process and OS-level lock for this vault."""
        key = os.path.realpath(str(self.vault_dir))
        with _get_process_lock(self.vault_dir):
            depths = _get_thread_lock_depths()
            depth = depths.get(key, 0)
            if depth > 0:
                depths[key] = depth + 1
                try:
                    yield
                finally:
                    depths[key] = depth
                return
            self._check_vault_paths()
            _mkdir_private(self.vault_dir)
            lock_fd = _acquire_flock(self.vault_dir)
            depths[key] = 1
            try:
                yield
            finally:
                depths.pop(key, None)
                _release_flock(lock_fd)

    def is_initialized(self) -> bool:
        """Return True when vault.json exists on disk."""
        self._check_vault_paths()
        return self.metadata_path.is_file()

    def initialize(self) -> dict[str, object]:
        """Create vault subdirectories and vault.json if absent, preserving consent."""
        with self.vault_lock():
            self._check_vault_paths()
            _mkdir_private(self.vault_dir)
            _mkdir_private(self.vault_dir / "blobs")
            _mkdir_private(self.vault_dir / "snapshots")
            _mkdir_private(self.vault_dir / "receipts")

            if self.metadata_path.is_file():
                return self.get_vault_metadata()

            metadata: dict[str, object] = {
                "schema_version": SCHEMA_VERSION,
                "brand": BRAND_NAME,
                "publisher": PUBLISHER_NAME,
                "support_email": SUPPORT_EMAIL,
                "disclaimer": OFFICIAL_DISCLAIMER,
                "created_at": utc_now_iso(),
                "consent": None,
            }
            atomic_write_json(self.metadata_path, metadata)
            return metadata

    def get_vault_metadata(self) -> dict[str, object]:
        """Load and validate vault.json metadata from disk."""
        self._check_vault_paths()
        if not self.metadata_path.is_file():
            raise WorldChestError(f"Vault is not initialized at {self.vault_dir}.")
        try:
            raw: object = json.loads(self.metadata_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise WorldChestError(f"Corrupt vault metadata at {self.metadata_path}: {exc}") from exc
        if not isinstance(raw, dict):
            raise WorldChestError(
                f"Corrupt vault metadata at {self.metadata_path}: expected a JSON object."
            )
        self._validate_metadata(raw)
        return raw

    def _validate_metadata(self, raw: Mapping[str, object]) -> None:
        missing = [key for key in _REQUIRED_METADATA_KEYS if key not in raw]
        if missing:
            raise WorldChestError(
                f"Corrupt vault metadata at {self.metadata_path}: missing {', '.join(missing)}."
            )
        if (
            not isinstance(raw["schema_version"], int)
            or isinstance(raw["schema_version"], bool)
            or raw["schema_version"] != SCHEMA_VERSION
        ):
            raise WorldChestError(
                f"Unsupported vault schema_version {raw['schema_version']!r} at "
                f"{self.metadata_path}; expected {SCHEMA_VERSION}."
            )
        for key in _STRING_METADATA_KEYS:
            value = raw[key]
            if not isinstance(value, str) or not value.strip():
                raise WorldChestError(
                    f"Corrupt vault metadata at {self.metadata_path}: "
                    f"{key!r} must be a non-empty string."
                )

    def get_consent(self) -> ParentConsentRecord | None:
        """Return the stored ParentConsentRecord, or None if uninitialized or revoked."""
        self._check_vault_paths()
        if not self.metadata_path.is_file():
            return None
        metadata = self.get_vault_metadata()
        raw_consent = metadata.get("consent")
        if raw_consent is None:
            return None
        if not isinstance(raw_consent, Mapping):
            raise WorldChestError(
                f"Corrupt consent record in {self.metadata_path}: expected a JSON object."
            )
        try:
            return ParentConsentRecord.from_dict(raw_consent)
        except ValueError as exc:
            raise WorldChestError(f"Corrupt consent record in {self.metadata_path}: {exc}") from exc

    def record_consent(
        self, *, guardian_confirmed_adult: bool, guardian_label: str
    ) -> ParentConsentRecord:
        """Persist active adult parent/guardian consent in vault.json."""
        if guardian_confirmed_adult is not True:
            raise ConsentRequiredError(
                "An adult parent or guardian must confirm consent before enabling vault access."
            )
        if not isinstance(guardian_label, str):
            raise ConsentRequiredError(
                "A non-empty parent or guardian label is required to record consent."
            )
        label = guardian_label.strip()
        if not label:
            raise ConsentRequiredError(
                "A non-empty parent or guardian label is required to record consent."
            )
        with self.vault_lock():
            metadata = self.initialize()
            record = ParentConsentRecord(
                guardian_confirmed_adult=True,
                guardian_label=label,
                consented_at=utc_now_iso(),
            )
            metadata["consent"] = record.to_dict()
            atomic_write_json(self.metadata_path, metadata)
            return record

    def revoke_consent(self) -> None:
        """Clear active parental consent in vault.json."""
        with self.vault_lock():
            metadata = self.initialize()
            metadata["consent"] = None
            atomic_write_json(self.metadata_path, metadata)

    def require_consent(self) -> ParentConsentRecord:
        """Return active consent record or fail loud with ConsentRequiredError."""
        record = self.get_consent()
        if record is None or not record.guardian_confirmed_adult:
            raise ConsentRequiredError(
                "Adult parent or guardian consent is required before accessing "
                "Minecraft world data."
            )
        return record
