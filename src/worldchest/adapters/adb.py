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
from pathlib import Path, PurePosixPath
from typing import Protocol

from worldchest.domain.filter import (
    classify_com_mojang_path,
    summarize_skipped_paths,
    validate_safe_relative_path,
)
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
_REMOTE_TMP_DIR = "/data/local/tmp"

_MAX_ENTRIES = 10_000
_DEFAULT_MAX_TAR_BYTES = 512 * 1024 * 1024
_TAR_FRAMING_HEADROOM_BYTES = 16 * 1024 * 1024
_TAR_READ_CHUNK_BYTES = 64 * 1024
_TAR_BLOCK_SIZE = 512
_TAR_EOF_MIN_BYTES = 1024

_SERIAL_RE = re.compile(r"^[A-Za-z0-9._:\-]{1,128}$")
_HOST_PORT_RE = re.compile(r"^[A-Za-z0-9.\-]{1,253}:[0-9]{1,5}$")
_PAIRING_CODE_RE = re.compile(r"^[0-9]{6}$")
_TIMESTAMP_TAG_RE = re.compile(r"^[A-Za-z0-9._\-]{1,64}$")
_VERSION_NAME_RE = re.compile(r"versionName=([0-9]+(?:\.[0-9]+){0,4})")
_ALLOW_BACKUP_RE = re.compile(r"\bALLOW_BACKUP\b")
_DATA_EXTRACTION_RULES_RE = re.compile(r"\bdataExtractionRules\s*=\s*([^\s,\]]+)")
_STAGED_MARKER_PREFIX = "WORLDCHEST_STAGED="
_ROLLED_BACK_MARKER_PREFIX = "WORLDCHEST_ROLLED_BACK="
_NESTED = "nested"
_IGNORE_HANGUP = "trap '' HUP PIPE; "
_RESTORE_GROUP_OPEN = " && { ( "
_ROLLBACK_GROUP_OPEN = " ) || { "
_CONNECT_FAILURE_MARKERS = (
    "failed to connect",
    "cannot connect",
    "unable to connect",
    "failed to authenticate",
)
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


def _check_path_prefix_collisions(paths: Mapping[str, object] | Sequence[str]) -> None:
    file_set = set(paths)
    dir_prefixes: set[str] = set()
    for rel_path in file_set:
        parts = rel_path.split("/")
        for depth in range(1, len(parts)):
            prefix = "/".join(parts[:depth])
            if prefix in file_set:
                raise UnsafeArchiveError(
                    f"Archive path collision between file '{prefix}' and '{rel_path}'"
                )
            dir_prefixes.add(prefix)
    overlap = sorted(file_set & dir_prefixes)
    if overlap:
        raise UnsafeArchiveError(f"Archive path collision involving '{overlap[0]}'")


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

    @staticmethod
    def _drain_bounded_stdout(
        proc: subprocess.Popen[bytes],
        max_stdout_bytes: int,
    ) -> tuple[int, bytes]:
        stdout = proc.stdout
        if stdout is None:
            raise DeviceAccessError("ADB subprocess provided no stdout pipe")
        chunks: list[bytes] = []
        total = 0
        while chunk := stdout.read(_TAR_READ_CHUNK_BYTES):
            total += len(chunk)
            if total > max_stdout_bytes:
                proc.kill()
                raise UnsafeArchiveError(f"ADB output exceeds maximum of {max_stdout_bytes} bytes")
            chunks.append(chunk)
        return proc.wait(), b"".join(chunks)

    def _run_bounded(
        self,
        cmd: list[str],
        args: Sequence[str],
        timeout_sec: float,
        max_stdout_bytes: int,
    ) -> AdbCommandResult:
        if max_stdout_bytes <= 0:
            raise UnsafeArchiveError("max_stdout_bytes must be positive")
        try:
            with tempfile.TemporaryFile() as stderr_file:
                proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=stderr_file)
                timed_out = threading.Event()

                def _expire() -> None:
                    timed_out.set()
                    proc.kill()

                timer = threading.Timer(timeout_sec, _expire)
                timer.start()
                try:
                    returncode, out_bytes = self._drain_bounded_stdout(proc, max_stdout_bytes)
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
        return AdbCommandResult(returncode=returncode, stdout=out_bytes, stderr=stderr)

    def _run_captured(
        self,
        cmd: list[str],
        args: Sequence[str],
        timeout_sec: float,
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
    staged_symlinks: set[str] = field(default_factory=set)
    temp_files: dict[str, bytes] = field(default_factory=dict)
    force_stopped: bool = False
    worlds_permission_denied: bool = False
    data_extraction_rules: str | None = None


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
        cmd = tuple(args)
        self.command_log.append(cmd)

        if cmd == ("devices", "-l"):
            result = self._handle_devices()
        elif len(cmd) == 3 and cmd[0] == "pair":
            self.paired_hosts.add(cmd[1])
            result = AdbCommandResult(0, f"Successfully paired to {cmd[1]}\n".encode(), b"")
        elif len(cmd) == 2 and cmd[0] == "connect":
            self.connected_hosts.add(cmd[1])
            result = AdbCommandResult(0, f"connected to {cmd[1]}\n".encode(), b"")
        elif len(cmd) >= 3 and cmd[0] == "-s":
            result = self._handle_device_command(cmd[1], cmd[2:])
        else:
            result = AdbCommandResult(1, b"", f"Unsupported fake adb command: {cmd!r}\n".encode())
        if max_stdout_bytes is not None and len(result.stdout) > max_stdout_bytes:
            raise UnsafeArchiveError(f"ADB output exceeds maximum of {max_stdout_bytes} bytes")
        return result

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
        if command.startswith("ls -1 "):
            return self._handle_ls_dir(device, command.removeprefix("ls -1 ").strip())
        if "for d in " in command and "printf " in command:
            return self._handle_list_staged_world_dirs(device, command)
        if command.startswith("rm -f "):
            target = shlex.split(command)[2]
            device.temp_files.pop(target, None)
            return AdbCommandResult(0, b"", b"")
        if ";" in command or command.startswith("tar -xzf"):
            return self._handle_shell_pipeline(device, command)
        return AdbCommandResult(1, b"", f"Unsupported shell command: {command}\n".encode())

    def _handle_dumpsys(self, device: FakeAdbDevice) -> AdbCommandResult:
        if not device.minecraft_installed:
            return AdbCommandResult(
                0, f"Unable to find package: {MINECRAFT_PACKAGE}\n".encode(), b""
            )
        flag = " ALLOW_BACKUP" if device.allow_backup_flag else ""
        version = device.minecraft_version or "0.0.0"
        rules_line = (
            f"    dataExtractionRules={device.data_extraction_rules}\n"
            if device.data_extraction_rules is not None
            else ""
        )
        output = (
            f"Packages:\n"
            f"  Package [{MINECRAFT_PACKAGE}] (deadbeef):\n"
            f"    versionName={version}\n"
            f"    flags=[ HAS_CODE ALLOW_CLEAR_USER_DATA{flag} ]\n"
            f"{rules_line}"
        )
        return AdbCommandResult(0, output.encode("utf-8"), b"")

    def _handle_ls_dir(self, device: FakeAdbDevice, quoted_dir: str) -> AdbCommandResult:
        if device.worlds_permission_denied:
            return AdbCommandResult(1, b"", b"ls: Permission denied\n")
        target_dir = shlex.split(quoted_dir)[0]
        if target_dir.endswith("/com.mojang/minecraftWorlds") and target_dir != REMOTE_WORLDS_DIR:
            staged_root = target_dir.removesuffix("/com.mojang/minecraftWorlds")
            source_files = device.staged_games_dirs.get(staged_root)
            if source_files is None:
                return AdbCommandResult(1, b"", b"ls: No such file or directory\n")
        else:
            if device.storage_location != StorageLocation.EXTERNAL:
                return AdbCommandResult(1, b"", b"ls: No such file or directory\n")
            source_files = device.files
        world_ids = sorted(
            {
                parts[1]
                for rel_path in source_files
                if (parts := rel_path.split("/"))[0] == "minecraftWorlds" and len(parts) >= 2
            }
        )
        output = ("\n".join(world_ids) + "\n") if world_ids else ""
        return AdbCommandResult(0, output.encode("utf-8"), b"")

    def _handle_list_staged_world_dirs(
        self, device: FakeAdbDevice, command: str
    ) -> AdbCommandResult:
        for_part = command[command.index("for d in ") :]
        glob_raw = for_part.removeprefix("for d in ").split("; do ", 1)[0].strip()
        staged_worlds = shlex.split(glob_raw)[0].removesuffix("/*")
        staged_root = staged_worlds.removesuffix("/com.mojang/minecraftWorlds")
        for target in (staged_root, f"{staged_root}/com.mojang", staged_worlds):
            if target in device.staged_symlinks:
                return AdbCommandResult(1, b"", b"Refusing symlinked staged root\n")
        source_files = device.staged_games_dirs.get(staged_root)
        if source_files is None:
            return AdbCommandResult(0, b"", b"")
        world_dirs = sorted(
            {
                parts[1]
                for rel_path in source_files
                if (parts := rel_path.split("/"))[0] == "minecraftWorlds" and len(parts) >= 3
            }
        )
        output = ("\n".join(world_dirs) + "\n") if world_dirs else ""
        return AdbCommandResult(0, output.encode("utf-8"), b"")

    def _handle_shell_pipeline(self, device: FakeAdbDevice, command: str) -> AdbCommandResult:
        head, has_group, rest = command.partition(_RESTORE_GROUP_OPEN)
        if head.startswith(_IGNORE_HANGUP):
            head = head[head.index("if [ -e ") :]
        staged = self._run_steps(device, head)
        if not has_group or staged.returncode != 0:
            return staged
        body, _, rollback = rest.partition(_ROLLBACK_GROUP_OPEN)
        restored = self._run_steps(device, body)
        stdout = staged.stdout + restored.stdout
        if restored.returncode != 0:
            stdout += self._exec_rollback(device, rollback)
        return AdbCommandResult(restored.returncode, stdout, restored.stderr)

    def _exec_rollback(self, device: FakeAdbDevice, rollback: str) -> bytes:
        tokens = shlex.split(rollback)
        # The second move is the one that puts the staged library back.
        staged_path = [tokens[i + 1] for i, word in enumerate(tokens) if word == "mv"][1]
        device.files.clear()
        device.files.update(device.staged_games_dirs.pop(staged_path, {}))
        return f"{_ROLLED_BACK_MARKER_PREFIX}1\n".encode()

    def _run_steps(self, device: FakeAdbDevice, command: str) -> AdbCommandResult:
        stdout_parts: list[bytes] = []
        for raw_step in command.split(" && "):
            step = raw_step.strip()
            result = self._exec_pipeline_step(device, step)
            if result.stdout:
                stdout_parts.append(result.stdout)
            if result.returncode != 0:
                return AdbCommandResult(result.returncode, b"".join(stdout_parts), result.stderr)
        return AdbCommandResult(0, b"".join(stdout_parts), b"")

    def _exec_pipeline_step(self, device: FakeAdbDevice, step: str) -> AdbCommandResult:
        if step.startswith("if [ -e "):
            return self._exec_stage_collision_check(device, step)
        if step.startswith("if [ -L "):
            return self._exec_staged_root_symlink_check(device, step)
        if step.startswith("if [ -d ") and " mv " in step:
            return self._exec_staged_mv(device, step)
        if step.startswith("if [ -d ") and "cp -R -- " in step:
            return self._exec_preserve_unselected(device, step)
        if step.startswith("for wid in "):
            return self._exec_verify_level_dats(device, step)
        if step.startswith("echo "):
            return AdbCommandResult(0, (step.removeprefix("echo ").strip() + "\n").encode(), b"")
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
        if op == "STAGED=0":
            return AdbCommandResult(0, b"", b"")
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
        return AdbCommandResult(1, b"", f"Unsupported pipeline step: {step}\n".encode())

    def _exec_stage_collision_check(self, device: FakeAdbDevice, step: str) -> AdbCommandResult:
        staged_raw = step.removeprefix("if [ -e ").split(" ]; then ", 1)[0]
        staged_path = shlex.split(staged_raw)[0]
        if staged_path in device.staged_games_dirs:
            return AdbCommandResult(1, b"", b"Staged backup already exists\n")
        return AdbCommandResult(0, b"", b"")

    def _exec_staged_root_symlink_check(self, device: FakeAdbDevice, step: str) -> AdbCommandResult:
        target_raw = step.removeprefix("if [ -L ").split(" ]; then ", 1)[0]
        target_path = shlex.split(target_raw)[0]
        if target_path in device.staged_symlinks:
            return AdbCommandResult(1, b"", b"Refusing symlinked staged root\n")
        return AdbCommandResult(0, b"", b"")

    def _exec_staged_mv(self, device: FakeAdbDevice, step: str) -> AdbCommandResult:
        mv_part = step.split("; then ", 1)[1].split("; fi", 1)[0]
        mv_tokens = shlex.split(mv_part.split(";")[0].split("||")[0])
        if len(mv_tokens) != 3 or mv_tokens[0] != "mv":
            return AdbCommandResult(1, b"", f"Invalid staged mv step: {step}\n".encode())
        staged_dest = mv_tokens[2]
        if device.files or device.games_locked_owner_only:
            device.staged_games_dirs[staged_dest] = dict(device.files)
            device.files.clear()
            device.games_locked_owner_only = False
            return AdbCommandResult(0, f"{_STAGED_MARKER_PREFIX}1\n".encode(), b"")
        return AdbCommandResult(0, f"{_STAGED_MARKER_PREFIX}0\n".encode(), b"")

    def _exec_preserve_unselected(self, device: FakeAdbDevice, step: str) -> AdbCommandResult:
        staged_raw = step.removeprefix("if [ -d ").split(" ]; then ", 1)[0]
        staged_worlds = shlex.split(staged_raw)[0]
        staged_root = staged_worlds.removesuffix("/com.mojang/minecraftWorlds")
        staged_files = device.staged_games_dirs.get(staged_root)
        if not staged_files:
            return AdbCommandResult(0, b"", b"")
        if device.staged_symlinks:
            return AdbCommandResult(1, b"", b"Refusing symlink in staged world\n")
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

    def _exec_verify_level_dats(self, device: FakeAdbDevice, step: str) -> AdbCommandResult:
        world_list_str = step.removeprefix("for wid in ").split("; do ", 1)[0]
        for world_id in shlex.split(world_list_str):
            if f"minecraftWorlds/{world_id}/level.dat" not in device.files:
                return AdbCommandResult(1, b"", f"Missing level.dat for {world_id}\n".encode())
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


def _parse_data_extraction_rules(text: str) -> str | None:
    match = _DATA_EXTRACTION_RULES_RE.search(text)
    if match is None:
        return None
    value = match.group(1).strip()
    if not value or value.lower() == "null":
        return None
    return value


def _parse_world_listing(stdout: bytes) -> list[str]:
    text = stdout.decode("utf-8", errors="replace")
    return [cleaned for line in text.splitlines() if (cleaned := line.rstrip("\r\n"))]


def _has_marker_line(stdout: bytes, marker: str) -> bool:
    lines = stdout.decode("utf-8", errors="replace").splitlines()
    return any(line.strip() == marker for line in lines)


def _nested_library_path(staged_path: str) -> str:
    """Where mv puts the staged library if games already exists at that moment."""
    return f"{REMOTE_GAMES_DIR}/{PurePosixPath(staged_path).name}"


def _describe_failed_restore(stdout: bytes, staged_path: str) -> str:
    """Say where the previous worlds are after the restore script failed."""
    if _has_marker_line(stdout, f"{_ROLLED_BACK_MARKER_PREFIX}1"):
        return "the previous worlds were put back"
    if _has_marker_line(stdout, f"{_ROLLED_BACK_MARKER_PREFIX}{_NESTED}"):
        return f"the previous worlds are in {_nested_library_path(staged_path)}"
    if _has_marker_line(stdout, f"{_STAGED_MARKER_PREFIX}1") and _has_marker_line(
        stdout, f"{_ROLLED_BACK_MARKER_PREFIX}0"
    ):
        return f"the previous worlds are in {staged_path}"
    return (
        "the state of the library could not be confirmed; before trying again, "
        f"look for the previous worlds in {staged_path}"
    )


def _verify_clean_tar_eof(raw: bytes, offset: int) -> None:
    if len(raw) < _TAR_EOF_MIN_BYTES or len(raw) % _TAR_BLOCK_SIZE != 0:
        raise UnsafeArchiveError("ADB tar stream is truncated or misaligned")
    tail = raw[offset:]
    if len(tail) < _TAR_EOF_MIN_BYTES or any(tail):
        raise UnsafeArchiveError(
            "ADB tar stream ended with unexpected trailing data or missing EOF blocks"
        )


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
        if parts[0] == "minecraftWorlds" and len(parts) < 3:
            raise UnsafeArchiveError(f"Invalid world file path: {safe_rel!r}")
        if not classify_com_mojang_path(safe_rel, include_media=True).included:
            raise UnsafeArchiveError(
                f"Disallowed restore path per Include/Skip rules: {safe_rel!r}"
            )
        if safe_rel in validated:
            raise UnsafeArchiveError(f"Duplicate normalized restore path: {safe_rel!r}")
        validated[safe_rel] = payload
        if parts[0] == "minecraftWorlds":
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
    _check_path_prefix_collisions(validated)

    buf = BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for safe_rel, payload in sorted(validated.items()):
            info = tarfile.TarInfo(name=f"./{safe_rel}")
            info.type = tarfile.REGTYPE
            info.size = len(payload)
            info.mode = 0o664
            tf.addfile(info, BytesIO(payload))
    return buf.getvalue(), world_ids


def _build_rollback_step(*, staged_path: str, failed_path: str) -> str:
    """Set the partial copy aside (never delete it) and move the previous library back."""
    q_games = shlex.quote(REMOTE_GAMES_DIR)
    q_staged = shlex.quote(staged_path)
    q_failed = shlex.quote(failed_path)
    # If Minecraft recreates games after the check, mv nests the library inside it and succeeds.
    # The library is then moved out again; if even that fails, the marker says it is nested.
    q_nested = shlex.quote(_nested_library_path(staged_path))
    return (
        f"if {{ [ ! -e {q_games} ] || mv {q_games} {q_failed}; }}"
        f" && {{ [ ! -e {q_staged} ] || {{ [ ! -e {q_games} ] && mv {q_staged} {q_games}"
        f" && {{ [ ! -e {q_nested} ] || {{ mv {q_nested} {q_staged}; false; }}; }}; }}; }};"
        f" then echo {_ROLLED_BACK_MARKER_PREFIX}1;"
        f" elif [ -e {q_nested} ]; then echo {_ROLLED_BACK_MARKER_PREFIX}{_NESTED};"
        f" else echo {_ROLLED_BACK_MARKER_PREFIX}0; fi"
    )


def _build_stage_script(
    *,
    staged_path: str,
    failed_path: str,
    remote_tar: str,
    expected_world_ids: set[str],
    preserve_unselected: bool,
) -> str:
    q_games = shlex.quote(REMOTE_GAMES_DIR)
    q_staged = shlex.quote(staged_path)
    q_com_mojang = shlex.quote(REMOTE_COM_MOJANG)
    q_worlds = shlex.quote(REMOTE_WORLDS_DIR)
    q_tar = shlex.quote(remote_tar)
    preserve_step = ""
    if preserve_unselected:
        q_staged_com_mojang = shlex.quote(f"{staged_path}/com.mojang")
        q_staged_worlds = shlex.quote(f"{staged_path}/com.mojang/minecraftWorlds")
        preserve_step = (
            f' && if [ -L {q_staged} ]; then echo "Refusing symlinked staged dir" >&2; exit 1; fi'
            f" && if [ -L {q_staged_com_mojang} ]; then"
            ' echo "Refusing symlinked staged com.mojang" >&2; exit 1; fi'
            f" && if [ -L {q_staged_worlds} ]; then"
            ' echo "Refusing symlinked staged minecraftWorlds" >&2; exit 1; fi'
            f" && if [ -d {q_staged_worlds} ]; then for d in {q_staged_worlds}/*; do"
            ' if [ -L "$d" ]; then echo "Refusing symlink in staged world" >&2; exit 1; fi;'
            ' if [ -d "$d" ]; then'
            ' if find "$d" -type l | grep -q .; then'
            ' echo "Refusing nested symlink in staged world" >&2; exit 1; fi;'
            " wid=${d##*/};"
            f' if [ ! -e {q_worlds}/"$wid" ]; then cp -R -- "$d" {q_worlds}/"$wid" || exit 1; fi;'
            " fi; done; fi"
        )
    quoted_expected = " ".join(shlex.quote(wid) for wid in sorted(expected_world_ids))
    verify_step = (
        f' && for wid in {quoted_expected}; do [ -f {q_worlds}/"$wid"/level.dat ] || exit 1; done'
    )
    rollback_step = _build_rollback_step(staged_path=staged_path, failed_path=failed_path)
    # Losing the ADB connection must not stop the script between staging and rollback, so
    # HUP/PIPE are ignored and a failed marker write ("|| :") cannot skip the restore group.
    # The EXIT trap removes the pushed archive even when the connection is gone by then.
    return (
        f"{_IGNORE_HANGUP}trap {shlex.quote(f'rm -f {q_tar}')} EXIT; "
        f'if [ -e {q_staged} ]; then echo "Staged backup already exists" >&2; exit 1; fi'
        f" && if [ -d {q_games} ]; then mv {q_games} {q_staged} || exit 1;"
        f" echo {_STAGED_MARKER_PREFIX}1 || :; else echo {_STAGED_MARKER_PREFIX}0 || :; fi"
        f"{_RESTORE_GROUP_OPEN}mkdir -p {q_worlds}"
        f" && tar -xzf {q_tar} -C {q_com_mojang}"
        f"{preserve_step}"
        f"{verify_step}"
        f" && chmod -R g+rwX {q_games}"
        f"{_ROLLBACK_GROUP_OPEN}{rollback_step}; exit 1; }}; }}"
    )


def _consume_tar_member(
    tf: tarfile.TarFile,
    member: tarfile.TarInfo,
    *,
    seen_paths: set[str],
    remaining: int,
) -> tuple[str, bytes] | None:
    if member.isdir():
        stripped = member.name.rstrip("/")
        if stripped and stripped != ".":
            validate_safe_relative_path(stripped)
        return None
    _validate_tar_member(member)
    safe_rel = validate_safe_relative_path(member.name)
    if safe_rel in seen_paths:
        raise UnsafeArchiveError(f"Duplicate tar entry path: {safe_rel!r}")
    seen_paths.add(safe_rel)
    payload = _read_tar_member(tf, member, remaining_bytes=remaining)
    return safe_rel, payload


def _extract_tar_entries_with_telemetry(
    raw: bytes,
    *,
    include_media: bool,
    max_uncompressed_bytes: int,
) -> tuple[dict[str, bytes], dict[str, dict[str, object]]]:
    if max_uncompressed_bytes <= 0:
        raise UnsafeArchiveError("max_uncompressed_bytes must be positive")
    try:
        with tarfile.open(fileobj=BytesIO(raw), mode="r:") as tf:
            remaining = max_uncompressed_bytes
            collected: dict[str, bytes] = {}
            skipped_entries: list[tuple[str, int]] = []
            seen_paths: set[str] = set()
            for entry_count, member in enumerate(tf, start=1):
                if entry_count > _MAX_ENTRIES:
                    raise UnsafeArchiveError(
                        f"ADB tar stream exceeds maximum entry limit ({_MAX_ENTRIES})"
                    )
                item = _consume_tar_member(tf, member, seen_paths=seen_paths, remaining=remaining)
                if item is None:
                    continue
                safe_rel, payload = item
                remaining -= len(payload)
                if classify_com_mojang_path(safe_rel, include_media=include_media).included:
                    collected[safe_rel] = payload
                else:
                    skipped_entries.append((safe_rel, len(payload)))
            _verify_clean_tar_eof(raw, tf.offset)
            _check_path_prefix_collisions(sorted(seen_paths))
            skipped = summarize_skipped_paths(skipped_entries, include_media=include_media)
            return dict(sorted(collected.items())), skipped
    except (tarfile.TarError, EOFError, OSError) as exc:
        preview = raw[:200].decode("utf-8", errors="replace").strip()
        if any(hint in preview.lower() for hint in ("permission denied", "no such file", "tar:")):
            raise DeviceAccessError(f"Remote ADB tar command failed: {preview}") from exc
        raise UnsafeArchiveError(f"Invalid tar stream from ADB exec-out: {exc}") from exc


def _extract_tar_entries(
    raw: bytes,
    *,
    include_media: bool,
    max_uncompressed_bytes: int,
) -> dict[str, bytes]:
    collected, _skipped = _extract_tar_entries_with_telemetry(
        raw,
        include_media=include_media,
        max_uncompressed_bytes=max_uncompressed_bytes,
    )
    return collected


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
        output = result.stdout.decode("utf-8", errors="replace").strip()
        if "successfully paired" not in output.lower():
            raise DeviceAccessError(
                f"Pairing wireless ADB device {valid_hp} did not succeed: {output}"
            )
        return output

    def connect_wireless(self, host_port: str) -> str:
        """Connect to a paired Android device over wireless debugging."""
        valid_hp = _validate_host_port(host_port)
        result = self._run_checked(
            ["connect", valid_hp],
            context=f"Connecting wireless ADB device {valid_hp}",
        )
        output = result.stdout.decode("utf-8", errors="replace").strip()
        lowered = output.lower()
        if any(marker in lowered for marker in _CONNECT_FAILURE_MARKERS) or (
            "connected to" not in lowered
        ):
            raise DeviceAccessError(f"Connecting wireless ADB device {valid_hp} failed: {output}")
        return output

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
        return StorageLocation.EXTERNAL, True, len(world_names)

    def diagnose_device(self, serial: str) -> DeviceDiagnosis:
        """Inspect device authorization, Minecraft version, and storage location read-only."""
        valid_serial = _validate_serial(serial)
        state = dict(self.list_device_serials()).get(valid_serial, "unknown")
        if state != "device":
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
        dumpsys_text = (
            dumpsys.stdout.decode("utf-8", errors="replace") if dumpsys.returncode == 0 else ""
        )
        mc_installed, mc_version, allow_backup = (
            _parse_dumpsys(dumpsys_text) if dumpsys.returncode == 0 else (False, None, None)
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
                data_extraction_rules=None,
            )

        data_extraction_rules = _parse_data_extraction_rules(dumpsys_text)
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
            data_extraction_rules=data_extraction_rules,
        )

    def _pull_raw_tar(self, serial: str, *, max_uncompressed_bytes: int) -> bytes:
        valid_serial = _validate_serial(serial)
        if max_uncompressed_bytes <= 0:
            raise UnsafeArchiveError("max_uncompressed_bytes must be positive")
        exec_cmd = f"cd {shlex.quote(REMOTE_COM_MOJANG)} && tar -cf - ."
        result = self._run_checked(
            ["-s", valid_serial, "exec-out", exec_cmd],
            context=f"Pulling Minecraft worlds from {valid_serial}",
            max_stdout_bytes=max_uncompressed_bytes + _TAR_FRAMING_HEADROOM_BYTES,
        )
        return result.stdout

    def pull_com_mojang_files(
        self,
        serial: str,
        *,
        include_media: bool = False,
        max_uncompressed_bytes: int = _DEFAULT_MAX_TAR_BYTES,
    ) -> dict[str, bytes]:
        """Stream com.mojang via exec-out tar, validate safety strictly, and filter files."""
        raw_tar = self._pull_raw_tar(serial, max_uncompressed_bytes=max_uncompressed_bytes)
        return _extract_tar_entries(
            raw_tar,
            include_media=include_media,
            max_uncompressed_bytes=max_uncompressed_bytes,
        )

    def pull_com_mojang_with_telemetry(
        self,
        serial: str,
        *,
        include_media: bool = False,
        max_uncompressed_bytes: int = _DEFAULT_MAX_TAR_BYTES,
    ) -> tuple[dict[str, bytes], dict[str, dict[str, object]]]:
        """Stream com.mojang via exec-out tar and return kept files plus skip telemetry."""
        raw_tar = self._pull_raw_tar(serial, max_uncompressed_bytes=max_uncompressed_bytes)
        return _extract_tar_entries_with_telemetry(
            raw_tar,
            include_media=include_media,
            max_uncompressed_bytes=max_uncompressed_bytes,
        )

    def _verify_remote_restored_worlds(
        self,
        valid_serial: str,
        *,
        expected_world_ids: set[str],
        staged_path: str | None,
        preserve_unselected: bool,
    ) -> None:
        q_worlds = shlex.quote(REMOTE_WORLDS_DIR)
        ls_res = self._run_checked(
            ["-s", valid_serial, "shell", f"ls -1 {q_worlds}"],
            context=f"Verifying restored worlds on {valid_serial} (backup at {staged_path})",
        )
        restored_ids = set(_parse_world_listing(ls_res.stdout))
        required_ids = set(expected_world_ids)
        if preserve_unselected and staged_path is not None:
            q_staged = shlex.quote(staged_path)
            q_staged_com_mojang = shlex.quote(f"{staged_path}/com.mojang")
            q_staged_worlds = shlex.quote(f"{staged_path}/com.mojang/minecraftWorlds")
            list_dirs_cmd = (
                f"if [ -L {q_staged} ]; then exit 1; fi; "
                f"if [ -L {q_staged_com_mojang} ]; then exit 1; fi; "
                f"if [ -L {q_staged_worlds} ]; then exit 1; fi; "
                f"for d in {q_staged_worlds}/*; do"
                ' if [ -d "$d" ]; then if [ ! -L "$d" ]; then'
                " printf '%s\\n' \"${d##*/}\"; fi; fi; done"
            )
            staged_res = self._run_checked(
                ["-s", valid_serial, "shell", list_dirs_cmd],
                context=f"Verifying preserved worlds on {valid_serial}",
            )
            required_ids.update(_parse_world_listing(staged_res.stdout))
        if restored_ids != required_ids:
            raise DeviceAccessError(
                f"Restore verification mismatch on {valid_serial}: "
                f"expected {sorted(required_ids)}, found {sorted(restored_ids)} "
                f"(previous games staged at {staged_path})"
            )

    def _was_library_staged(self, valid_serial: str, stdout: bytes, staged_path: str) -> bool:
        """Read the staging marker, asking the device when that output line was lost."""
        staged_marker = f"{_STAGED_MARKER_PREFIX}1"
        not_staged_marker = f"{_STAGED_MARKER_PREFIX}0"
        if not _has_marker_line(stdout, staged_marker) and not _has_marker_line(
            stdout, not_staged_marker
        ):
            query = (
                f"if [ -d {shlex.quote(staged_path)} ]; then echo {staged_marker};"
                f" else echo {not_staged_marker}; fi"
            )
            stdout = self._run_checked(
                ["-s", valid_serial, "shell", query],
                context=f"Looking for the previous worlds at {staged_path} on {valid_serial}",
            ).stdout
        return _has_marker_line(stdout, staged_marker)

    def restore_worlds_android15_safe(
        self,
        serial: str,
        files: Mapping[str, bytes],
        *,
        timestamp_tag: str,
        preserve_unselected: bool = False,
    ) -> str | None:
        """Restore worlds using the Android 14/15 fuse-bpf ext_data_rw staging dance."""
        valid_serial = _validate_serial(serial)
        valid_tag = _validate_timestamp_tag(timestamp_tag)
        tar_bytes, expected_world_ids = _build_restore_tar_gz(files)

        remote_tar = f"{_REMOTE_TMP_DIR}/worldchest-restore-{valid_tag}.tar.gz"
        q_tar = shlex.quote(remote_tar)
        staged_path = f"{REMOTE_FILES_DIR}/games_pre_worldchest_{valid_tag}"
        failed_path = f"{REMOTE_FILES_DIR}/games_failed_worldchest_{valid_tag}"

        fd, local_tmp_name = tempfile.mkstemp(prefix="worldchest-restore-", suffix=".tar.gz")
        local_tmp = Path(local_tmp_name)
        pushed = False
        try:
            try:
                with os.fdopen(fd, "wb") as handle:
                    handle.write(tar_bytes)
                pushed = True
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
            stage_script = _build_stage_script(
                staged_path=staged_path,
                failed_path=failed_path,
                remote_tar=remote_tar,
                expected_world_ids=expected_world_ids,
                preserve_unselected=preserve_unselected,
            )
            try:
                stage_res = self._runner.run(["-s", valid_serial, "shell", stage_script])
            except DeviceAccessError as exc:
                raise DeviceAccessError(
                    f"Restoring worlds on {valid_serial} was interrupted: {exc}. The state of "
                    "the library could not be confirmed; before trying again, look for the "
                    f"previous worlds in {staged_path} or {REMOTE_GAMES_DIR}"
                ) from exc
            if stage_res.returncode != 0:
                stderr = stage_res.stderr.decode("utf-8", errors="replace").strip()
                raise DeviceAccessError(
                    f"Restoring worlds on {valid_serial} failed (exit {stage_res.returncode}): "
                    f"{_describe_failed_restore(stage_res.stdout, staged_path)}. {stderr}".rstrip()
                )
            was_staged = self._was_library_staged(valid_serial, stage_res.stdout, staged_path)
            actual_staged = staged_path if was_staged else None
            self._verify_remote_restored_worlds(
                valid_serial,
                expected_world_ids=expected_world_ids,
                staged_path=actual_staged,
                preserve_unselected=preserve_unselected,
            )
            return actual_staged
        finally:
            if pushed:
                with contextlib.suppress(WorldChestError, OSError):
                    self._runner.run(["-s", valid_serial, "shell", f"rm -f {q_tar}"])
