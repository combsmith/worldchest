"""End-to-end tests for v0.2.0 hardening, telemetry, selective backup, and vault audit."""

from __future__ import annotations

import hashlib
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
from worldchest.cli import main
from worldchest.domain.models import BedrockVersion, StorageLocation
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
) -> Iterator[tuple[int, str, FakeAdbRunner]]:
    runner = FakeAdbRunner(devices or [])
    service = WorldChestService(vault_dir, adb_runner=runner)
    server, csrf_token = create_server(service, host="127.0.0.1", port=0)
    port = int(server.server_address[1])
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield port, csrf_token, runner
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


def _post_json(
    port: int,
    path: str,
    payload: dict[str, object],
    *,
    token: str,
) -> tuple[int, dict[str, object]]:
    status, _headers, raw = _request(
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


def _seed_rich_folder(root: Path) -> Path:
    worlds = root / "minecraftWorlds"
    for wid, name, ver in (
        ("w_main", "Castle Oak", (27, 0, 0, 0, 0)),
        ("w_dup1", "Shared Base", (26, 70, 0, 0, 0)),
        ("w_dup2", "shared base", (26, 70, 0, 0, 0)),
        ("w_default", "My World", (26, 70, 0, 0, 0)),
        ("w_blank", "   ", (26, 70, 0, 0, 0)),
    ):
        wdir = worlds / wid
        (wdir / "db").mkdir(parents=True)
        (wdir / "level.dat").write_bytes(
            build_bedrock_level_dat(
                level_name=name,
                min_compatible_version=ver,
                last_opened_version=ver,
            )
        )
        (wdir / "db" / "000001.ldb").write_bytes(wid.encode("utf-8") * 16)
    (worlds / "w_missing" / "db").mkdir(parents=True)
    (worlds / "w_missing" / "db" / "000001.ldb").write_bytes(b"no-header")
    (worlds / "w_corrupt").mkdir(parents=True)
    (worlds / "w_corrupt" / "level.dat").write_bytes(b"bad-nbt")
    (root / "ud1.dat").write_bytes(b"crash")
    (root / "resource_packs" / "rp").mkdir(parents=True)
    (root / "resource_packs" / "rp" / "manifest.json").write_bytes(b"{}")
    (root / "Screenshots").mkdir(parents=True)
    (root / "Screenshots" / "snap.png").write_bytes(b"pngdata")
    return root


def test_cli_scan_clutter_doctor_selective_backup_verify_all_and_export_guard(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    vault_dir = tmp_path / "vault"
    src_dir = _seed_rich_folder(tmp_path / "com.mojang")
    adb_dev = FakeAdbDevice(
        serial="S24-DIAG",
        model="SM-S921U",
        android_release="15",
        minecraft_version="26.70.0",
        storage_location=StorageLocation.EXTERNAL,
        data_extraction_rules="@xml/data_extraction_rules",
        files={
            "minecraftWorlds/a1/level.dat": build_bedrock_level_dat(
                level_name="A1", min_compatible_version=(26, 70, 0, 0, 0)
            ),
            "minecraftWorlds/a2/level.dat": build_bedrock_level_dat(
                level_name="A2", min_compatible_version=(26, 70, 0, 0, 0)
            ),
            "minecraftWorlds/no_hdr/db/000001.ldb": b"orphan",
            "minecraftWorlds/bad_hdr/level.dat": b"corrupt",
            "ud99.dat": b"skip-me",
        },
    )
    runner = FakeAdbRunner([adb_dev])

    assert main(["--vault", str(vault_dir), "consent", "--adult", "--guardian", "Parent"]) == 0
    capsys.readouterr()

    # Doctor reports dataExtractionRules in JSON and plain text.
    doc_code, doc_json = _run_cli_json(
        capsys, ["--vault", str(vault_dir), "--json", "doctor"], adb_runner=runner
    )
    assert doc_code == 0
    devices = _as_list(_as_dict(doc_json["data"])["devices"])
    assert _as_dict(devices[0])["data_extraction_rules"] == "@xml/data_extraction_rules"
    assert main(["--vault", str(vault_dir), "doctor"], adb_runner=runner) == 0
    assert "Extraction rules: @xml/data_extraction_rules" in capsys.readouterr().out

    # Folder scan reports all 6 clutter flags, unreadable dirs, and skipped categories.
    scan_code, scan_json = _run_cli_json(
        capsys, ["--vault", str(vault_dir), "--json", "scan", "--folder", str(src_dir)]
    )
    assert scan_code == 0
    scan_data = _as_dict(scan_json["data"])
    all_flags = {
        flag
        for item in _as_list(scan_data["clutter"])
        for flag in _as_list(_as_dict(item)["flags"])
    }
    assert all_flags == {
        "default_name",
        "blank_name",
        "duplicate_name",
        "missing_level_dat",
        "corrupt_level_dat",
        "tiny_save",
    }
    skipped = _as_dict(scan_data["skipped_by_category"])
    assert "crash_account_file" in skipped
    assert "excluded_mojang_asset" in skipped
    assert "screenshot" in skipped
    assert main(["--vault", str(vault_dir), "scan", "--folder", str(src_dir)]) == 0
    scan_text = capsys.readouterr().out
    assert "Clutter findings:" in scan_text
    assert "Skipped by category:" in scan_text

    # ADB scan also reports missing/corrupt level.dat and skip telemetry.
    adb_scan_code, adb_scan_json = _run_cli_json(
        capsys,
        ["--vault", str(vault_dir), "--json", "scan", "--adb", "S24-DIAG"],
        adb_runner=runner,
    )
    assert adb_scan_code == 0
    adb_unreadable = {
        _as_dict(item)["world_id"]: _as_dict(item)["reason"]
        for item in _as_list(_as_dict(adb_scan_json["data"])["unreadable_worlds"])
    }
    assert adb_unreadable == {
        "bad_hdr": "corrupt_level_dat",
        "no_hdr": "missing_level_dat",
    }

    # Selective backup from folder (streaming) and ADB.
    b_code, b_json = _run_cli_json(
        capsys,
        [
            "--vault",
            str(vault_dir),
            "--json",
            "backup",
            "--folder",
            str(src_dir),
            "--world-id",
            "w_main",
        ],
    )
    assert b_code == 0
    snap_data = _as_dict(b_json["data"])
    snap_id = str(snap_data["snapshot_id"])
    assert [_as_dict(w)["world_id"] for w in _as_list(snap_data["worlds"])] == ["w_main"]

    adb_b_code, adb_b_json = _run_cli_json(
        capsys,
        [
            "--vault",
            str(vault_dir),
            "--json",
            "backup",
            "--adb",
            "S24-DIAG",
            "--world-id",
            "a1",
        ],
        adb_runner=runner,
    )
    assert adb_b_code == 0
    assert [_as_dict(w)["world_id"] for w in _as_list(_as_dict(adb_b_json["data"])["worlds"])] == [
        "a1"
    ]

    # export-mcworld enforces pre-export downgrade check.
    out_file = tmp_path / "exported.mcworld"
    export_block_code, export_block_json = _run_cli_json(
        capsys,
        [
            "--vault",
            str(vault_dir),
            "--json",
            "export-mcworld",
            "--snapshot",
            snap_id,
            "--world-id",
            "w_main",
            "--output",
            str(out_file),
            "--target-version",
            "26.70",
        ],
    )
    assert export_block_code == 3
    assert _as_dict(export_block_json["error"])["type"] == "VersionIncompatibleError"
    assert not out_file.exists()

    export_ok_code = main(
        [
            "--vault",
            str(vault_dir),
            "export-mcworld",
            "--snapshot",
            snap_id,
            "--world-id",
            "w_main",
            "--output",
            str(out_file),
            "--target-version",
            "26.70",
            "--allow-downgrade",
        ]
    )
    capsys.readouterr()
    assert export_ok_code == 0
    assert out_file.is_file()

    # verify --all succeeds on healthy vault and surfaces orphaned/corrupt/misplaced issues.
    v_code, v_json = _run_cli_json(capsys, ["--vault", str(vault_dir), "--json", "verify", "--all"])
    assert v_code == 0
    assert _as_dict(v_json["data"])["ok"] is True

    orphan_bytes = b"orphan"
    orphan_hash = hashlib.sha256(orphan_bytes).hexdigest()
    orphan_dir = vault_dir / "blobs" / orphan_hash[:2]
    orphan_dir.mkdir(parents=True, exist_ok=True)
    (orphan_dir / orphan_hash).write_bytes(orphan_bytes)
    v_orphan_text_code = main(["--vault", str(vault_dir), "verify", "--all"])
    v_orphan_out = capsys.readouterr().out
    assert v_orphan_text_code == 0
    assert "1 orphaned blob(s)" in v_orphan_out

    (vault_dir / "receipts" / "rcpt-broken.json").write_text("{bad", encoding="utf-8")
    (vault_dir / "blobs" / "stray.bin").write_bytes(b"stray")
    v_fail_code = main(["--vault", str(vault_dir), "verify", "--all"])
    v_fail_err = capsys.readouterr().err
    assert v_fail_code == 4
    assert "Vault failed integrity check" in v_fail_err


def test_web_api_v020_consent_revocation_selective_backup_verify_and_export_guard(
    tmp_path: Path,
) -> None:
    vault_dir = tmp_path / "vault"
    src_dir = _seed_rich_folder(tmp_path / "com.mojang")
    adb_dev = FakeAdbDevice(
        serial="TAB-1",
        minecraft_version="26.70.0",
        data_extraction_rules="@xml/backup_rules",
        files={
            "minecraftWorlds/w1/level.dat": build_bedrock_level_dat(
                level_name="Tab World", min_compatible_version=(26, 70, 0, 0, 0)
            )
        },
    )

    with _live_server(vault_dir, devices=[adb_dev]) as (port, token, _runner):
        # Dashboard carries new additive testids and consent-aware UI logic without innerHTML.
        status, _headers, html_raw = _request(port, "GET", "/")
        assert status == 200
        page = html_raw.decode("utf-8")
        assert 'data-testid="selective-world-ids-input"' in page
        assert 'data-testid="verify-vault-btn"' in page
        assert "Grant adult consent above" in page
        assert "Extraction rules:" in page
        assert "vault-verify-result" in page
        assert "snapshot_errors" in page
        assert "receipt_errors" in page
        assert "duplicate_name" in page
        assert "tiny_save" in page
        assert "innerHTML" not in page

        # Doctor returns data_extraction_rules.
        status, _headers, doc_raw = _request(port, "GET", "/api/adb/doctor?serial=TAB-1")
        assert status == 200
        assert json.loads(doc_raw.decode("utf-8"))["devices"][0]["data_extraction_rules"] == (
            "@xml/backup_rules"
        )

        # Grant consent, scan, selective backup with media, verify vault, export guard.
        status, _ = _post_json(
            port,
            "/api/consent",
            {"guardian_confirmed_adult": True, "guardian_label": "Parent"},
            token=token,
        )
        assert status == 200

        status, scan_res = _post_json(
            port,
            "/api/scan",
            {"source_kind": "folder", "source_path_or_serial": str(src_dir)},
            token=token,
        )
        assert status == 200
        assert int(cast(int, scan_res["clutter_count"])) >= 5
        assert "crash_account_file" in _as_dict(scan_res["skipped_by_category"])

        status, b_res = _post_json(
            port,
            "/api/backup",
            {
                "source_kind": "folder",
                "source_path_or_serial": str(src_dir),
                "world_ids": ["w_main"],
                "include_media": True,
            },
            token=token,
        )
        assert status == 200
        snap = _as_dict(b_res["snapshot"])
        snap_id = str(snap["snapshot_id"])
        assert [_as_dict(w)["world_id"] for w in _as_list(snap["worlds"])] == ["w_main"]

        # Verify vault endpoint.
        status, verify_res = _post_json(port, "/api/vault/verify", {}, token=token)
        assert status == 200
        assert verify_res["ok"] is True

        # Pre-export downgrade check via query params.
        status, _headers, _raw = _request(
            port,
            "GET",
            f"/api/snapshots/{snap_id}/worlds/w_main/mcworld?target_version=26.70",
        )
        assert status == 409
        status, _headers, _raw = _request(
            port,
            "GET",
            f"/api/snapshots/{snap_id}/worlds/w_main/mcworld"
            "?target_version=26.70&allow_version_override=true",
        )
        assert status == 200
        status, _headers, _raw = _request(
            port,
            "GET",
            f"/api/snapshots/{snap_id}/worlds/w_main/mcworld"
            "?target_version=26.70&allow_downgrade=true",
        )
        assert status == 200
        status, _headers, _raw = _request(
            port,
            "GET",
            f"/api/snapshots/{snap_id}/worlds/w_main/mcworld"
            "?target_version=26.70&allow_version_override=false",
        )
        assert status == 409
        status, _headers, _raw = _request(
            port,
            "GET",
            f"/api/snapshots/{snap_id}/worlds/w_main/mcworld?allow_version_override=maybe",
        )
        assert status == 422

        # Explicit include_media=False / include_media=True overrides on selective restore.
        dest_dir = tmp_path / "dest_no_media"
        service = WorldChestService(vault_dir)
        receipt = service.restore_snapshot(
            snap_id,
            target_kind="folder",
            target_path_or_serial=str(dest_dir),
            target_version=BedrockVersion.parse("27.0"),
            include_media=False,
        )
        assert receipt.world_ids == ("w_main",)
        assert not (dest_dir / "Screenshots" / "snap.png").exists()

        dest_with_media = tmp_path / "dest_with_media"
        receipt_media = service.restore_snapshot(
            snap_id,
            target_kind="folder",
            target_path_or_serial=str(dest_with_media),
            world_ids=["w_main"],
            target_version=BedrockVersion.parse("27.0"),
            include_media=True,
        )
        assert receipt_media.world_ids == ("w_main",)
        assert (dest_with_media / "Screenshots" / "snap.png").is_file()

        # Revoke consent -> initialized vault read/verify endpoints fail closed with 403.
        status, _ = _post_json(port, "/api/consent", {"revoke": True}, token=token)
        assert status == 200
        for method, route in (
            ("GET", "/api/snapshots"),
            ("GET", "/api/receipts"),
            ("POST", "/api/vault/verify"),
        ):
            if method == "GET":
                code, _h, _r = _request(port, method, route)
            else:
                code, _ = _post_json(port, route, {}, token=token)
            assert code == 403, f"Expected 403 on {method} {route} after revoke, got {code}"
