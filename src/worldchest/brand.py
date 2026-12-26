"""Brand compliance constants and copy validation for WorldChest.

Enforces the Minecraft Usage Guidelines Naming rule and mandatory disclosures:
"Minecraft" appears only as a secondary title, never in the brand, domain,
handles, or package names.
"""

from __future__ import annotations

import re

BRAND_NAME = "WorldChest"
SECONDARY_TAGLINE = "Backup, restore, and version history for Minecraft Bedrock worlds"
SECONDARY_TITLE = SECONDARY_TAGLINE
OFFICIAL_DISCLAIMER = (
    "NOT AN OFFICIAL MINECRAFT PRODUCT. NOT APPROVED BY OR ASSOCIATED WITH MOJANG OR MICROSOFT."
)
PUBLISHER_NAME = "CombSmith LLC"
PUBLISHER = PUBLISHER_NAME
SUPPORT_EMAIL = "support@combsmith.com"
CANONICAL_SITE_URL = "https://worldchest.combsmith.com/"
CANONICAL_URL = CANONICAL_SITE_URL

_PROHIBITED_BRAND_COMPOUND_RE = re.compile(
    r"\bminecraft[ \t_-]*worldchest\b|\bworldchest[ \t_-]*minecraft\b",
    re.IGNORECASE,
)
_HOST_TOKEN_RE = re.compile(
    r"(?<![a-z0-9._-])(?P<prefix>https?://|@)?(?P<host>[a-z0-9-]+(?:\.[a-z0-9-]+)+)",
    re.IGNORECASE,
)
_HANDLE_TOKEN_RE = re.compile(r"(?<![a-z0-9._-])@(?P<handle>[a-z0-9._-]+)", re.IGNORECASE)
_COMMON_TLDS = frozenset(
    {
        "com",
        "app",
        "net",
        "org",
        "io",
        "dev",
        "co",
        "gg",
        "ai",
        "xyz",
        "me",
        "us",
        "uk",
        "ca",
        "edu",
        "gov",
        "info",
        "biz",
        "tech",
        "cloud",
        "online",
        "site",
        "store",
        "tools",
    }
)


def format_brand_banner() -> str:
    """Return the standard CLI/console banner carrying required disclosures."""
    return (
        f"{BRAND_NAME} — {SECONDARY_TAGLINE}\n"
        f"{OFFICIAL_DISCLAIMER}\n"
        f"Published by {PUBLISHER_NAME} | Contact: {SUPPORT_EMAIL} | {CANONICAL_SITE_URL}"
    )


format_compliance_banner = format_brand_banner


def _has_prohibited_domain(text: str) -> bool:
    for match in _HOST_TOKEN_RE.finditer(text):
        labels = match.group("host").lower().split(".")
        if (match.group("prefix") is not None or labels[-1] in _COMMON_TLDS) and any(
            "minecraft" in label for label in labels[:-1]
        ):
            return True
    return False


def _has_prohibited_handle(text: str) -> bool:
    return any("minecraft" in m.group("handle").lower() for m in _HANDLE_TOKEN_RE.finditer(text))


def validate_brand_copy(text: str, *, require_publisher_contact: bool = False) -> list[str]:
    """Validate user-facing copy against the Naming rule and Usage Guidelines."""
    violations: list[str] = []
    if OFFICIAL_DISCLAIMER not in text:
        violations.append("missing official non-affiliation disclaimer")
    if _PROHIBITED_BRAND_COMPOUND_RE.search(text):
        violations.append("prohibited 'Minecraft' prefix or compound with WorldChest brand name")
    if _has_prohibited_domain(text):
        violations.append("prohibited 'Minecraft' used inside a domain name or handle")
    if _has_prohibited_handle(text):
        violations.append("prohibited 'Minecraft' handle starting with @")
    if require_publisher_contact:
        if PUBLISHER_NAME not in text:
            violations.append(f"missing publisher name ({PUBLISHER_NAME})")
        if SUPPORT_EMAIL not in text:
            violations.append(f"missing direct contact email ({SUPPORT_EMAIL})")
    return violations
