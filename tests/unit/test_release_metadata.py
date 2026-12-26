"""Unit tests verifying v0.2.0 release metadata and mandatory brand disclosures."""

from __future__ import annotations

import tomllib
from pathlib import Path

import worldchest
from worldchest.brand import CANONICAL_SITE_URL, OFFICIAL_DISCLAIMER, PUBLISHER_NAME, SUPPORT_EMAIL

_REPO_ROOT = Path(__file__).resolve().parents[2]


def test_package_version_matches_pyproject_toml() -> None:
    pyproject = tomllib.loads((_REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    project_section = pyproject["project"]
    assert worldchest.__version__ == "0.2.0"
    assert project_section["version"] == worldchest.__version__
    assert project_section["dependencies"] == []


def test_changelog_and_readme_carry_disclaimer_and_release_headings() -> None:
    changelog = (_REPO_ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    readme = (_REPO_ROOT / "README.md").read_text(encoding="utf-8")

    assert OFFICIAL_DISCLAIMER in changelog
    assert PUBLISHER_NAME in changelog
    assert SUPPORT_EMAIL in changelog
    assert CANONICAL_SITE_URL in changelog
    assert "## [0.2.0]" in changelog
    assert "## [0.1.0]" in changelog

    assert "v0.2.0" in readme
    assert "worldchest audit" in readme
    assert "worldchest diff" in readme
    assert "worldchest verify --all" in readme
    assert PUBLISHER_NAME in readme
    assert SUPPORT_EMAIL in readme
    assert CANONICAL_SITE_URL in readme
    assert "NOT AN OFFICIAL MINECRAFT PRODUCT" in readme
