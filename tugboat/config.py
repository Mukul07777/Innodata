"""Settings from tugboat.toml at the top of the repository."""

from __future__ import annotations

import tomllib
from functools import cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


@cache
def settings() -> dict:
    with open(ROOT / "tugboat.toml", "rb") as f:
        return tomllib.load(f)


def path(key: str) -> Path:
    """A folder from the [paths] table, as an absolute path."""
    return ROOT / settings()["paths"][key]
