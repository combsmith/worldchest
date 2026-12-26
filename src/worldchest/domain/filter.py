"""Path safety validation, Include/Skip filtering, and CLI argument hardening."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

from worldchest.domain.models import UnsafeArchiveError

_DRIVE_PREFIX_RE = re.compile(r"^[A-Za-z]:")

_EXCLUDED_MOJANG_DIRS = frozenset(
    {
        "resource_packs",
        "behavior_packs",
        "skin_packs",
        "world_templates",
        "premium_cache",
        "persona",
        "treatments",
    }
)

_MEDIA_SPECS: dict[str, tuple[str, str]] = {
    "screenshots": ("screenshot", "screenshot"),
    "custom_skins": ("custom_skin", "custom skin"),
}


@dataclass(frozen=True)
class FilterDecision:
    """Outcome of applying the WorldChest Include/Skip filter to a com.mojang path."""

    included: bool
    reason: str
    category: str


def _has_control_chars(value: str) -> bool:
    return any(ord(ch) < 32 or ord(ch) == 127 for ch in value)


def validate_safe_relative_path(rel_path: str) -> str:
    """Validate and normalize a relative POSIX path, blocking traversal and drive prefixes."""
    if "\x00" in rel_path or _has_control_chars(rel_path):
        raise UnsafeArchiveError(f"Unsafe control character in path: {rel_path!r}")
    normalized = rel_path.replace("\\", "/")
    if normalized.startswith("/") or _DRIVE_PREFIX_RE.match(normalized):
        raise UnsafeArchiveError(f"Absolute or drive-prefixed path is not allowed: {rel_path!r}")

    cleaned: list[str] = []
    for segment in normalized.split("/"):
        if segment == "..":
            raise UnsafeArchiveError(f"Path traversal segment '..' is not allowed: {rel_path!r}")
        if segment in ("", "."):
            continue
        cleaned.append(segment)

    if not cleaned:
        raise UnsafeArchiveError(f"Relative path cannot be empty: {rel_path!r}")
    if _DRIVE_PREFIX_RE.match(cleaned[0]):
        raise UnsafeArchiveError(f"Drive-prefixed path is not allowed: {rel_path!r}")
    return "/".join(cleaned)


def _is_excluded_mojang_dir(seg_lower: str) -> bool:
    return seg_lower in _EXCLUDED_MOJANG_DIRS or seg_lower.endswith("_packs")


def _classify_hard_excluded(parts: list[str]) -> FilterDecision | None:
    top = parts[0]
    top_lower = top.lower()
    filename_lower = parts[-1].lower()

    if filename_lower.startswith("ud") and filename_lower.endswith(".dat"):
        return FilterDecision(
            included=False,
            reason="Crash-prone account metadata file (ud*.dat)",
            category="crash_account_file",
        )
    nested_dirs = parts[2:-1] if top_lower == "minecraftworlds" else parts[1:-1]
    nested_tail = parts[2:] if top_lower == "minecraftworlds" else parts[1:]
    if top_lower == "minecraftpe" or any(part.lower() == "minecraftpe" for part in nested_tail):
        return FilterDecision(
            included=False,
            reason="Crash-prone client settings directory (minecraftpe/)",
            category="crash_settings_dir",
        )
    if filename_lower == "archive.zip":
        return FilterDecision(
            included=False,
            reason="Excluded pre-existing archive.zip bundle",
            category="excluded_archive",
        )
    if filename_lower.endswith(".ent"):
        return FilterDecision(
            included=False,
            reason="Excluded Marketplace entitlement file (*.ent)",
            category="excluded_entitlement",
        )
    matched_excluded_dir: str | None = None
    if _is_excluded_mojang_dir(top_lower):
        matched_excluded_dir = top
    else:
        for part in nested_dirs:
            if _is_excluded_mojang_dir(part.lower()):
                matched_excluded_dir = part
                break
    if matched_excluded_dir is not None:
        return FilterDecision(
            included=False,
            reason=f"Excluded Mojang/Marketplace asset directory ({matched_excluded_dir}/)",
            category="excluded_mojang_asset",
        )
    if (
        top_lower == "minecraftworlds"
        and len(parts) >= 4
        and parts[-2].lower() == "db"
        and filename_lower == "lock"
    ):
        return FilterDecision(
            included=False,
            reason="Excluded LevelDB runtime LOCK file",
            category="excluded_lock_file",
        )
    return None


def classify_com_mojang_path(rel_path: str, *, include_media: bool = False) -> FilterDecision:
    """Classify a path relative to com.mojang under the WorldChest Include/Skip rules."""
    safe_path = validate_safe_relative_path(rel_path)
    parts = safe_path.split("/")
    excluded = _classify_hard_excluded(parts)
    if excluded is not None:
        return excluded

    top_lower = parts[0].lower()
    if top_lower == "minecraftworlds" and len(parts) >= 3:
        return FilterDecision(
            included=True,
            reason="Included Minecraft world file",
            category="world",
        )

    media_spec = _MEDIA_SPECS.get(top_lower)
    if media_spec is not None and len(parts) >= 2:
        category, label = media_spec
        if include_media:
            return FilterDecision(
                included=True,
                reason=f"Included player {label}",
                category=category,
            )
        return FilterDecision(
            included=False,
            reason=f"Skipped {label} (media backup disabled)",
            category=category,
        )

    return FilterDecision(
        included=False,
        reason="Unrecognized com.mojang path",
        category="unrecognized_path",
    )


def summarize_skipped_paths(
    entries: Iterable[tuple[str, int]],
    *,
    include_media: bool = False,
) -> dict[str, dict[str, object]]:
    """Summarize excluded com.mojang paths by category with count, bytes, and reason."""
    totals: dict[str, tuple[int, int, str]] = {}
    for rel_path, size_bytes in entries:
        if isinstance(size_bytes, bool) or not isinstance(size_bytes, int) or size_bytes < 0:
            raise ValueError(f"Expected non-negative integer size_bytes, got {size_bytes!r}")
        decision = classify_com_mojang_path(rel_path, include_media=include_media)
        if decision.included:
            continue
        count, byte_total, reason = totals.get(decision.category, (0, 0, decision.reason))
        totals[decision.category] = (count + 1, byte_total + size_bytes, reason)
    return {
        category: {"count": count, "bytes": byte_total, "reason": reason}
        for category, (count, byte_total, reason) in sorted(totals.items())
    }


def safe_world_cli_arg(world_id: str) -> str:
    """Prefix a validated world directory ID with './' so leading '-' cannot act as a flag."""
    if (
        not world_id
        or world_id in {".", ".."}
        or "/" in world_id
        or "\\" in world_id
        or "\x00" in world_id
        or _has_control_chars(world_id)
    ):
        raise UnsafeArchiveError(f"Unsafe world directory ID: {world_id!r}")
    return f"./{world_id}"
