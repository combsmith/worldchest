"""Unit tests for com.mojang path validation, Include/Skip filter, and CLI arg safety."""

from __future__ import annotations

import pytest

from worldchest.domain.filter import (
    FilterDecision,
    classify_com_mojang_path,
    safe_world_cli_arg,
    validate_safe_relative_path,
)
from worldchest.domain.models import UnsafeArchiveError


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("minecraftWorlds/abc=/level.dat", "minecraftWorlds/abc=/level.dat"),
        (
            "./minecraftWorlds/-3yMZcw6CwA=/db/000005.ldb",
            "minecraftWorlds/-3yMZcw6CwA=/db/000005.ldb",
        ),
        (".//./minecraftWorlds\\abc=\\db\\\\000001.ldb", "minecraftWorlds/abc=/db/000001.ldb"),
        ("archive.zip", "archive.zip"),
    ],
)
def test_validate_safe_relative_path_normalizes_valid_paths(raw: str, expected: str) -> None:
    assert validate_safe_relative_path(raw) == expected


@pytest.mark.parametrize(
    "unsafe",
    [
        "",
        ".",
        "./",
        "//",
        "/etc/passwd",
        "\\windows\\system32\\cmd.exe",
        "../outside.dat",
        "minecraftWorlds/../../secret",
        "minecraftWorlds/abc/..",
        "C:/Users/example/file.dat",
        "./D:\\folder\\file.dat",
        "minecraftWorlds/abc\x00/level.dat",
        "minecraftWorlds/abc\n/level.dat",
        "minecraftWorlds/abc\x7f/level.dat",
    ],
)
def test_validate_safe_relative_path_rejects_traversal_and_unsafe_paths(unsafe: str) -> None:
    with pytest.raises(UnsafeArchiveError):
        validate_safe_relative_path(unsafe)


@pytest.mark.parametrize(
    ("path", "expected_included", "expected_category"),
    [
        ("ud123456.dat", False, "crash_account_file"),
        ("UD999.DAT", False, "crash_account_file"),
        ("minecraftpe/options.txt", False, "crash_settings_dir"),
        ("minecraftpe", False, "crash_settings_dir"),
        ("Screenshots/minecraftpe/x.png", False, "crash_settings_dir"),
        ("archive.zip", False, "excluded_archive"),
        ("resource_packs/pack1/manifest.json", False, "excluded_mojang_asset"),
        ("behavior_packs/bp1/manifest.json", False, "excluded_mojang_asset"),
        ("skin_packs/sp1/skins.json", False, "excluded_mojang_asset"),
        ("world_templates/wt1/level.dat", False, "excluded_mojang_asset"),
        ("premium_cache/item/data.bin", False, "excluded_mojang_asset"),
        ("persona/profile.json", False, "excluded_mojang_asset"),
        ("treatments/t1/config.json", False, "excluded_mojang_asset"),
        ("minecraftWorlds/-3yMZcw6CwA=/item.ent", False, "excluded_entitlement"),
        ("top_level.ENT", False, "excluded_entitlement"),
        ("minecraftWorlds/-3yMZcw6CwA=/db/LOCK", False, "excluded_lock_file"),
        ("minecraftWorlds/abc=/db/lock", False, "excluded_lock_file"),
        ("minecraftWorlds/-3yMZcw6CwA=/level.dat", True, "world"),
        ("minecraftWorlds/-3yMZcw6CwA=/db/000005.ldb", True, "world"),
        ("minecraftWorlds/abc=/archive.zip", False, "excluded_archive"),
        ("minecraftWorlds/abc=", False, "unrecognized_path"),
        ("random_file.txt", False, "unrecognized_path"),
    ],
)
def test_classify_com_mojang_path_rules(
    path: str,
    expected_included: bool,
    expected_category: str,
) -> None:
    decision = classify_com_mojang_path(path)
    assert isinstance(decision, FilterDecision)
    assert decision.included is expected_included
    assert decision.category == expected_category
    assert decision.reason


@pytest.mark.parametrize(
    ("path", "include_media", "expected_included", "expected_category"),
    [
        ("Screenshots/shot1.png", False, False, "screenshot"),
        ("Screenshots/shot1.png", True, True, "screenshot"),
        ("custom_skins/alex_alt.png", False, False, "custom_skin"),
        ("custom_skins/alex_alt.png", True, True, "custom_skin"),
    ],
)
def test_classify_com_mojang_path_media_toggle(
    path: str,
    include_media: bool,
    expected_included: bool,
    expected_category: str,
) -> None:
    decision = classify_com_mojang_path(path, include_media=include_media)
    assert decision.included is expected_included
    assert decision.category == expected_category


def test_safe_world_cli_arg_prefixes_leading_dash_and_rejects_bad_ids() -> None:
    assert safe_world_cli_arg("-3yMZcw6CwA=") == "./-3yMZcw6CwA="
    assert safe_world_cli_arg("CastleOak_1") == "./CastleOak_1"

    for bad_id in ("", ".", "..", "a/b", "a\\b", "abc\x00def", "abc\ndef"):
        with pytest.raises(UnsafeArchiveError):
            safe_world_cli_arg(bad_id)


@pytest.mark.parametrize(
    "path",
    [
        "minecraftWorlds/abc=/ud123.dat",
        "minecraftWorlds/abc=/minecraftpe/options.txt",
        "minecraftWorlds/abc=/resource_packs/pack/manifest.json",
        "minecraftWorlds/abc=/behavior_packs/p/x.json",
        "development_resource_packs/dp1/manifest.json",
        "development_behavior_packs/dp2/manifest.json",
        "development_skin_packs/dp3/skins.json",
        "minecraftWorlds/abc=/development_resource_packs/dp1/manifest.json",
        "minecraftWorlds/abc=/development_behavior_packs/dp2/manifest.json",
        "minecraftWorlds/abc=/development_skin_packs/dp3/skins.json",
    ],
)
def test_nested_excluded_paths_are_skipped(path: str) -> None:
    assert not classify_com_mojang_path(path).included


@pytest.mark.parametrize(
    ("path", "expected_category"),
    [
        ("Screenshots/minecraftpe/options.txt", "crash_settings_dir"),
        ("Screenshots/resource_packs/pack1/manifest.json", "excluded_mojang_asset"),
        ("Screenshots/persona/profile.json", "excluded_mojang_asset"),
        ("custom_skins/skin_packs/sp1/skins.json", "excluded_mojang_asset"),
        ("custom_skins/minecraftpe/x.png", "crash_settings_dir"),
    ],
)
@pytest.mark.parametrize("include_media", [False, True])
def test_media_nested_excluded_dirs_are_always_skipped(
    path: str, expected_category: str, include_media: bool
) -> None:
    decision = classify_com_mojang_path(path, include_media=include_media)
    assert decision.included is False
    assert decision.category == expected_category


@pytest.mark.parametrize(
    "path",
    [
        "minecraftWorlds/persona/level.dat",
        "minecraftWorlds/my_packs/level.dat",
        "minecraftWorlds/minecraftpe/level.dat",
        "minecraftWorlds/abc=/world_resource_packs.json",
        "minecraftWorlds/abc=/world_behavior_packs.json",
        "minecraftWorlds/abc=/level.dat",
    ],
)
def test_ordinary_world_paths_remain_included(path: str) -> None:
    assert classify_com_mojang_path(path).included


def test_nested_minecraftpe_excluded_even_with_media_enabled() -> None:
    decision = classify_com_mojang_path("Screenshots/minecraftpe/x.png", include_media=True)
    assert decision.included is False
    assert decision.category == "crash_settings_dir"
