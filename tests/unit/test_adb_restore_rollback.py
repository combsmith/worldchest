"""Failure-path tests that run the real restore script with /bin/sh on temporary folders."""

from __future__ import annotations

import os
import shutil
import struct
import subprocess
from collections.abc import Sequence
from pathlib import Path

import pytest

from worldchest.adapters.adb import (
    REMOTE_FILES_DIR,
    AdbCommandResult,
    AdbDeviceAdapter,
    FakeAdbDevice,
    FakeAdbRunner,
)
from worldchest.domain.models import DeviceAccessError

_SERIAL = "S24_01"
_TAG = "rb_01"
_REMOTE_TMP = "/data/local/tmp"
_OLD_WORLD = "com.mojang/minecraftWorlds/OLD/level.dat"
_NEW_WORLD = "com.mojang/minecraftWorlds/NEW/level.dat"


def _level_dat() -> bytes:
    nbt_root = b"\x0a\x00\x00\x00"
    return struct.pack("<II", 10, len(nbt_root)) + nbt_root


class _ShellRunner:
    """Runs adapter shell commands locally, with the device folders mapped to temporary ones."""

    def __init__(
        self, root: Path, *, corrupt_archive: bool = False, lose_output: bool = False
    ) -> None:
        self.files_dir = root / "files"
        self.tmp_dir = root / "tmp"
        self.files_dir.mkdir()
        self.tmp_dir.mkdir()
        self._corrupt_archive = corrupt_archive
        self._lose_output = lose_output
        self.drop_cleanup = False

    def add_library(self) -> None:
        world = self.files_dir / "games" / _OLD_WORLD
        world.parent.mkdir(parents=True)
        world.write_bytes(b"original")

    def run(
        self,
        args: Sequence[str],
        *,
        timeout_sec: float = 120.0,
        max_stdout_bytes: int | None = None,
    ) -> AdbCommandResult:
        _ = max_stdout_bytes
        if args[2] == "push":
            target = Path(args[4].replace(_REMOTE_TMP, str(self.tmp_dir)))
            shutil.copyfile(args[3], target)
            if self._corrupt_archive:
                target.write_bytes(b"not an archive")
            return AdbCommandResult(0, b"", b"")
        if args[3].startswith("am force-stop ") or (
            self.drop_cleanup and args[3].startswith("rm -f ")
        ):
            return AdbCommandResult(0, b"", b"")
        script = args[3].replace(_REMOTE_TMP, str(self.tmp_dir))
        script = script.replace(REMOTE_FILES_DIR, str(self.files_dir))
        argv = ["/bin/sh", "-c", script]
        if self._lose_output and "tar -xzf" in script:
            read_fd, write_fd = os.pipe()
            os.close(read_fd)
            try:
                lost = subprocess.run(
                    argv, stdout=write_fd, stderr=write_fd, timeout=timeout_sec, check=False
                )
            finally:
                os.close(write_fd)
            return AdbCommandResult(lost.returncode, b"", b"")
        done = subprocess.run(argv, capture_output=True, timeout=timeout_sec, check=False)
        return AdbCommandResult(done.returncode, done.stdout, done.stderr)


def _restore(runner: _ShellRunner, *, preserve_unselected: bool = False) -> str | None:
    return AdbDeviceAdapter(runner).restore_worlds_android15_safe(
        _SERIAL,
        {"minecraftWorlds/NEW/level.dat": _level_dat()},
        timestamp_tag=_TAG,
        preserve_unselected=preserve_unselected,
    )


def test_successful_restore_keeps_previous_library_staged(tmp_path: Path) -> None:
    runner = _ShellRunner(tmp_path)
    runner.add_library()

    staged = _restore(runner)

    assert staged == f"{REMOTE_FILES_DIR}/games_pre_worldchest_{_TAG}"
    assert (runner.files_dir / "games" / _NEW_WORLD).read_bytes() == _level_dat()
    staged_dir = runner.files_dir / f"games_pre_worldchest_{_TAG}"
    assert (staged_dir / _OLD_WORLD).read_bytes() == b"original"


def test_failed_extract_puts_previous_library_back(tmp_path: Path) -> None:
    runner = _ShellRunner(tmp_path, corrupt_archive=True)
    runner.add_library()

    with pytest.raises(DeviceAccessError, match="previous worlds were put back") as caught:
        _restore(runner)

    assert "games_pre_worldchest" not in str(caught.value)
    assert (runner.files_dir / "games" / _OLD_WORLD).read_bytes() == b"original"
    assert not (runner.files_dir / f"games_pre_worldchest_{_TAG}").exists()
    assert (runner.files_dir / f"games_failed_worldchest_{_TAG}").is_dir()


def test_failure_while_preserving_other_worlds_puts_previous_library_back(tmp_path: Path) -> None:
    runner = _ShellRunner(tmp_path)
    runner.add_library()
    old_dir = (runner.files_dir / "games" / _OLD_WORLD).parent
    (old_dir / "link").symlink_to(tmp_path)

    with pytest.raises(DeviceAccessError, match="previous worlds were put back"):
        _restore(runner, preserve_unselected=True)

    assert (runner.files_dir / "games" / _OLD_WORLD).read_bytes() == b"original"
    assert not (runner.files_dir / "games" / _NEW_WORLD).exists()
    assert (runner.files_dir / f"games_failed_worldchest_{_TAG}" / _NEW_WORLD).is_file()


def test_failed_restore_without_previous_library_leaves_no_partial_library(tmp_path: Path) -> None:
    runner = _ShellRunner(tmp_path, corrupt_archive=True)

    with pytest.raises(DeviceAccessError, match="previous worlds were put back"):
        _restore(runner)

    assert not (runner.files_dir / "games").exists()


@pytest.mark.parametrize("corrupt_archive", [True, False])
def test_lost_output_never_leaves_the_library_stranded(
    tmp_path: Path, *, corrupt_archive: bool
) -> None:
    runner = _ShellRunner(tmp_path, corrupt_archive=corrupt_archive, lose_output=True)
    runner.add_library()

    if corrupt_archive:
        with pytest.raises(DeviceAccessError, match="could not be confirmed"):
            _restore(runner)
        assert (runner.files_dir / "games" / _OLD_WORLD).read_bytes() == b"original"
    else:
        _restore(runner)
        assert (runner.files_dir / "games" / _NEW_WORLD).is_file()


@pytest.mark.parametrize("corrupt_archive", [True, False])
def test_script_removes_the_pushed_archive_without_a_second_command(
    tmp_path: Path, *, corrupt_archive: bool
) -> None:
    runner = _ShellRunner(tmp_path, corrupt_archive=corrupt_archive, lose_output=True)
    runner.add_library()
    runner.drop_cleanup = True

    if corrupt_archive:
        with pytest.raises(DeviceAccessError):
            _restore(runner)
    else:
        _restore(runner)

    assert list(runner.tmp_dir.iterdir()) == []


def test_failed_rollback_names_the_folder_holding_the_previous_library(tmp_path: Path) -> None:
    runner = _ShellRunner(tmp_path, corrupt_archive=True)
    runner.add_library()
    # A plain file where the partial copy would go makes the rollback's first move fail.
    (runner.files_dir / f"games_failed_worldchest_{_TAG}").write_bytes(b"in the way")

    with pytest.raises(DeviceAccessError, match=f"games_pre_worldchest_{_TAG}"):
        _restore(runner)

    staged_dir = runner.files_dir / f"games_pre_worldchest_{_TAG}"
    assert (staged_dir / _OLD_WORLD).read_bytes() == b"original"


def test_existing_staged_folder_stops_before_anything_moves(tmp_path: Path) -> None:
    runner = _ShellRunner(tmp_path)
    runner.add_library()
    (runner.files_dir / f"games_pre_worldchest_{_TAG}").mkdir()

    with pytest.raises(DeviceAccessError, match="already exists"):
        _restore(runner)

    assert (runner.files_dir / "games" / _OLD_WORLD).read_bytes() == b"original"
    assert not (runner.files_dir / f"games_failed_worldchest_{_TAG}").exists()


def test_fake_device_puts_previous_library_back_when_the_restore_fails() -> None:
    staged = f"{REMOTE_FILES_DIR}/games_pre_worldchest_{_TAG}"
    device = FakeAdbDevice(
        serial=_SERIAL,
        files={"minecraftWorlds/OLD/level.dat": b"original"},
        staged_symlinks={f"{staged}/com.mojang"},
    )

    with pytest.raises(DeviceAccessError, match="previous worlds were put back"):
        AdbDeviceAdapter(FakeAdbRunner([device])).restore_worlds_android15_safe(
            _SERIAL,
            {"minecraftWorlds/NEW/level.dat": _level_dat()},
            timestamp_tag=_TAG,
            preserve_unselected=True,
        )

    assert device.files == {"minecraftWorlds/OLD/level.dat": b"original"}
    assert staged not in device.staged_games_dirs
