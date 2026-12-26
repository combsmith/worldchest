"""Unit tests for the Android ADB adapter and FakeAdbRunner."""

from __future__ import annotations

import io
import struct
import subprocess
import sys
import tarfile
from collections.abc import Sequence
from pathlib import Path
from unittest.mock import patch

import pytest

from worldchest.adapters.adb import (
    MINECRAFT_PACKAGE,
    REMOTE_COM_MOJANG,
    REMOTE_FILES_DIR,
    AdbCommandResult,
    AdbDeviceAdapter,
    FakeAdbDevice,
    FakeAdbRunner,
    SubprocessAdbRunner,
)
from worldchest.domain.models import (
    BedrockVersion,
    DeviceAccessError,
    StorageLocation,
    UnsafeArchiveError,
    WorldChestError,
)


def _encode_nbt_string(value: str) -> bytes:
    encoded = value.encode("utf-8")
    return struct.pack("<H", len(encoded)) + encoded


def _encode_level_dat(level_name: str = "River Fort") -> bytes:
    body = bytearray()
    body.append(8)
    body.extend(_encode_nbt_string("LevelName"))
    body.extend(_encode_nbt_string(level_name))
    body.append(3)
    body.extend(_encode_nbt_string("GameType"))
    body.extend(struct.pack("<i", 0))
    body.append(0)
    nbt_root = b"\x0a\x00\x00" + bytes(body)
    return struct.pack("<II", 10, len(nbt_root)) + nbt_root


def _build_tar(
    files: dict[str, bytes] | None = None,
    *,
    special_entries: tuple[tuple[str, bytes, bytes], ...] = (),
) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tf:
        for name, data in (files or {}).items():
            info = tarfile.TarInfo(name=name)
            info.size = len(data)
            info.mode = 0o664
            tf.addfile(info, io.BytesIO(data))
        for name, entry_type, linkname in special_entries:
            info = tarfile.TarInfo(name=name)
            info.type = entry_type
            info.linkname = linkname.decode("utf-8")
            tf.addfile(info)
    return buf.getvalue()


class _StaticTarRunner:
    """Minimal AdbRunner stub returning a scripted tar stream for security tests."""

    def __init__(self, tar_bytes: bytes, *, returncode: int = 0, stderr: bytes = b"") -> None:
        self._tar_bytes = tar_bytes
        self._returncode = returncode
        self._stderr = stderr

    def run(
        self,
        args: Sequence[str],
        *,
        timeout_sec: float = 120.0,
        max_stdout_bytes: int | None = None,
    ) -> AdbCommandResult:
        _ = (args, timeout_sec, max_stdout_bytes)
        return AdbCommandResult(
            returncode=self._returncode,
            stdout=self._tar_bytes,
            stderr=self._stderr,
        )


def test_subprocess_adb_runner_rejects_empty_binary_and_translates_errors() -> None:
    with pytest.raises(DeviceAccessError):
        SubprocessAdbRunner("")

    runner = SubprocessAdbRunner("adb-missing-binary")
    with (
        patch("subprocess.run", side_effect=FileNotFoundError("no adb")),
        pytest.raises(DeviceAccessError, match="not found"),
    ):
        runner.run(["devices", "-l"])

    with (
        patch(
            "subprocess.run",
            side_effect=subprocess.TimeoutExpired(cmd=["adb", "devices"], timeout=1.0),
        ),
        pytest.raises(DeviceAccessError, match="timed out"),
    ):
        runner.run(["devices", "-l"], timeout_sec=1.0)

    with (
        patch("subprocess.run", side_effect=OSError("exec fail")),
        pytest.raises(DeviceAccessError, match="Failed to execute"),
    ):
        runner.run(["devices", "-l"])


def test_subprocess_adb_runner_never_uses_shell_true() -> None:
    completed = subprocess.CompletedProcess(
        args=["adb", "devices", "-l"],
        returncode=0,
        stdout=b"List of devices attached\n",
        stderr=b"",
    )
    runner = SubprocessAdbRunner("adb")
    with patch("subprocess.run", return_value=completed) as mock_run:
        result = runner.run(["devices", "-l"])

    assert result.returncode == 0
    call_args, call_kwargs = mock_run.call_args
    assert call_args[0] == ["adb", "devices", "-l"]
    assert call_kwargs.get("shell", False) is False


def test_list_device_serials_and_wireless_pair_connect() -> None:
    runner = FakeAdbRunner(
        [
            FakeAdbDevice(serial="R5CX0001AAA", state="device", model="SM-S921U"),
            FakeAdbDevice(serial="R5CX0002BBB", state="unauthorized", model="SM-S901U"),
        ]
    )
    adapter = AdbDeviceAdapter(runner)

    devices = adapter.list_device_serials()
    assert devices == [("R5CX0001AAA", "device"), ("R5CX0002BBB", "unauthorized")]

    pair_msg = adapter.pair_wireless("192.168.1.50:37099", "482913")
    assert "paired" in pair_msg.lower()
    assert "192.168.1.50:37099" in runner.paired_hosts

    conn_msg = adapter.connect_wireless("192.168.1.50:41234")
    assert "connected" in conn_msg.lower()
    assert "192.168.1.50:41234" in runner.connected_hosts


@pytest.mark.parametrize(
    "bad_serial",
    ["", "-H", "bad serial", "ser;reboot", "a" * 129, "$(id)"],
)
def test_invalid_serial_rejected(bad_serial: str) -> None:
    adapter = AdbDeviceAdapter(FakeAdbRunner())
    with pytest.raises(UnsafeArchiveError, match="serial"):
        adapter.diagnose_device(bad_serial)


@pytest.mark.parametrize(
    "bad_host_port",
    [
        "",
        "-host:5555",
        "192.168.1.1",
        "192.168.1.1:0",
        "192.168.1.1:70000",
        "host;id:5555",
        "bad host:5555",
    ],
)
def test_invalid_host_port_rejected(bad_host_port: str) -> None:
    adapter = AdbDeviceAdapter(FakeAdbRunner())
    with pytest.raises(UnsafeArchiveError, match=r"host|port"):
        adapter.connect_wireless(bad_host_port)


@pytest.mark.parametrize("bad_code", ["12345", "1234567", "12ab56", ""])
def test_invalid_pairing_code_rejected(bad_code: str) -> None:
    adapter = AdbDeviceAdapter(FakeAdbRunner())
    with pytest.raises(UnsafeArchiveError, match="pairing"):
        adapter.pair_wireless("192.168.1.50:37099", bad_code)


def test_diagnose_device_unauthorized_warns_about_auto_blocker() -> None:
    runner = FakeAdbRunner([FakeAdbDevice(serial="UNAUTH1", state="unauthorized")])
    adapter = AdbDeviceAdapter(runner)

    diagnosis = adapter.diagnose_device("UNAUTH1")

    assert diagnosis.state == "unauthorized"
    assert diagnosis.storage_location == StorageLocation.UNKNOWN
    assert diagnosis.external_worlds_readable is False
    assert any("Auto Blocker" in w for w in diagnosis.warnings)


def test_diagnose_device_external_and_application_storage_modes() -> None:
    runner = FakeAdbRunner(
        [
            FakeAdbDevice(
                serial="EXT01",
                model="SM-S921U",
                android_release="15",
                minecraft_version="1.21.70.02",
                allow_backup_flag=False,
                storage_location=StorageLocation.EXTERNAL,
                files={
                    "minecraftWorlds/-3yMZcw6CwA=/level.dat": _encode_level_dat("Dash"),
                    "minecraftWorlds/WorldTwo/level.dat": _encode_level_dat("Two"),
                },
            ),
            FakeAdbDevice(
                serial="APP01",
                model="SM-S921U",
                android_release="15",
                minecraft_version="1.21.70.02",
                storage_location=StorageLocation.APPLICATION,
                files={},
            ),
            FakeAdbDevice(
                serial="DENY01",
                worlds_permission_denied=True,
            ),
            FakeAdbDevice(
                serial="NOMC01",
                minecraft_installed=False,
                minecraft_version=None,
            ),
        ]
    )
    adapter = AdbDeviceAdapter(runner)

    ext = adapter.diagnose_device("EXT01")
    assert ext.model == "SM-S921U"
    assert ext.android_release == "15"
    assert ext.minecraft_installed is True
    assert ext.minecraft_version == BedrockVersion.parse("1.21.70.02")
    assert ext.allow_backup_flag is False
    assert ext.storage_location == StorageLocation.EXTERNAL
    assert ext.external_worlds_readable is True
    assert ext.world_count == 2

    app_mode = adapter.diagnose_device("APP01")
    assert app_mode.storage_location == StorageLocation.APPLICATION
    assert app_mode.external_worlds_readable is False
    assert any("External" in w and "Application" in w for w in app_mode.warnings)

    denied = adapter.diagnose_device("DENY01")
    assert denied.storage_location == StorageLocation.UNKNOWN
    assert denied.external_worlds_readable is False
    assert denied.warnings

    nomc = adapter.diagnose_device("NOMC01")
    assert nomc.minecraft_installed is False
    assert nomc.warnings


def test_pull_com_mojang_files_filters_skip_items_and_handles_dash_world_id() -> None:
    runner = FakeAdbRunner(
        [
            FakeAdbDevice(
                serial="DEV01",
                files={
                    "minecraftWorlds/-3yMZcw6CwA=/level.dat": _encode_level_dat("Dash"),
                    "minecraftWorlds/-3yMZcw6CwA=/db/000001.ldb": b"ldb",
                    "minecraftWorlds/-3yMZcw6CwA=/db/LOCK": b"",
                    "minecraftWorlds/-3yMZcw6CwA=/db/000002.ent": b"ent",
                    "minecraftpe/options.txt": b"skip-me",
                    "Screenshots/s1.png": b"png",
                },
            )
        ]
    )
    adapter = AdbDeviceAdapter(runner)

    pulled = adapter.pull_com_mojang_files("DEV01", include_media=False)
    assert sorted(pulled) == [
        "minecraftWorlds/-3yMZcw6CwA=/db/000001.ldb",
        "minecraftWorlds/-3yMZcw6CwA=/level.dat",
    ]

    pulled_with_media = adapter.pull_com_mojang_files("DEV01", include_media=True)
    assert sorted(pulled_with_media) == [
        "Screenshots/s1.png",
        "minecraftWorlds/-3yMZcw6CwA=/db/000001.ldb",
        "minecraftWorlds/-3yMZcw6CwA=/level.dat",
    ]


@pytest.mark.parametrize(
    ("special_type", "label"),
    [
        (tarfile.SYMTYPE, "symlink"),
        (tarfile.LNKTYPE, "hardlink"),
        (tarfile.FIFOTYPE, "fifo"),
        (tarfile.CHRTYPE, "chr"),
        (tarfile.BLKTYPE, "blk"),
    ],
)
def test_pull_com_mojang_files_rejects_unsafe_tar_entries(special_type: bytes, label: str) -> None:
    tar_bytes = _build_tar(
        {"./minecraftWorlds/W1/level.dat": _encode_level_dat()},
        special_entries=((f"./evil_{label}", special_type, b"/etc/passwd"),),
    )
    adapter = AdbDeviceAdapter(_StaticTarRunner(tar_bytes))

    with pytest.raises(UnsafeArchiveError):
        adapter.pull_com_mojang_files("DEV01")


def test_pull_com_mojang_files_rejects_tar_traversal_and_limits() -> None:
    adapter = AdbDeviceAdapter(_StaticTarRunner(_build_tar({"../outside.txt": b"nope"})))
    with pytest.raises(UnsafeArchiveError):
        adapter.pull_com_mojang_files("DEV01")

    invalid_adapter = AdbDeviceAdapter(_StaticTarRunner(b"not-a-tar"))
    with pytest.raises(UnsafeArchiveError, match="Invalid tar"):
        invalid_adapter.pull_com_mojang_files("DEV01")

    big_tar = _build_tar({"./minecraftWorlds/W1/db/big.bin": b"B" * 200_000})
    with pytest.raises(UnsafeArchiveError, match="size limit"):
        AdbDeviceAdapter(_StaticTarRunner(big_tar)).pull_com_mojang_files(
            "DEV01", max_uncompressed_bytes=100_000
        )

    many_tar = _build_tar({f"./minecraftWorlds/W1/db/{i}.bin": b"x" for i in range(10_001)})
    with pytest.raises(UnsafeArchiveError, match="entry limit"):
        AdbDeviceAdapter(_StaticTarRunner(many_tar)).pull_com_mojang_files("DEV01")


def test_fake_adb_runner_blocks_direct_write_into_locked_android15_games_dir(
    tmp_path: Path,
) -> None:
    device = FakeAdbDevice(
        serial="LOCKED01",
        games_locked_owner_only=True,
        files={"minecraftWorlds/OLD/level.dat": _encode_level_dat("Old")},
    )
    runner = FakeAdbRunner([device])
    tar_path = tmp_path / "payload.tar.gz"
    tar_path.write_bytes(_build_tar({"./minecraftWorlds/NEW/level.dat": _encode_level_dat("New")}))
    runner.run(["-s", "LOCKED01", "push", str(tar_path), "/sdcard/Download/test.tar.gz"])

    direct_write = runner.run(
        [
            "-s",
            "LOCKED01",
            "shell",
            f"tar -xzf /sdcard/Download/test.tar.gz -C {REMOTE_COM_MOJANG}",
        ]
    )
    assert direct_write.returncode != 0
    assert b"Permission denied" in direct_write.stderr


def test_restore_worlds_android15_safe_stages_old_games_and_verifies() -> None:
    old_level = _encode_level_dat("Old World")
    new_level = _encode_level_dat("Restored Dash World")
    device = FakeAdbDevice(
        serial="S24_01",
        android_release="15",
        games_locked_owner_only=True,
        files={"minecraftWorlds/OLD/level.dat": old_level},
    )
    runner = FakeAdbRunner([device])
    adapter = AdbDeviceAdapter(runner)

    staged = adapter.restore_worlds_android15_safe(
        "S24_01",
        {
            "minecraftWorlds/-3yMZcw6CwA=/level.dat": new_level,
            "minecraftWorlds/-3yMZcw6CwA=/db/000001.ldb": b"chunk",
            "Screenshots/snap.png": b"png",
        },
        timestamp_tag="20261226_121000",
    )

    expected_staged = f"{REMOTE_FILES_DIR}/games_pre_worldchest_20261226_121000"
    assert staged == expected_staged
    assert device.force_stopped is True
    assert expected_staged in device.staged_games_dirs
    assert device.staged_games_dirs[expected_staged]["minecraftWorlds/OLD/level.dat"] == old_level
    assert device.files["minecraftWorlds/-3yMZcw6CwA=/level.dat"] == new_level
    assert device.files["Screenshots/snap.png"] == b"png"
    assert device.temp_files == {}
    assert any(
        cmd == ("-s", "S24_01", "shell", f"am force-stop {MINECRAFT_PACKAGE}")
        for cmd in runner.command_log
    )


def test_restore_worlds_rejects_empty_missing_level_dat_and_disallowed_prefixes() -> None:
    adapter = AdbDeviceAdapter(FakeAdbRunner([FakeAdbDevice(serial="S24_01")]))

    with pytest.raises(WorldChestError, match="minecraftWorlds"):
        adapter.restore_worlds_android15_safe("S24_01", {}, timestamp_tag="t1")

    with pytest.raises(UnsafeArchiveError, match="timestamp"):
        adapter.restore_worlds_android15_safe(
            "S24_01", {"minecraftWorlds/W1/level.dat": _encode_level_dat()}, timestamp_tag="../bad"
        )

    with pytest.raises(UnsafeArchiveError, match="Invalid world"):
        adapter.restore_worlds_android15_safe(
            "S24_01", {"minecraftWorlds/W1": b"bad"}, timestamp_tag="t1"
        )

    with pytest.raises(WorldChestError, match=r"level\.dat"):
        adapter.restore_worlds_android15_safe(
            "S24_01",
            {"minecraftWorlds/W1/levelname.txt": b"no level"},
            timestamp_tag="t1",
        )

    with pytest.raises(UnsafeArchiveError, match="Include/Skip"):
        adapter.restore_worlds_android15_safe(
            "S24_01",
            {
                "minecraftWorlds/W1/level.dat": _encode_level_dat(),
                "minecraftpe/options.txt": b"forbidden",
            },
            timestamp_tag="t1",
        )


def test_restore_worlds_raises_when_on_device_verification_fails() -> None:
    device = FakeAdbDevice(serial="S24_01", games_locked_owner_only=False)
    base_runner = FakeAdbRunner([device])

    class _DroppingLsRunner:
        def run(
            self,
            args: Sequence[str],
            *,
            timeout_sec: float = 120.0,
            max_stdout_bytes: int | None = None,
        ) -> AdbCommandResult:
            if len(args) >= 4 and args[2] == "shell" and args[3].startswith("ls -1"):
                return AdbCommandResult(returncode=0, stdout=b"", stderr=b"")
            return base_runner.run(args, timeout_sec=timeout_sec, max_stdout_bytes=max_stdout_bytes)

    adapter = AdbDeviceAdapter(_DroppingLsRunner())
    with pytest.raises(DeviceAccessError, match="verification"):
        adapter.restore_worlds_android15_safe(
            "S24_01",
            {"minecraftWorlds/W1/level.dat": _encode_level_dat()},
            timestamp_tag="t_verify",
        )


def test_fake_adb_runner_error_branches_and_empty_device_restore() -> None:
    locked = FakeAdbDevice(serial="L1", games_locked_owner_only=True)
    offline = FakeAdbDevice(serial="OFF1", state="offline")
    empty = FakeAdbDevice(serial="E1", games_locked_owner_only=False)
    runner = FakeAdbRunner([locked, offline, empty])

    assert runner.run(["unknown"]).returncode == 1
    assert runner.run(["-s", "MISSING", "shell", "getprop ro.product.model"]).returncode == 1
    assert runner.run(["-s", "OFF1", "shell", "getprop ro.product.model"]).returncode == 1
    assert runner.run(["-s", "L1", "bogus"]).returncode == 1
    assert runner.run(["-s", "L1", "push", "/nonexistent/file", "/sdcard/x"]).returncode == 1
    assert runner.run(["-s", "L1", "exec-out", "echo hi"]).returncode == 1
    assert runner.run(["-s", "L1", "shell", "unknown_cmd"]).returncode == 1
    assert runner.run(["-s", "L1", "shell", "mkdir -p /x && echo hi"]).returncode == 1
    assert runner.run(["-s", "E1", "shell", "chmod -R g+rwX /x && unknown"]).returncode == 1
    assert runner.run(["-s", "L1", "shell", "chmod -R g+rwX /x && rm -f /y"]).returncode == 1
    assert runner.run(["-s", "E1", "shell", "tar -xzf /missing.tar.gz -C /x"]).returncode == 1

    locked.worlds_permission_denied = True
    assert runner.run(["-s", "L1", "exec-out", "cd /x && tar -cf - ."]).returncode == 1

    adapter = AdbDeviceAdapter(runner)
    staged = adapter.restore_worlds_android15_safe(
        "E1",
        {"minecraftWorlds/W1/level.dat": _encode_level_dat("Fresh")},
        timestamp_tag="empty_01",
    )
    assert staged is None
    assert empty.staged_games_dirs == {}
    assert "minecraftWorlds/W1/level.dat" in empty.files


def test_restore_worlds_preserve_unselected_keeps_sibling_worlds() -> None:
    w1_snap = _encode_level_dat("W1 Snapshot")
    w1_curr = _encode_level_dat("W1 Modified")
    w2_curr = _encode_level_dat("W2 Untouched")
    device = FakeAdbDevice(
        serial="S24_SEL",
        android_release="15",
        games_locked_owner_only=True,
        files={
            "minecraftWorlds/W1/level.dat": w1_curr,
            "minecraftWorlds/W2/level.dat": w2_curr,
            "minecraftWorlds/note.txt": b"stray-regular-file",
        },
    )
    runner = FakeAdbRunner([device])
    adapter = AdbDeviceAdapter(runner)

    staged = adapter.restore_worlds_android15_safe(
        "S24_SEL",
        {"minecraftWorlds/W1/level.dat": w1_snap},
        timestamp_tag="sel_adb_01",
        preserve_unselected=True,
    )
    assert staged == f"{REMOTE_FILES_DIR}/games_pre_worldchest_sel_adb_01"
    assert device.files["minecraftWorlds/W1/level.dat"] == w1_snap
    assert device.files["minecraftWorlds/W2/level.dat"] == w2_curr


def test_pull_small_cap_allows_tar_framing_headroom() -> None:
    device = FakeAdbDevice(
        serial="SMALL1",
        files={"minecraftWorlds/W1/level.dat": _encode_level_dat("Tiny")},
    )
    pulled = AdbDeviceAdapter(FakeAdbRunner([device])).pull_com_mojang_files(
        "SMALL1", max_uncompressed_bytes=5_000
    )
    assert list(pulled) == ["minecraftWorlds/W1/level.dat"]


def test_pull_and_restore_reject_duplicate_normalized_paths() -> None:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tf:
        for name in ("./minecraftWorlds/W1/level.dat", "minecraftWorlds/W1/level.dat"):
            info = tarfile.TarInfo(name=name)
            data = _encode_level_dat()
            info.size = len(data)
            tf.addfile(info, io.BytesIO(data))
    with pytest.raises(UnsafeArchiveError, match="Duplicate"):
        AdbDeviceAdapter(_StaticTarRunner(buf.getvalue())).pull_com_mojang_files("DEV01")

    adapter = AdbDeviceAdapter(FakeAdbRunner([FakeAdbDevice(serial="S24_DUP")]))
    with pytest.raises(UnsafeArchiveError, match="Duplicate"):
        adapter.restore_worlds_android15_safe(
            "S24_DUP",
            {
                "minecraftWorlds/W1/level.dat": _encode_level_dat(),
                "./minecraftWorlds/W1/level.dat": _encode_level_dat(),
            },
            timestamp_tag="dup_t",
        )


def test_adb_carbon_hardening_fixes() -> None:
    # 1. Empty External storage reports EXTERNAL (0 worlds), not APPLICATION
    empty_ext = FakeAdbDevice(
        serial="FRESH1",
        storage_location=StorageLocation.EXTERNAL,
        files={},
    )
    diag = AdbDeviceAdapter(FakeAdbRunner([empty_ext])).diagnose_device("FRESH1")
    assert diag.storage_location == StorageLocation.EXTERNAL
    assert diag.external_worlds_readable is True
    assert diag.world_count == 0

    # 2. Unknown/disconnected device does not report Minecraft missing
    unknown_diag = AdbDeviceAdapter(FakeAdbRunner()).diagnose_device("MISSING_DEV")
    assert unknown_diag.state == "unknown"
    assert all("not installed" not in w for w in unknown_diag.warnings)

    # 3. Wireless pair/connect exit-0 failures raise DeviceAccessError
    class _SoftFailRunner:
        def __init__(self, stdout: bytes) -> None:
            self._stdout = stdout

        def run(
            self,
            args: Sequence[str],
            *,
            timeout_sec: float = 120.0,
            max_stdout_bytes: int | None = None,
        ) -> AdbCommandResult:
            _ = (args, timeout_sec, max_stdout_bytes)
            return AdbCommandResult(0, self._stdout, b"")

    with pytest.raises(DeviceAccessError, match="did not succeed"):
        AdbDeviceAdapter(_SoftFailRunner(b"Failed: Wrong pairing code\n")).pair_wireless(
            "192.168.1.50:37099", "123456"
        )
    with pytest.raises(DeviceAccessError, match="failed"):
        AdbDeviceAdapter(
            _SoftFailRunner(b"failed to connect to 192.168.1.50:41234\n")
        ).connect_wireless("192.168.1.50:41234")

    # 4. Pull rejects bad caps, truncated EOF, remote errors, dup skipped path, collisions
    with pytest.raises(UnsafeArchiveError, match="positive"):
        AdbDeviceAdapter(_StaticTarRunner(b"")).pull_com_mojang_files(
            "D1", max_uncompressed_bytes=0
        )

    valid_tar = _build_tar({"./minecraftWorlds/W1/level.dat": _encode_level_dat()})
    truncated = valid_tar[:1024]
    with pytest.raises(UnsafeArchiveError, match="truncated|EOF"):
        AdbDeviceAdapter(_StaticTarRunner(truncated)).pull_com_mojang_files("D1")

    with pytest.raises(DeviceAccessError, match="Permission denied"):
        AdbDeviceAdapter(_StaticTarRunner(b"tar: Permission denied\n")).pull_com_mojang_files("D1")

    dup_skipped = _build_tar({"./minecraftpe/options.txt": b"a"})
    buf_dup = io.BytesIO()
    with tarfile.open(fileobj=buf_dup, mode="w") as tf:
        for name in ("./minecraftpe/options.txt", "minecraftpe/options.txt"):
            info = tarfile.TarInfo(name=name)
            info.size = 1
            tf.addfile(info, io.BytesIO(b"x"))
    assert dup_skipped
    with pytest.raises(UnsafeArchiveError, match="Duplicate"):
        AdbDeviceAdapter(_StaticTarRunner(buf_dup.getvalue())).pull_com_mojang_files("D1")

    collision_tar = _build_tar(
        {
            "./minecraftWorlds/W1/level.dat": _encode_level_dat(),
            "./minecraftWorlds/W1/db": b"file",
            "./minecraftWorlds/W1/db/000001.ldb": b"nested",
        }
    )
    with pytest.raises(UnsafeArchiveError, match="collision"):
        AdbDeviceAdapter(_StaticTarRunner(collision_tar)).pull_com_mojang_files("D1")

    # 5. Restore rejects ADR-003 skips, staging collisions, symlinks; uses /data/local/tmp
    device = FakeAdbDevice(
        serial="S24_COL",
        games_locked_owner_only=True,
        files={"minecraftWorlds/W1/level.dat": _encode_level_dat("W1")},
        staged_games_dirs={f"{REMOTE_FILES_DIR}/games_pre_worldchest_dup_tag": {}},
    )
    runner = FakeAdbRunner([device])
    adapter = AdbDeviceAdapter(runner)
    with pytest.raises(UnsafeArchiveError, match="Include/Skip"):
        adapter.restore_worlds_android15_safe(
            "S24_COL",
            {
                "minecraftWorlds/W1/level.dat": _encode_level_dat(),
                "minecraftWorlds/W1/db/LOCK": b"",
            },
            timestamp_tag="ok_tag",
        )
    with pytest.raises(DeviceAccessError, match="already exists"):
        adapter.restore_worlds_android15_safe(
            "S24_COL",
            {"minecraftWorlds/W1/level.dat": _encode_level_dat()},
            timestamp_tag="dup_tag",
        )
    assert device.temp_files == {}
    assert any(
        "/data/local/tmp/worldchest-restore-dup_tag.tar.gz" in " ".join(cmd)
        for cmd in runner.command_log
    )

    sym_dev = FakeAdbDevice(
        serial="S24_SYM",
        games_locked_owner_only=True,
        files={
            "minecraftWorlds/W1/level.dat": _encode_level_dat("W1"),
            "minecraftWorlds/W2/level.dat": _encode_level_dat("W2"),
        },
        staged_symlinks={"W2/bad"},
    )
    sym_runner = FakeAdbRunner([sym_dev])
    with pytest.raises(DeviceAccessError, match="symlink"):
        AdbDeviceAdapter(sym_runner).restore_worlds_android15_safe(
            "S24_SYM",
            {"minecraftWorlds/W1/level.dat": _encode_level_dat("W1")},
            timestamp_tag="sym_tag",
            preserve_unselected=True,
        )
    assert sym_dev.temp_files == {}

    root_sym_dev = FakeAdbDevice(
        serial="S24_RSYM",
        games_locked_owner_only=True,
        files={"minecraftWorlds/W1/level.dat": _encode_level_dat("W1")},
        staged_symlinks={
            f"{REMOTE_FILES_DIR}/games_pre_worldchest_rsym/com.mojang/minecraftWorlds"
        },
    )
    with pytest.raises(DeviceAccessError, match="symlink"):
        AdbDeviceAdapter(FakeAdbRunner([root_sym_dev])).restore_worlds_android15_safe(
            "S24_RSYM",
            {"minecraftWorlds/W1/level.dat": _encode_level_dat("W1")},
            timestamp_tag="rsym",
            preserve_unselected=True,
        )
    assert root_sym_dev.temp_files == {}

    verify_sym_dev = FakeAdbDevice(
        serial="S24_VSYM",
        staged_games_dirs={
            f"{REMOTE_FILES_DIR}/games_pre_worldchest_vsym": {
                "minecraftWorlds/W1/level.dat": _encode_level_dat("W1"),
            }
        },
        staged_symlinks={
            f"{REMOTE_FILES_DIR}/games_pre_worldchest_vsym/com.mojang/minecraftWorlds"
        },
        files={"minecraftWorlds/W1/level.dat": _encode_level_dat("W1")},
    )
    with pytest.raises(DeviceAccessError, match="Verifying preserved worlds"):
        AdbDeviceAdapter(FakeAdbRunner([verify_sym_dev]))._verify_remote_restored_worlds(
            "S24_VSYM",
            expected_world_ids={"W1"},
            staged_path=f"{REMOTE_FILES_DIR}/games_pre_worldchest_vsym",
            preserve_unselected=True,
        )

    # 6. Whitespace preserved in _parse_world_listing
    from worldchest.adapters.adb import _parse_world_listing

    assert _parse_world_listing(b" World Space \r\n\nNormal\n") == [" World Space ", "Normal"]


def test_restore_refuses_to_reuse_existing_staged_backup_tag() -> None:
    device = FakeAdbDevice(
        serial="S24_DUP",
        android_release="15",
        files={"minecraftWorlds/OLD/level.dat": _encode_level_dat("Old")},
    )
    adapter = AdbDeviceAdapter(FakeAdbRunner([device]))
    payload = {"minecraftWorlds/NEW/level.dat": _encode_level_dat("New")}
    adapter.restore_worlds_android15_safe("S24_DUP", payload, timestamp_tag="dup_tag")
    with pytest.raises(DeviceAccessError, match="already exists"):
        adapter.restore_worlds_android15_safe("S24_DUP", payload, timestamp_tag="dup_tag")


def test_pull_com_mojang_files_rejects_stream_over_limit() -> None:
    device = FakeAdbDevice(serial="S24_01")
    device.files["minecraftWorlds/W1/level.dat"] = b"x" * 4096
    adapter = AdbDeviceAdapter(FakeAdbRunner([device]))
    with pytest.raises(UnsafeArchiveError, match="exceeds maximum"):
        adapter.pull_com_mojang_files("S24_01", max_uncompressed_bytes=1024)


def test_subprocess_runner_bounded_stdout_kills_oversized_output() -> None:
    runner = SubprocessAdbRunner(sys.executable)
    with pytest.raises(UnsafeArchiveError, match="positive"):
        runner.run(["-c", "print('x')"], max_stdout_bytes=0)
    with pytest.raises(UnsafeArchiveError, match="exceeds maximum"):
        runner.run(["-c", "print('x' * 100000)"], max_stdout_bytes=1000)
    ok = runner.run(["-c", "print('hi')"], max_stdout_bytes=1000)
    assert ok.returncode == 0
    assert ok.stdout.strip() == b"hi"


def test_subprocess_runner_bounded_missing_binary_and_timeout() -> None:
    with pytest.raises(DeviceAccessError, match="not found"):
        SubprocessAdbRunner("adb-missing-binary-xyz").run(["x"], max_stdout_bytes=10)
    with pytest.raises(DeviceAccessError, match="timed out"):
        SubprocessAdbRunner(sys.executable).run(
            ["-c", "import time; time.sleep(5)"], timeout_sec=0.2, max_stdout_bytes=10
        )
