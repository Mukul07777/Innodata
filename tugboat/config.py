"""Settings from tugboat.toml, and secrets from .env, both at the top of the repository."""

from __future__ import annotations

import os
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


def prompt_limit(key: str) -> int:
    """A size limit for what a prompt carries (tugboat.toml [prompts])."""
    return int(settings()["prompts"][key])


def workdir() -> str:
    """Where the repository sits in the task image ([repo] workdir)."""
    return settings()["repo"]["workdir"]


def source_dirs() -> list[str]:
    """The repository's code folders ([repo] source_dirs): a reference patch keeps changes there."""
    return list(settings()["repo"]["source_dirs"])


def load_env(file: Path = ROOT / ".env") -> list[str]:
    """Put KEY=value lines from .env into the environment, without overriding what is already set.

    Empty values are skipped, so a blank ANTHROPIC_API_KEY= line means "not set yet".
    Returns the names it set (never the values).
    """
    if not file.exists():
        return []
    loaded = []
    for raw in file.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip().removeprefix("export ").strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if key and value and key not in os.environ:
            os.environ[key] = value
            loaded.append(key)
    return loaded
