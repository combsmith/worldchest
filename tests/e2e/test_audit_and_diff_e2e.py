"""End-to-end tests for FR-17 library readiness audit and FR-18 snapshot diff."""

from __future__ import annotations

import http.client
import json
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import cast

import pytest

from worldchest.adapters.adb import FakeAdbDevice, FakeAdbRunner
from worldchest.app.service import WorldChestService
from worldchest.brand import OFFICIAL_DISCLAIMER
from worldchest.cli import main
from worldchest.domain.models import StorageLocation
from worldchest.domain.nbt import build_bedrock_level_dat
from worldchest.web.server import create_server

pytestmark = pytest.mark.e2e


def _as_dict(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    return value


def _as_list(value: object) -> list[object]:
    assert isinstance(value, list)
    return value


def _run_cli_json(
    capsys: pytest.CaptureFixture[str],
    argv: list[str],
    *,
    adb_runner: FakeAdbRunner | None = None,
) -> tuple[int, dict[str, object]]:
    code = main(argv, adb_runner=adb_runner)
    captured = capsys.readouterr()
    assert captured.out.strip(), f"Expected JSON stdout for {argv!r}, stderr={captured.err!r}"
    return code, _as_dict(json.loads(captured.out))


@contextmanager
def _live_server(
    vault_dir: Path,
    *,
    devices: list[FakeAdbDevice] | None = None,
) -> Iterator[tuple[int, str]]:
    runner = FakeAdbRunner(devices or [])
    service = WorldChestService(vault_dir, adb_runner=runner)
    server, csrf_token = create_server(service, host="127.0.0.1", port=0)
    port = int(server.server_address[1])
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield port, csrf_token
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
) -> tuple[int, bytes]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        conn.request(method, path, body=body, headers=headers or {})
        resp = conn.getresponse()
        return resp.status, resp.read()
    finally:
        conn.close()


def _post_json(
    port: int,
    path: str,
    payload: dict[str, object],
    *,
    token: str,
) -> tuple[int, dict[str, object]]:
    status, raw = _request(
        port,
        "POST",
        path,
        body=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "X-WorldChest-Token": token,
        },
    )
    return status, _as_dict(json.loads(raw.decode("utf-8")))


def _write_world(
    root: Path,
    world_id: str,
    name: str,
    *,
    min_ver: tuple[int, int, int, int, int] = (26, 70, 0, 0, 0),
    last_ver: tuple[int, int, int, int, int] = (26, 70, 0, 0, 0),
    ldb_files: dict[str, bytes] | None = None,
    experimental: bool = False,
) -> None:
    wdir = root / "minecraftWorlds" / world_id
    (wdir / "db").mkdir(parents=True, exist_ok=True)
    (wdir / "level.dat").write_bytes(
        build_bedrock_level_dat(
            level_name=name,
            min_compatible_version=min_ver,
            last_opened_version=last_ver,
            experiments={"upcoming_creator_features": True} if experimental else None,
        )
    )
    for fname, payload in (ldb_files or {"000001.ldb": b"chunk-a"}).items():
        (wdir / "db" / fname).write_bytes(payload)


def _seed_audit_folder(root: Path) -> Path:
    _write_world(
        root,
        "w_exp",
        "Sky Lab",
        min_ver=(27, 0, 0, 0, 0),
        last_ver=(27, 0, 0, 0, 0),
        ldb_files={"000001.ldb": b"a" * 600_000},
        experimental=True,
    )
    _write_world(
        root,
        "w_blank",
        "   ",
        min_ver=(26, 70, 0, 0, 0),
        last_ver=(26, 70, 0, 0, 0),
    )
    _write_world(
        root,
        "w_keep",
        "Castle Oak",
        min_ver=(26, 60, 0, 0, 0),
        last_ver=(26, 60, 0, 0, 0),
    )
    _write_world(
        root,
        "w_drop",
        "Old Camp",
        min_ver=(26, 60, 0, 0, 0),
        last_ver=(26, 60, 0, 0, 0),
    )
    _write_world(
        root,
        "w_default",
        "My World",
        min_ver=(26, 60, 0, 0, 0),
        last_ver=(26, 60, 0, 0, 0),
    )
    (root / "minecraftWorlds" / "w_corrupt").mkdir(parents=True, exist_ok=True)
    (root / "minecraftWorlds" / "w_corrupt" / "level.dat").write_bytes(b"corrupt")
    return root


def _make_adb_device() -> FakeAdbDevice:
    return FakeAdbDevice(
        serial="TAB-AUDIT",
        model="Galaxy Tab S9",
        android_release="15",
        minecraft_version="26.70.0",
        storage_location=StorageLocation.EXTERNAL,
        files={
            "minecraftWorlds/a1/level.dat": build_bedrock_level_dat(
                level_name="Tab Base", min_compatible_version=(26, 70, 0, 0, 0)
            ),
            "minecraftWorlds/a1/db/000001.ldb": b"tab-chunk",
            "minecraftWorlds/a_blank/level.dat": build_bedrock_level_dat(
                level_name="", min_compatible_version=(26, 70, 0, 0, 0)
            ),
            "minecraftWorlds/a_miss/db/000001.ldb": b"no-level-dat",
        },
    )


def test_cli_audit_across_folder_adb_and_snapshot_and_revoked_consent(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    vault_dir = tmp_path / "vault"
    src_dir = _seed_audit_folder(tmp_path / "com.mojang")
    runner = FakeAdbRunner([_make_adb_device()])

    assert main(["--vault", str(vault_dir), "consent", "--adult", "--guardian", "Parent"]) == 0
    capsys.readouterr()

    # Folder audit with compatible target 27.0 (JSON).
    code, res = _run_cli_json(
        capsys,
        [
            "--vault",
            str(vault_dir),
            "--json",
            "audit",
            "--folder",
            str(src_dir),
            "--target-version",
            "27.0",
        ],
    )
    assert code == 0
    data = _as_dict(res["data"])
    assert data["source_kind"] == "folder"
    assert data["world_count"] == 5
    assert data["meaningful_world_count"] == 4
    assert data["unreadable_world_count"] == 1
    assert data["exceeds_realms_3_slot_trial"] is True
    assert data["experimental_world_ids"] == ["w_exp"]
    compat = _as_dict(data["compatibility"])
    assert compat["compatible"] is True
    assert compat["fully_verified"] is False
    assert "w_corrupt" in _as_list(compat["unverified_world_ids"])

    # Empty/whitespace folder target fails loud instead of walking CWD.
    with pytest.raises(ValueError, match="must not be empty"):
        WorldChestService(vault_dir).audit_library(
            source_kind="folder", source_path_or_serial_or_id="   "
        )

    # Folder audit with older target 1.19.0 returns exit 0 with compatible=False + plain text.
    text_code = main(
        [
            "--vault",
            str(vault_dir),
            "audit",
            "--folder",
            str(src_dir),
            "--target-version",
            "1.19.0",
        ]
    )
    text_out = capsys.readouterr().out
    assert text_code == 0
    assert "Experimental worlds:  1 (w_exp)" in text_out
    assert "! w_corrupt: [corrupt_level_dat]" in text_out
    assert "Compatibility: compatible=no, target=1.19.0" in text_out
    assert "w_exp:" in text_out
    assert OFFICIAL_DISCLAIMER in text_out

    # ADB audit detects blank title and missing level.dat.
    adb_code, adb_res = _run_cli_json(
        capsys,
        ["--vault", str(vault_dir), "--json", "audit", "--adb", "TAB-AUDIT"],
        adb_runner=runner,
    )
    assert adb_code == 0
    adb_data = _as_dict(adb_res["data"])
    assert adb_data["source_kind"] == "adb"
    assert adb_data["unreadable_world_count"] == 1
    adb_flags = {
        _as_dict(item)["world_id"]: _as_list(_as_dict(item)["flags"])
        for item in _as_list(adb_data["clutter"])
    }
    assert "blank_name" in adb_flags["a_blank"]
    assert "missing_level_dat" in adb_flags["a_miss"]

    # Snapshot audit preserves blank_name detection from stored metadata blobs.
    b_code, b_res = _run_cli_json(
        capsys, ["--vault", str(vault_dir), "--json", "backup", "--folder", str(src_dir)]
    )
    assert b_code == 0
    snap_id = str(_as_dict(b_res["data"])["snapshot_id"])
    s_code, s_res = _run_cli_json(
        capsys, ["--vault", str(vault_dir), "--json", "audit", "--snapshot", snap_id]
    )
    assert s_code == 0
    snap_flags = {
        _as_dict(item)["world_id"]: _as_list(_as_dict(item)["flags"])
        for item in _as_list(_as_dict(s_res["data"])["clutter"])
    }
    assert "blank_name" in snap_flags["w_blank"]

    # Revoking consent blocks audit with exit 2.
    assert main(["--vault", str(vault_dir), "consent", "--revoke"]) == 0
    capsys.readouterr()
    assert main(["--vault", str(vault_dir), "audit", "--folder", str(src_dir)]) == 2
    capsys.readouterr()


def test_cli_diff_reports_added_removed_modified_and_unchanged_worlds(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    vault_dir = tmp_path / "vault"
    src_dir = tmp_path / "com.mojang"
    _write_world(src_dir, "w_keep", "Castle Oak", min_ver=(26, 60, 0, 0, 0))
    _write_world(src_dir, "w_mod", "Starter", min_ver=(26, 60, 0, 0, 0))
    _write_world(src_dir, "w_drop", "Old Camp", min_ver=(26, 60, 0, 0, 0))

    assert main(["--vault", str(vault_dir), "consent", "--adult", "--guardian", "Parent"]) == 0
    capsys.readouterr()

    code1, b1 = _run_cli_json(
        capsys, ["--vault", str(vault_dir), "--json", "backup", "--folder", str(src_dir)]
    )
    assert code1 == 0
    snap_a = str(_as_dict(b1["data"])["snapshot_id"])

    # Mutate library: remove w_drop, modify w_mod (rename + upgrade + new .ldb), add w_new.
    for child in (src_dir / "minecraftWorlds" / "w_drop" / "db").iterdir():
        child.unlink()
    (src_dir / "minecraftWorlds" / "w_drop" / "db").rmdir()
    (src_dir / "minecraftWorlds" / "w_drop" / "level.dat").unlink()
    (src_dir / "minecraftWorlds" / "w_drop").rmdir()
    _write_world(
        src_dir,
        "w_mod",
        "Citadel",
        min_ver=(27, 0, 0, 0, 0),
        last_ver=(27, 0, 0, 0, 0),
        ldb_files={"000001.ldb": b"chunk-a", "000002.ldb": b"chunk-b-longer"},
    )
    _write_world(src_dir, "w_new", "Harbor", min_ver=(27, 0, 0, 0, 0))

    code2, b2 = _run_cli_json(
        capsys, ["--vault", str(vault_dir), "--json", "backup", "--folder", str(src_dir)]
    )
    assert code2 == 0
    snap_b = str(_as_dict(b2["data"])["snapshot_id"])

    d_code, d_res = _run_cli_json(
        capsys,
        ["--vault", str(vault_dir), "--json", "diff", "--from", snap_a, "--to", snap_b],
    )
    assert d_code == 0
    d_data = _as_dict(d_res["data"])
    assert [_as_dict(w)["world_id"] for w in _as_list(d_data["added_worlds"])] == ["w_new"]
    assert [_as_dict(w)["world_id"] for w in _as_list(d_data["removed_worlds"])] == ["w_drop"]
    modified = _as_list(d_data["modified_worlds"])
    assert [_as_dict(w)["world_id"] for w in modified] == ["w_mod"]
    mod_entry = _as_dict(modified[0])
    assert mod_entry["old_level_name"] == "Starter"
    assert mod_entry["new_level_name"] == "Citadel"
    assert mod_entry["ldb_file_count_delta"] == 1
    assert d_data["unchanged_world_ids"] == ["w_keep"]

    # Plain-text diff contains summary, world shifts, and official disclaimer.
    t_code = main(["--vault", str(vault_dir), "diff", "--from", snap_a, "--to", snap_b])
    t_out = capsys.readouterr().out
    assert t_code == 0
    assert "1 added, 1 removed, 1 modified, 1 unchanged" in t_out
    assert "Starter -> Citadel" in t_out
    assert "min 26.60.0 -> 27.0.0" in t_out
    assert OFFICIAL_DISCLAIMER in t_out

    # Missing snapshot fails with exit 1; revoked consent fails with exit 2.
    assert main(["--vault", str(vault_dir), "diff", "--from", "snap-missing", "--to", snap_b]) == 1
    capsys.readouterr()
    assert main(["--vault", str(vault_dir), "consent", "--revoke"]) == 0
    capsys.readouterr()
    assert main(["--vault", str(vault_dir), "diff", "--from", snap_a, "--to", snap_b]) == 2
    capsys.readouterr()


def test_web_api_and_ui_audit_and_diff_endpoints(tmp_path: Path) -> None:
    vault_dir = tmp_path / "vault"
    src_dir = _seed_audit_folder(tmp_path / "com.mojang")

    with _live_server(vault_dir, devices=[_make_adb_device()]) as (port, token):
        # Dashboard HTML exposes all 6 required data-testid markers without innerHTML.
        status, html_raw = _request(port, "GET", "/")
        assert status == 200
        page = html_raw.decode("utf-8")
        for testid in (
            "audit-form",
            "audit-submit-btn",
            "audit-results",
            "diff-form",
            "diff-submit-btn",
            "diff-results",
        ):
            assert f'data-testid="{testid}"' in page
        assert "innerHTML" not in page

        # Audit requires CSRF token and consent.
        unauth_status, _ = _post_json(
            port,
            "/api/audit",
            {"source_kind": "folder", "source_path_or_serial_or_id": str(src_dir)},
            token=f"invalid-{token}",
        )
        assert unauth_status == 403
        noconsent_status, _ = _post_json(
            port,
            "/api/audit",
            {"source_kind": "folder", "source_path_or_serial_or_id": str(src_dir)},
            token=token,
        )
        assert noconsent_status == 403

        # Grant consent and verify both documented and alias payload keys on /api/audit.
        c_status, _ = _post_json(
            port,
            "/api/consent",
            {"guardian_confirmed_adult": True, "guardian_label": "Parent"},
            token=token,
        )
        assert c_status == 200

        a1_status, a1_res = _post_json(
            port,
            "/api/audit",
            {
                "source_kind": "folder",
                "source_path_or_serial_or_id": str(src_dir),
                "target_version": [27, 0, 0, 0, 0],
            },
            token=token,
        )
        assert a1_status == 200
        assert a1_res["world_count"] == 5
        assert _as_dict(a1_res["compatibility"])["compatible"] is True

        a2_status, a2_res = _post_json(
            port,
            "/api/audit",
            {"source_kind": "adb", "source_path_or_serial": "TAB-AUDIT"},
            token=token,
        )
        assert a2_status == 200
        assert a2_res["source_kind"] == "adb"
        assert a2_res["world_count"] == 2

        bad_kind_status, _ = _post_json(
            port,
            "/api/audit",
            {"source_kind": "cloud", "source_path_or_serial_or_id": "x"},
            token=token,
        )
        assert bad_kind_status == 400

        missing_target_status, missing_target_res = _post_json(
            port,
            "/api/audit",
            {"source_kind": "folder"},
            token=token,
        )
        assert missing_target_status == 422
        assert "source_path_or_serial_or_id" in str(missing_target_res["error"])

        miss_snap_status, _ = _post_json(
            port,
            "/api/audit",
            {"source_kind": "snapshot", "source_path_or_serial_or_id": "snap-missing"},
            token=token,
        )
        assert miss_snap_status == 404

        # Create two snapshots and exercise GET /api/snapshots/diff + snapshot audit.
        b1_status, b1_res = _post_json(
            port,
            "/api/backup",
            {"source_kind": "folder", "source_path_or_serial": str(src_dir)},
            token=token,
        )
        assert b1_status == 200
        snap_a = str(_as_dict(b1_res["snapshot"])["snapshot_id"])

        _write_world(src_dir, "w_extra", "Added Tower", min_ver=(27, 0, 0, 0, 0))
        b2_status, b2_res = _post_json(
            port,
            "/api/backup",
            {"source_kind": "folder", "source_path_or_serial": str(src_dir)},
            token=token,
        )
        assert b2_status == 200
        snap_b = str(_as_dict(b2_res["snapshot"])["snapshot_id"])

        sa_status, sa_res = _post_json(
            port,
            "/api/audit",
            {"source_kind": "snapshot", "source_path_or_serial_or_id": snap_b},
            token=token,
        )
        assert sa_status == 200
        assert sa_res["world_count"] == 6
        assert sa_res["meaningful_world_count"] == 5
        assert sa_res["unreadable_world_count"] == 1

        missing_q_status, _ = _request(port, "GET", f"/api/snapshots/diff?from={snap_a}")
        assert missing_q_status == 422

        notfound_status, _ = _request(
            port, "GET", f"/api/snapshots/diff?from={snap_a}&to=snap-missing"
        )
        assert notfound_status == 404

        diff_status, diff_raw = _request(
            port, "GET", f"/api/snapshots/diff?from={snap_a}&to={snap_b}"
        )
        assert diff_status == 200
        diff_data = _as_dict(json.loads(diff_raw.decode("utf-8")))
        assert [_as_dict(w)["world_id"] for w in _as_list(diff_data["added_worlds"])] == ["w_extra"]
        assert int(cast(int, diff_data["total_bytes_delta"])) > 0

        # Revoking consent blocks both diff and audit with 403.
        r_status, _ = _post_json(port, "/api/consent", {"revoke": True}, token=token)
        assert r_status == 200
        rev_diff_status, _ = _request(port, "GET", f"/api/snapshots/diff?from={snap_a}&to={snap_b}")
        assert rev_diff_status == 403
        rev_audit_status, _ = _post_json(
            port,
            "/api/audit",
            {"source_kind": "folder", "source_path_or_serial_or_id": str(src_dir)},
            token=token,
        )
        assert rev_audit_status == 403
