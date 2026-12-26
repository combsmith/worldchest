"""Brand compliance constants and copy validation for WorldChest.

Enforces the Minecraft Usage Guidelines Naming rule and mandatory disclosures:
"Minecraft" appears only as a secondary title, never in the brand, domain,
handles, or package names.
"""

from __future__ import annotations

import re

BRAND_NAME = "WorldChest"
SECONDARY_TAGLINE = "Backup, restore, and version history for Minecraft Bedrock worlds"
OFFICIAL_DISCLAIMER = (
    "NOT AN OFFICIAL MINECRAFT PRODUCT. NOT APPROVED BY OR ASSOCIATED WITH MOJANG OR MICROSOFT."
)
PUBLISHER_NAME = "CombSmith LLC"
SUPPORT_EMAIL = "support@combsmith.com"
CANONICAL_SITE_URL = "https://worldchest.combsmith.com/"

_PROHIBITED_BRAND_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "prohibited 'Minecraft' prefix before WorldChest brand name",
        re.compile(r"\bminecraft\s+worldchest\b", re.IGNORECASE),
    ),
    (
        "prohibited 'Minecraft' used inside a domain name or handle",
        re.compile(
            r"(?:https?://|@)[a-z0-9._-]*minecraft[a-z0-9._-]*\.(?:com|app|net|org|io)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "prohibited 'Minecraft' handle starting with @",
        re.compile(r"@[a-z0-9._-]*minecraft[a-z0-9._-]*\b", re.IGNORECASE),
    ),
)


def format_brand_banner() -> str:
    """Return the standard CLI/console banner carrying required disclosures."""
    return (
        f"{BRAND_NAME} — {SECONDARY_TAGLINE}\n"
        f"{OFFICIAL_DISCLAIMER}\n"
        f"Published by {PUBLISHER_NAME} | Contact: {SUPPORT_EMAIL} | {CANONICAL_SITE_URL}"
    )


def validate_brand_copy(text: str, *, require_publisher_contact: bool = False) -> list[str]:
    """Validate user-facing copy against the Naming rule and Usage Guidelines."""
    violations: list[str] = []
    if OFFICIAL_DISCLAIMER not in text:
        violations.append("missing official non-affiliation disclaimer")
    for message, pattern in _PROHIBITED_BRAND_PATTERNS:
        if pattern.search(text):
            violations.append(message)
    if require_publisher_contact:
        if PUBLISHER_NAME not in text:
            violations.append(f"missing publisher name ({PUBLISHER_NAME})")
        if SUPPORT_EMAIL not in text:
            violations.append(f"missing direct contact email ({SUPPORT_EMAIL})")
    return violations
