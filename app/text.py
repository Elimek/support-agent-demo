"""Small text helpers shared by the classifier."""

from __future__ import annotations

import re

_NON_TOKEN = re.compile(r"[^a-z0-9\-]+")
_SPACES = re.compile(r"\s+")


def flatten(message: str) -> str:
    """Lowercase and collapse punctuation, keeping hyphens in ids and SKUs."""
    flat = _NON_TOKEN.sub(" ", message.lower())
    return _SPACES.sub(" ", flat).strip()
