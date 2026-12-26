"""Unit tests for request path segment hardening in the web server."""

from __future__ import annotations

import pytest

from worldchest.domain.models import UnsafeArchiveError
from worldchest.web.server import _decode_path_segment


@pytest.mark.parametrize(
    "raw",
    [".", "..", "%2e%2e", "a%2Fb", "a%5Cb", "a%00b", "a%0ab", "a%1fb", "a%7fb", ""],
)
def test_decode_path_segment_rejects_unsafe(raw: str) -> None:
    with pytest.raises(UnsafeArchiveError):
        _decode_path_segment(raw, "snapshot id")


def test_decode_path_segment_accepts_plain() -> None:
    assert _decode_path_segment("snap%2D1", "snapshot id") == "snap-1"
