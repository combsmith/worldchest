"""Failure-path tests that run the real restore script with /bin/sh on temporary folders."""

from __future__ import annotations

import os
import shutil
import struct
import subprocess
from collections.abc import Sequence
from pathlib import Path

import pytest

from worldchest.adapters import adb
from worldchest.adapters.adb import (
    AdbCommandResult,
    AdbDeviceAdapter,
    FakeAdbDevice,
    FakeAdbRunner,
)
from worldchest.domain.models import DeviceAccessError

_SERIAL = "S24_01"
_TAG = "rb_01"
_OLD_WORLD = "com.mojang/minecraftWorlds/OLD/level.dat"
_NEW_WORLD = "com.mojang/minecraftWorlds/NEW/level.dat"


@pytest.fixture(autouse=True)
def _map_device_paths(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Point the adapter's device folders at temporary ones before the script is quoted."""
    files = str(tmp_path / "files")
    monkeypatch.setattr(adb, "REMOTE_FILES_DIR", files)
    monkeypatch.setattr(adb, "REMOTE_GAMES_DIR", f"{files}/games")
    monkeypatch.setattr(adb, "REMOTE_COM_MOJANG", f"{files}/games/com.mojang")
    monkeypatch.setattr(adb, "REMOTE_WORLDS_DIR", f"{files}/games/com.mojang/minecraftWorlds")
    monkeypatch.setattr(adb, "_REMOTE_TMP_DIR", str(tmp_path / "tmp"))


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
            target = Path(args[4])
            shutil.copyfile(args[3], target)
            if self._corrupt_archive:
                target.write_bytes(b"not an archive")
            return AdbCommandResult(0, b"", b"")
        if args[3].startswith("am force-stop ") or (
            self.drop_cleanup and args[3].startswith("rm -f ")
        ):
            return AdbCommandResult(0, b"", b"")
        script = args[3]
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

    assert staged == f"{runner.files_dir}/games_pre_worldchest_{_TAG}"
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
        staged = _restore(runner)
        assert (runner.files_dir / "games" / _NEW_WORLD).is_file()
        assert staged == f"{runner.files_dir}/games_pre_worldchest_{_TAG}"


def test_lost_output_without_a_previous_library_reports_no_staged_folder(tmp_path: Path) -> None:
    assert _restore(_ShellRunner(tmp_path, lose_output=True)) is None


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
    staged = f"{adb.REMOTE_FILES_DIR}/games_pre_worldchest_{_TAG}"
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


def test_staging_marker_alone_does_not_name_the_staged_folder() -> None:
    described = adb._describe_failed_restore(
        f"{adb._STAGED_MARKER_PREFIX}1\n".encode(), "/x/staged"
    )

    assert "could not be confirmed" in described
    confirmed = adb._describe_failed_restore(
        f"{adb._STAGED_MARKER_PREFIX}1\n{adb._ROLLED_BACK_MARKER_PREFIX}0\n".encode(), "/x/staged"
    )
    assert confirmed == "the previous worlds are in /x/staged"


def test_rollback_refuses_to_nest_the_previous_library_in_a_recreated_games_folder(
    tmp_path: Path,
) -> None:
    files = tmp_path / "files"
    files.mkdir()
    (files / "games").mkdir()
    (files / "games_pre").mkdir()
    step = adb._build_rollback_step(
        staged_path=str(files / "games_pre"), failed_path=str(files / "games_failed")
    )
    # games exists again after the first move would have run: simulate by pre-creating it
    done = subprocess.run(
        ["/bin/sh", "-c", step.replace("mv ", "true ", 1)], capture_output=True, check=False
    )

    assert done.stdout.decode().strip() == f"{adb._ROLLED_BACK_MARKER_PREFIX}0"
    assert (files / "games_pre").is_dir()
    assert not (files / "games" / "games_pre").exists()


def test_rollback_undoes_the_move_when_games_reappears_after_the_check(tmp_path: Path) -> None:
    games = Path(adb.REMOTE_GAMES_DIR)
    staged = games.parent / "games_pre"
    (staged / _OLD_WORLD).parent.mkdir(parents=True)
    (staged / _OLD_WORLD).write_bytes(b"original")
    # Stand-in mv that recreates games just before the library is moved back.
    shim = tmp_path / "bin" / "mv"
    shim.parent.mkdir()
    shim.write_text(f'#!/bin/sh\n[ "$2" = "{games}" ] && mkdir "{games}"\nexec /bin/mv "$@"\n')
    shim.chmod(0o755)
    step = adb._build_rollback_step(
        staged_path=str(staged), failed_path=str(tmp_path / "games_failed")
    )

    done = subprocess.run(
        ["/bin/sh", "-c", step],
        capture_output=True,
        check=False,
        env={"PATH": f"{shim.parent}:/usr/bin:/bin"},
    )

    assert done.stdout.decode().strip() == f"{adb._ROLLED_BACK_MARKER_PREFIX}0"
    assert (staged / _OLD_WORLD).read_bytes() == b"original"
    assert list(games.iterdir()) == []


def test_rollback_reports_the_nested_folder_when_moving_out_again_fails(tmp_path: Path) -> None:
    games = Path(adb.REMOTE_GAMES_DIR)
    staged = games.parent / "games_pre"
    (staged / _OLD_WORLD).parent.mkdir(parents=True)
    (staged / _OLD_WORLD).write_bytes(b"original")
    # Stand-in mv that recreates games before the move back, then refuses to move it out again.
    shim = tmp_path / "bin" / "mv"
    shim.parent.mkdir()
    shim.write_text(
        f'#!/bin/sh\n[ "$1" = "{games}/games_pre" ] && exit 1\n'
        f'[ "$2" = "{games}" ] && mkdir "{games}"\nexec /bin/mv "$@"\n'
    )
    shim.chmod(0o755)
    step = adb._build_rollback_step(
        staged_path=str(staged), failed_path=str(tmp_path / "games_failed")
    )

    done = subprocess.run(
        ["/bin/sh", "-c", step],
        capture_output=True,
        check=False,
        env={"PATH": f"{shim.parent}:/usr/bin:/bin"},
    )

    nested = games / "games_pre"
    assert (nested / _OLD_WORLD).read_bytes() == b"original"
    stdout = f"{adb._STAGED_MARKER_PREFIX}1\n".encode() + done.stdout
    described = adb._describe_failed_restore(stdout, str(staged))
    assert described == f"the previous worlds are in {nested}"


def test_stage_call_timeout_names_the_possible_backup_folder() -> None:
    class _TimingOut:
        def run(
            self,
            args: Sequence[str],
            *,
            timeout_sec: float = 120.0,
            max_stdout_bytes: int | None = None,
        ) -> AdbCommandResult:
            _ = (timeout_sec, max_stdout_bytes)
            if args[2] == "shell" and "tar -xzf" in args[3]:
                raise DeviceAccessError("ADB command timed out")
            return AdbCommandResult(0, b"", b"")

    with pytest.raises(DeviceAccessError, match=f"games_pre_worldchest_{_TAG}.*"):
        AdbDeviceAdapter(_TimingOut()).restore_worlds_android15_safe(
            _SERIAL, {"minecraftWorlds/NEW/level.dat": _level_dat()}, timestamp_tag=_TAG
        )
