"""Android ADB adapter, safety validators, and in-memory Android 15 test simulator."""

from __future__ import annotations

import contextlib
import os
import re
import shlex
import subprocess
import tarfile
import tempfile
import threading
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path
from typing import Protocol

from worldchest.domain.filter import classify_com_mojang_path, validate_safe_relative_path
from worldchest.domain.models import (
    BedrockVersion,
    DeviceAccessError,
    DeviceDiagnosis,
    StorageLocation,
    UnsafeArchiveError,
    WorldChestError,
)

MINECRAFT_PACKAGE = "com.mojang.minecraftpe"
REMOTE_FILES_DIR = f"/sdcard/Android/data/{MINECRAFT_PACKAGE}/files"
REMOTE_GAMES_DIR = f"{REMOTE_FILES_DIR}/games"
REMOTE_COM_MOJANG = f"{REMOTE_GAMES_DIR}/com.mojang"
REMOTE_WORLDS_DIR = f"{REMOTE_COM_MOJANG}/minecraftWorlds"

_MAX_ENTRIES = 10_000
_DEFAULT_MAX_TAR_BYTES = 512 * 1024 * 1024
_TAR_READ_CHUNK_BYTES = 64 * 1024

_SERIAL_RE = re.compile(r"^[A-Za-z0-9._:\-]{1,128}$")
_HOST_PORT_RE = re.compile(r"^[A-Za-z0-9.\-]{1,253}:[0-9]{1,5}$")
_PAIRING_CODE_RE = re.compile(r"^[0-9]{6}$")
_TIMESTAMP_TAG_RE = re.compile(r"^[A-Za-z0-9._\-]{1,64}$")
_VERSION_NAME_RE = re.compile(r"versionName=([0-9]+(?:\.[0-9]+){0,4})")
_ALLOW_BACKUP_RE = re.compile(r"\bALLOW_BACKUP\b")
_ALLOWED_RESTORE_ROOTS = frozenset({"minecraftWorlds", "Screenshots", "custom_skins"})
_AUTO_BLOCKER_HINT = (
    "Accept the USB Debugging prompt on the phone and disable "
    "Samsung Settings > Security and privacy > Auto Blocker."
)
_STORAGE_MODE_HINT = (
    "No worlds were found in external storage. Minecraft on Android defaults to "
    "'Application' storage (inaccessible to ADB without root); switch "
    "Minecraft Settings > Storage > File Storage Location to 'External' to back up worlds."
)


@dataclass(frozen=True)
class AdbCommandResult:
    """Raw outcome from invoking an ADB command."""

    returncode: int
    stdout: bytes
    stderr: bytes


class AdbRunner(Protocol):
    """Port abstracting ADB subprocess execution for testability."""

    def run(
        self,
        args: Sequence[str],
        *,
        timeout_sec: float = 120.0,
        max_stdout_bytes: int | None = None,
    ) -> AdbCommandResult:
        """Execute adb with the given argument vector.

        When ``max_stdout_bytes`` is set, the process is terminated and
        ``UnsafeArchiveError`` is raised as soon as stdout exceeds that bound.
        """


def _validate_serial(serial: str) -> str:
    if not _SERIAL_RE.match(serial) or serial.startswith("-"):
        raise UnsafeArchiveError(f"Invalid ADB device serial: {serial!r}")
    return serial


def _validate_host_port(host_port: str) -> str:
    if not _HOST_PORT_RE.match(host_port) or host_port.startswith("-"):
        raise UnsafeArchiveError(f"Invalid wireless ADB host:port: {host_port!r}")
    _, port_str = host_port.rsplit(":", 1)
    port = int(port_str)
    if port < 1 or port > 65_535:
        raise UnsafeArchiveError(f"Wireless ADB port out of range (1-65535): {host_port!r}")
    return host_port


def _validate_pairing_code(pairing_code: str) -> str:
    if not _PAIRING_CODE_RE.match(pairing_code):
        raise UnsafeArchiveError("Wireless ADB pairing code must be exactly 6 digits")
    return pairing_code


def _validate_timestamp_tag(timestamp_tag: str) -> str:
    if not _TIMESTAMP_TAG_RE.match(timestamp_tag):
        raise UnsafeArchiveError(f"Invalid restore timestamp tag: {timestamp_tag!r}")
    return timestamp_tag


class SubprocessAdbRunner:
    """Production AdbRunner calling the adb binary strictly without shell=True."""

    def __init__(self, adb_binary: str = "adb") -> None:
        if not adb_binary or not adb_binary.strip() or "\x00" in adb_binary:
            raise DeviceAccessError("ADB binary path cannot be empty or contain NUL bytes")
        self.adb_binary = adb_binary

    def run(
        self,
        args: Sequence[str],
        *,
        timeout_sec: float = 120.0,
        max_stdout_bytes: int | None = None,
    ) -> AdbCommandResult:
        """Invoke [adb_binary, *args] directly with captured stdout and stderr."""
        cmd = [self.adb_binary, *args]
        if max_stdout_bytes is None:
            return self._run_captured(cmd, args, timeout_sec)
        return self._run_bounded(cmd, args, timeout_sec, max_stdout_bytes)

    def _run_bounded(
        self,
        cmd: list[str],
        args: Sequence[str],
        timeout_sec: float,
        max_stdout_bytes: int,
    ) -> AdbCommandResult:
        try:
            with tempfile.TemporaryFile() as stderr_file:
                proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=stderr_file)
                timed_out = threading.Event()

                def _expire() -> None:
                    timed_out.set()
                    proc.kill()

                timer = threading.Timer(timeout_sec, _expire)
                timer.start()
                chunks: list[bytes] = []
                total = 0
                try:
                    stdout = proc.stdout
                    if stdout is None:
                        raise DeviceAccessError("ADB subprocess provided no stdout pipe")
                    while chunk := stdout.read(65_536):
                        total += len(chunk)
                        if total > max_stdout_bytes:
                            proc.kill()
                            raise UnsafeArchiveError(
                                f"ADB output exceeds maximum of {max_stdout_bytes} bytes"
                            )
                        chunks.append(chunk)
                    returncode = proc.wait()
                finally:
                    timer.cancel()
                    if proc.poll() is None:
                        proc.kill()
                    proc.wait()
                    if proc.stdout is not None:
                        proc.stdout.close()
                if timed_out.is_set():
                    raise DeviceAccessError(
                        f"ADB command timed out after {timeout_sec}s: {' '.join(args[:2])}"
                    )
                stderr_file.seek(0)
                stderr = stderr_file.read()
        except FileNotFoundError as exc:
            raise DeviceAccessError(f"ADB binary not found: {self.adb_binary}") from exc
        except OSError as exc:
            raise DeviceAccessError(
                f"Failed to execute ADB binary '{self.adb_binary}': {exc}"
            ) from exc
        return AdbCommandResult(returncode=returncode, stdout=b"".join(chunks), stderr=stderr)

    def _run_captured(
        self, cmd: list[str], args: Sequence[str], timeout_sec: float
    ) -> AdbCommandResult:
        try:
            completed = subprocess.run(
                cmd,
                capture_output=True,
                check=False,
                timeout=timeout_sec,
            )
        except FileNotFoundError as exc:
            raise DeviceAccessError(f"ADB binary not found: {self.adb_binary}") from exc
        except subprocess.TimeoutExpired as exc:
            raise DeviceAccessError(
                f"ADB command timed out after {timeout_sec}s: {' '.join(args[:2])}"
            ) from exc
        except OSError as exc:
            raise DeviceAccessError(
                f"Failed to execute ADB binary '{self.adb_binary}': {exc}"
            ) from exc
        return AdbCommandResult(
            returncode=completed.returncode,
            stdout=completed.stdout,
            stderr=completed.stderr,
        )


@dataclass
class FakeAdbDevice:
    """In-memory Android 15 device model used by FakeAdbRunner."""

    serial: str
    state: str = "device"
    model: str = "SM-S921U"
    android_release: str = "15"
    minecraft_installed: bool = True
    minecraft_version: str | None = "1.21.70.02"
    allow_backup_flag: bool = False
    storage_location: StorageLocation = StorageLocation.EXTERNAL
    games_locked_owner_only: bool = True
    files: dict[str, bytes] = field(default_factory=dict)
    staged_games_dirs: dict[str, dict[str, bytes]] = field(default_factory=dict)
    temp_files: dict[str, bytes] = field(default_factory=dict)
    force_stopped: bool = False
    worlds_permission_denied: bool = False


class FakeAdbRunner:
    """Deterministic in-memory Android 15 ADB simulator enforcing fuse-bpf staging rules."""

    def __init__(self, devices: Sequence[FakeAdbDevice] = ()) -> None:
        self.devices: dict[str, FakeAdbDevice] = {dev.serial: dev for dev in devices}
        self.paired_hosts: set[str] = set()
        self.connected_hosts: set[str] = set()
        self.command_log: list[tuple[str, ...]] = []

    def run(
        self,
        args: Sequence[str],
        *,
        timeout_sec: float = 120.0,
        max_stdout_bytes: int | None = None,
    ) -> AdbCommandResult:
        """Simulate supported ADB commands against in-memory devices."""
        _ = timeout_sec
        if max_stdout_bytes is not None:
            result = self.run(args, timeout_sec=timeout_sec)
            if len(result.stdout) > max_stdout_bytes:
                raise UnsafeArchiveError(f"ADB output exceeds maximum of {max_stdout_bytes} bytes")
            return result
        cmd = tuple(args)
        self.command_log.append(cmd)

        if cmd == ("devices", "-l"):
            return self._handle_devices()
        if len(cmd) == 3 and cmd[0] == "pair":
            self.paired_hosts.add(cmd[1])
            return AdbCommandResult(0, f"Successfully paired to {cmd[1]}\n".encode(), b"")
        if len(cmd) == 2 and cmd[0] == "connect":
            self.connected_hosts.add(cmd[1])
            return AdbCommandResult(0, f"connected to {cmd[1]}\n".encode(), b"")
        if len(cmd) >= 3 and cmd[0] == "-s":
            return self._handle_device_command(cmd[1], cmd[2:])
        return AdbCommandResult(1, b"", f"Unsupported fake adb command: {cmd!r}\n".encode())

    def _handle_devices(self) -> AdbCommandResult:
        lines = ["List of devices attached"]
        for device in self.devices.values():
            lines.append(f"{device.serial}\t{device.state} model:{device.model}")
        return AdbCommandResult(0, ("\n".join(lines) + "\n").encode("utf-8"), b"")

    def _handle_device_command(self, serial: str, rest: tuple[str, ...]) -> AdbCommandResult:
        device = self.devices.get(serial)
        if device is None:
            return AdbCommandResult(1, b"", f"adb: device '{serial}' not found\n".encode())
        if device.state != "device":
            return AdbCommandResult(1, b"", f"adb: device {device.state}\n".encode())
        if rest[0] == "push" and len(rest) == 3:
            return self._handle_push(device, rest[1], rest[2])
        if rest[0] == "exec-out" and len(rest) == 2:
            return self._handle_exec_out(device, rest[1])
        if rest[0] == "shell" and len(rest) >= 2:
            return self._handle_shell(device, " ".join(rest[1:]))
        return AdbCommandResult(1, b"", f"Unsupported device command: {rest!r}\n".encode())

    def _handle_push(
        self,
        device: FakeAdbDevice,
        local_path: str,
        remote_path: str,
    ) -> AdbCommandResult:
        try:
            device.temp_files[remote_path] = Path(local_path).read_bytes()
        except OSError as exc:
            return AdbCommandResult(1, b"", f"adb: push failed: {exc}\n".encode())
        return AdbCommandResult(0, b"1 file pushed\n", b"")

    def _handle_exec_out(self, device: FakeAdbDevice, command: str) -> AdbCommandResult:
        if "tar -cf - ." not in command:
            return AdbCommandResult(1, b"", f"Unsupported exec-out: {command}\n".encode())
        if device.worlds_permission_denied:
            return AdbCommandResult(1, b"", b"tar: Permission denied\n")
        buf = BytesIO()
        with tarfile.open(fileobj=buf, mode="w") as tf:
            for rel_path, payload in sorted(device.files.items()):
                info = tarfile.TarInfo(name=f"./{rel_path}")
                info.size = len(payload)
                info.mode = 0o664
                tf.addfile(info, BytesIO(payload))
        return AdbCommandResult(0, buf.getvalue(), b"")

    def _handle_shell(self, device: FakeAdbDevice, command: str) -> AdbCommandResult:
        if command == "getprop ro.product.model":
            return AdbCommandResult(0, f"{device.model}\n".encode(), b"")
        if command == "getprop ro.build.version.release":
            return AdbCommandResult(0, f"{device.android_release}\n".encode(), b"")
        if command == f"dumpsys package {MINECRAFT_PACKAGE}":
            return self._handle_dumpsys(device)
        if command == f"am force-stop {MINECRAFT_PACKAGE}":
            device.force_stopped = True
            return AdbCommandResult(0, b"", b"")
        if command.startswith("ls -1"):
            return self._handle_ls_worlds(device)
        if "&&" in command or command.startswith("tar -xzf"):
            return self._handle_shell_pipeline(device, command)
        return AdbCommandResult(1, b"", f"Unsupported shell command: {command}\n".encode())

    def _handle_dumpsys(self, device: FakeAdbDevice) -> AdbCommandResult:
        if not device.minecraft_installed:
            return AdbCommandResult(
                0, f"Unable to find package: {MINECRAFT_PACKAGE}\n".encode(), b""
            )
        flag = " ALLOW_BACKUP" if device.allow_backup_flag else ""
        version = device.minecraft_version or "0.0.0"
        output = (
            f"Packages:\n"
            f"  Package [{MINECRAFT_PACKAGE}] (deadbeef):\n"
            f"    versionName={version}\n"
            f"    flags=[ HAS_CODE ALLOW_CLEAR_USER_DATA{flag} ]\n"
        )
        return AdbCommandResult(0, output.encode("utf-8"), b"")

    def _handle_ls_worlds(self, device: FakeAdbDevice) -> AdbCommandResult:
        if device.worlds_permission_denied:
            return AdbCommandResult(1, b"", b"ls: Permission denied\n")
        if device.storage_location != StorageLocation.EXTERNAL:
            return AdbCommandResult(1, b"", b"ls: No such file or directory\n")
        world_ids = sorted(
            {
                parts[1]
                for rel_path in device.files
                if (parts := rel_path.split("/"))[0] == "minecraftWorlds" and len(parts) >= 3
            }
        )
        if not world_ids:
            return AdbCommandResult(1, b"", b"ls: No such file or directory\n")
        return AdbCommandResult(0, ("\n".join(world_ids) + "\n").encode("utf-8"), b"")

    def _handle_shell_pipeline(self, device: FakeAdbDevice, command: str) -> AdbCommandResult:
        steps = [segment.strip() for segment in command.split("&&")]
        for step in steps:
            result = self._exec_pipeline_step(device, step)
            if result.returncode != 0:
                return result
        return AdbCommandResult(0, b"", b"")

    def _exec_pipeline_step(self, device: FakeAdbDevice, step: str) -> AdbCommandResult:
        if step.startswith("if [ -d ") and "; else mv " in step:
            return self._exec_staged_mv(device, step)
        if step.startswith("if [ -d ") and "cp -a " in step:
            return self._exec_preserve_unselected(device, step)
        tokens = shlex.split(step)
        if not tokens:
            return AdbCommandResult(0, b"", b"")
        return self._exec_token_op(device, tokens, step)

    def _exec_token_op(
        self,
        device: FakeAdbDevice,
        tokens: list[str],
        step: str,
    ) -> AdbCommandResult:
        op = tokens[0]
        if op == "mv" and len(tokens) == 3:
            return self._move_games_dir(device, tokens[2])
        if op == "mkdir":
            if device.games_locked_owner_only:
                return AdbCommandResult(1, b"", b"mkdir: Permission denied\n")
            return AdbCommandResult(0, b"", b"")
        if op == "tar" and "-xzf" in tokens:
            return self._extract_remote_tar(device, tokens[tokens.index("-xzf") + 1])
        if op == "chmod":
            if device.games_locked_owner_only:
                return AdbCommandResult(1, b"", b"chmod: Permission denied\n")
            return AdbCommandResult(0, b"", b"")
        if op == "rm" and len(tokens) >= 3:
            device.temp_files.pop(tokens[-1], None)
            return AdbCommandResult(0, b"", b"")
        return AdbCommandResult(1, b"", f"Unsupported pipeline step: {step}\n".encode())

    def _exec_staged_mv(self, device: FakeAdbDevice, step: str) -> AdbCommandResult:
        mv_part = step.split("; else ", 1)[1].removesuffix("; fi; fi").strip()
        mv_tokens = shlex.split(mv_part)
        if len(mv_tokens) != 3 or mv_tokens[0] != "mv":
            return AdbCommandResult(1, b"", f"Invalid staged mv step: {step}\n".encode())
        if mv_tokens[2] in device.staged_games_dirs:
            return AdbCommandResult(1, b"", b"staged backup already exists\n")
        if device.files or device.games_locked_owner_only:
            return self._move_games_dir(device, mv_tokens[2])
        return AdbCommandResult(0, b"", b"")

    def _move_games_dir(self, device: FakeAdbDevice, destination: str) -> AdbCommandResult:
        device.staged_games_dirs[destination] = dict(device.files)
        device.files.clear()
        device.games_locked_owner_only = False
        return AdbCommandResult(0, b"", b"")

    def _exec_preserve_unselected(self, device: FakeAdbDevice, step: str) -> AdbCommandResult:
        prefix = "if [ -d "
        rest = step.removeprefix(prefix)
        staged_worlds_raw = rest.split(" ]; then ", 1)[0]
        staged_worlds = shlex.split(staged_worlds_raw)[0]
        staged_root = staged_worlds.removesuffix("/com.mojang/minecraftWorlds")
        staged_files = device.staged_games_dirs.get(staged_root)
        if not staged_files:
            return AdbCommandResult(0, b"", b"")
        selected_ids = {
            parts[1]
            for rel_path in device.files
            if (parts := rel_path.split("/"))[0] == "minecraftWorlds" and len(parts) >= 3
        }
        for rel_path, payload in staged_files.items():
            parts = rel_path.split("/")
            if parts[0] == "minecraftWorlds" and len(parts) >= 3 and parts[1] not in selected_ids:
                device.files[rel_path] = payload
        return AdbCommandResult(0, b"", b"")

    def _extract_remote_tar(self, device: FakeAdbDevice, remote_tar: str) -> AdbCommandResult:
        if device.games_locked_owner_only:
            return AdbCommandResult(1, b"", b"tar: Permission denied\n")
        raw = device.temp_files.get(remote_tar)
        if raw is None:
            return AdbCommandResult(1, b"", f"tar: {remote_tar}: No such file\n".encode())
        with tarfile.open(fileobj=BytesIO(raw), mode="r:*") as tf:
            for member in tf:
                if member.isdir():
                    continue
                if not member.isreg():
                    return AdbCommandResult(1, b"", b"tar: Unsupported special entry\n")
                handle = tf.extractfile(member)
                if handle is None:
                    continue
                rel = validate_safe_relative_path(member.name)
                device.files[rel] = handle.read()
        return AdbCommandResult(0, b"", b"")


def _parse_dumpsys(text: str) -> tuple[bool, BedrockVersion | None, bool | None]:
    if "Unable to find package" in text or f"Package [{MINECRAFT_PACKAGE}]" not in text:
        return False, None, None
    version_match = _VERSION_NAME_RE.search(text)
    version = BedrockVersion.parse(version_match.group(1)) if version_match else None
    allow_backup = bool(_ALLOW_BACKUP_RE.search(text))
    return True, version, allow_backup


def _parse_world_listing(stdout: bytes) -> list[str]:
    text = stdout.decode("utf-8", errors="replace")
    return [line.strip() for line in text.splitlines() if line.strip()]


def _read_tar_member(
    tf: tarfile.TarFile,
    member: tarfile.TarInfo,
    *,
    remaining_bytes: int,
) -> bytes:
    extracted = tf.extractfile(member)
    if extracted is None:
        raise UnsafeArchiveError(f"Unable to read tar member: {member.name!r}")
    chunks: list[bytes] = []
    read_total = 0
    with extracted:
        while True:
            chunk = extracted.read(_TAR_READ_CHUNK_BYTES)
            if not chunk:
                break
            read_total += len(chunk)
            if read_total > remaining_bytes:
                raise UnsafeArchiveError(
                    f"Tar stream member '{member.name}' exceeds maximum size limit"
                )
            chunks.append(chunk)
    return b"".join(chunks)


def _validate_tar_member(member: tarfile.TarInfo) -> None:
    if member.issym() or member.islnk():
        raise UnsafeArchiveError(f"Disallowed link entry in ADB tar stream: {member.name!r}")
    if member.isfifo() or member.ischr() or member.isblk() or not member.isreg():
        raise UnsafeArchiveError(f"Disallowed special entry in ADB tar stream: {member.name!r}")


def _build_restore_tar_gz(files: Mapping[str, bytes]) -> tuple[bytes, set[str]]:
    validated: dict[str, bytes] = {}
    world_ids: set[str] = set()
    world_level_dats: set[str] = set()

    for rel_path, payload in sorted(files.items()):
        safe_rel = validate_safe_relative_path(rel_path)
        parts = safe_rel.split("/")
        if parts[0] not in _ALLOWED_RESTORE_ROOTS:
            raise UnsafeArchiveError(
                f"Disallowed top-level prefix for Android restore: {safe_rel!r}"
            )
        if safe_rel in validated:
            raise UnsafeArchiveError(f"Duplicate normalized restore path: {safe_rel!r}")
        validated[safe_rel] = payload
        if parts[0] == "minecraftWorlds":
            if len(parts) < 3:
                raise UnsafeArchiveError(f"Invalid world file path: {safe_rel!r}")
            world_ids.add(parts[1])
            if len(parts) == 3 and parts[2] == "level.dat":
                world_level_dats.add(parts[1])

    if not world_ids:
        raise WorldChestError("Restore payload contains no minecraftWorlds entries")
    missing_level = sorted(world_ids - world_level_dats)
    if missing_level:
        raise WorldChestError(
            f"Restore payload missing level.dat for world(s): {', '.join(missing_level)}"
        )

    buf = BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for safe_rel, payload in sorted(validated.items()):
            info = tarfile.TarInfo(name=f"./{safe_rel}")
            info.type = tarfile.REGTYPE
            info.size = len(payload)
            info.mode = 0o664
            tf.addfile(info, BytesIO(payload))
    return buf.getvalue(), world_ids


class AdbDeviceAdapter:
    """High-level read/diagnose/restore adapter for Android devices over ADB."""

    def __init__(self, runner: AdbRunner) -> None:
        self._runner = runner

    def _run_checked(
        self,
        args: Sequence[str],
        *,
        context: str,
        max_stdout_bytes: int | None = None,
    ) -> AdbCommandResult:
        if max_stdout_bytes is None:
            result = self._runner.run(args)
        else:
            result = self._runner.run(args, max_stdout_bytes=max_stdout_bytes)
        if result.returncode != 0:
            stderr = result.stderr.decode("utf-8", errors="replace").strip()
            raise DeviceAccessError(f"{context} failed (exit {result.returncode}): {stderr}")
        return result

    def list_device_serials(self) -> list[tuple[str, str]]:
        """Return (serial, state) pairs parsed from 'adb devices -l'."""
        result = self._run_checked(["devices", "-l"], context="Listing ADB devices")
        devices: list[tuple[str, str]] = []
        for raw_line in result.stdout.decode("utf-8", errors="replace").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("List of devices") or line.startswith("*"):
                continue
            tokens = line.split()
            if len(tokens) >= 2:
                devices.append((tokens[0], tokens[1]))
        return devices

    def pair_wireless(self, host_port: str, pairing_code: str) -> str:
        """Pair with an Android 11+ device over wireless debugging."""
        valid_hp = _validate_host_port(host_port)
        valid_code = _validate_pairing_code(pairing_code)
        result = self._run_checked(
            ["pair", valid_hp, valid_code],
            context=f"Pairing wireless ADB device {valid_hp}",
        )
        return result.stdout.decode("utf-8", errors="replace").strip()

    def connect_wireless(self, host_port: str) -> str:
        """Connect to a paired Android device over wireless debugging."""
        valid_hp = _validate_host_port(host_port)
        result = self._run_checked(
            ["connect", valid_hp],
            context=f"Connecting wireless ADB device {valid_hp}",
        )
        return result.stdout.decode("utf-8", errors="replace").strip()

    def _getprop(self, serial: str, prop: str) -> str | None:
        result = self._runner.run(["-s", serial, "shell", f"getprop {prop}"])
        if result.returncode != 0:
            return None
        value = result.stdout.decode("utf-8", errors="replace").strip()
        return value or None

    def _probe_external_worlds(
        self,
        serial: str,
        warnings: list[str],
    ) -> tuple[StorageLocation, bool, int]:
        ls_cmd = f"ls -1 {shlex.quote(REMOTE_WORLDS_DIR)}"
        ls_res = self._runner.run(["-s", serial, "shell", ls_cmd])
        stderr_text = ls_res.stderr.decode("utf-8", errors="replace").lower()
        if ls_res.returncode != 0 and "permission denied" in stderr_text:
            warnings.append(
                "Android denied read access to external Minecraft worlds; check device permissions."
            )
            return StorageLocation.UNKNOWN, False, 0
        if ls_res.returncode != 0:
            warnings.append(_STORAGE_MODE_HINT)
            return StorageLocation.APPLICATION, False, 0
        world_names = _parse_world_listing(ls_res.stdout)
        if not world_names:
            warnings.append(_STORAGE_MODE_HINT)
            return StorageLocation.APPLICATION, False, 0
        return StorageLocation.EXTERNAL, True, len(world_names)

    def diagnose_device(self, serial: str) -> DeviceDiagnosis:
        """Inspect device authorization, Minecraft version, and storage location read-only."""
        valid_serial = _validate_serial(serial)
        state = dict(self.list_device_serials()).get(valid_serial, "unknown")
        if state in {"unauthorized", "offline"}:
            return DeviceDiagnosis(
                serial=valid_serial,
                state=state,
                model=None,
                android_release=None,
                minecraft_installed=False,
                minecraft_version=None,
                allow_backup_flag=None,
                storage_location=StorageLocation.UNKNOWN,
                external_worlds_readable=False,
                world_count=0,
                warnings=(f"Device is '{state}'. {_AUTO_BLOCKER_HINT}",),
            )

        warnings: list[str] = []
        model = self._getprop(valid_serial, "ro.product.model")
        android_release = self._getprop(valid_serial, "ro.build.version.release")
        dumpsys = self._runner.run(
            ["-s", valid_serial, "shell", f"dumpsys package {MINECRAFT_PACKAGE}"]
        )
        mc_installed, mc_version, allow_backup = (
            _parse_dumpsys(dumpsys.stdout.decode("utf-8", errors="replace"))
            if dumpsys.returncode == 0
            else (False, None, None)
        )
        if not mc_installed:
            warnings.append(f"Package '{MINECRAFT_PACKAGE}' is not installed on this device.")
            return DeviceDiagnosis(
                serial=valid_serial,
                state=state,
                model=model,
                android_release=android_release,
                minecraft_installed=False,
                minecraft_version=None,
                allow_backup_flag=None,
                storage_location=StorageLocation.UNKNOWN,
                external_worlds_readable=False,
                world_count=0,
                warnings=tuple(warnings),
            )

        storage_location, readable, world_count = self._probe_external_worlds(
            valid_serial, warnings
        )
        return DeviceDiagnosis(
            serial=valid_serial,
            state=state,
            model=model,
            android_release=android_release,
            minecraft_installed=mc_installed,
            minecraft_version=mc_version,
            allow_backup_flag=allow_backup,
            storage_location=storage_location,
            external_worlds_readable=readable,
            world_count=world_count,
            warnings=tuple(warnings),
        )

    def pull_com_mojang_files(
        self,
        serial: str,
        *,
        include_media: bool = False,
        max_uncompressed_bytes: int = _DEFAULT_MAX_TAR_BYTES,
    ) -> dict[str, bytes]:
        """Stream com.mojang via exec-out tar, validate safety strictly, and filter files."""
        valid_serial = _validate_serial(serial)
        exec_cmd = f"cd {shlex.quote(REMOTE_COM_MOJANG)} && tar -cf - ."
        result = self._run_checked(
            ["-s", valid_serial, "exec-out", exec_cmd],
            context=f"Pulling Minecraft worlds from {valid_serial}",
            max_stdout_bytes=max_uncompressed_bytes,
        )
        try:
            with tarfile.open(fileobj=BytesIO(result.stdout), mode="r:*") as tf:
                remaining = max_uncompressed_bytes
                collected: dict[str, bytes] = {}
                entry_count = 0
                for member in tf:
                    entry_count += 1
                    if entry_count > _MAX_ENTRIES:
                        raise UnsafeArchiveError(
                            f"ADB tar stream exceeds maximum entry limit ({_MAX_ENTRIES})"
                        )
                    if member.isdir():
                        continue
                    _validate_tar_member(member)
                    safe_rel = validate_safe_relative_path(member.name)
                    if safe_rel in collected:
                        raise UnsafeArchiveError(f"Duplicate tar entry path: {safe_rel!r}")
                    payload = _read_tar_member(tf, member, remaining_bytes=remaining)
                    remaining -= len(payload)
                    if classify_com_mojang_path(safe_rel, include_media=include_media).included:
                        collected[safe_rel] = payload
                return dict(sorted(collected.items()))
        except (tarfile.TarError, EOFError, OSError) as exc:
            raise UnsafeArchiveError(f"Invalid tar stream from ADB exec-out: {exc}") from exc

    def restore_worlds_android15_safe(
        self,
        serial: str,
        files: Mapping[str, bytes],
        *,
        timestamp_tag: str,
        preserve_unselected: bool = False,
    ) -> str:
        """Restore worlds using the Android 14/15 fuse-bpf ext_data_rw staging dance."""
        valid_serial = _validate_serial(serial)
        valid_tag = _validate_timestamp_tag(timestamp_tag)
        tar_bytes, expected_world_ids = _build_restore_tar_gz(files)

        remote_tar = f"/sdcard/Download/worldchest-restore-{valid_tag}.tar.gz"
        staged_path = f"{REMOTE_FILES_DIR}/games_pre_worldchest_{valid_tag}"

        fd, local_tmp_name = tempfile.mkstemp(prefix="worldchest-restore-", suffix=".tar.gz")
        local_tmp = Path(local_tmp_name)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(tar_bytes)
            self._run_checked(
                ["-s", valid_serial, "push", str(local_tmp), remote_tar],
                context=f"Pushing restore archive to {valid_serial}",
            )
        finally:
            with contextlib.suppress(OSError):
                local_tmp.unlink()

        self._run_checked(
            ["-s", valid_serial, "shell", f"am force-stop {MINECRAFT_PACKAGE}"],
            context=f"Stopping Minecraft on {valid_serial}",
        )
        q_games = shlex.quote(REMOTE_GAMES_DIR)
        q_staged = shlex.quote(staged_path)
        q_com_mojang = shlex.quote(REMOTE_COM_MOJANG)
        q_worlds = shlex.quote(REMOTE_WORLDS_DIR)
        q_tar = shlex.quote(remote_tar)
        preserve_step = ""
        if preserve_unselected:
            q_staged_worlds = shlex.quote(f"{staged_path}/com.mojang/minecraftWorlds")
            preserve_step = (
                f" && if [ -d {q_staged_worlds} ]; then for d in {q_staged_worlds}/*; do"
                ' if [ -d "$d" ]; then if [ ! -L "$d" ]; then'
                ' wid=$(basename "$d");'
                f' if [ ! -e {q_worlds}/"$wid" ]; then cp -a "$d" {q_worlds}/"$wid"'
                " || exit 1; fi;"
                " fi; fi; done; fi"
            )
        stage_script = (
            f"if [ -d {q_games} ]; then if [ -e {q_staged} ]; then false;"
            f" else mv {q_games} {q_staged}; fi; fi"
            f" && mkdir -p {q_worlds}"
            f" && tar -xzf {q_tar} -C {q_com_mojang}"
            f"{preserve_step}"
            f" && chmod -R g+rwX {q_games}"
            f" && rm -f {q_tar}"
        )
        self._run_checked(
            ["-s", valid_serial, "shell", stage_script],
            context=f"Staging and restoring worlds on {valid_serial} (backup at {staged_path})",
        )

        ls_res = self._run_checked(
            ["-s", valid_serial, "shell", f"ls -1 {q_worlds}"],
            context=f"Verifying restored worlds on {valid_serial} (backup at {staged_path})",
        )
        restored_ids = set(_parse_world_listing(ls_res.stdout))
        mismatch = (
            not expected_world_ids.issubset(restored_ids)
            if preserve_unselected
            else (
                restored_ids != expected_world_ids or len(restored_ids) != len(expected_world_ids)
            )
        )
        if mismatch:
            raise DeviceAccessError(
                f"Restore verification mismatch on {valid_serial}: "
                f"expected {sorted(expected_world_ids)}, found {sorted(restored_ids)} "
                f"(previous games staged at {staged_path})"
            )
        return staged_path
