"""The Dock: templates for the five parts of a task package, filled from tugboat.toml."""

from __future__ import annotations

from pathlib import Path

from tugboat.config import settings

TEMPLATES = Path(__file__).with_name("templates")


def dockerfile() -> str:
    """The task image's Dockerfile: the repository at the base commit, with pinned tools."""
    s = settings()
    repo, image = s["repo"], s["image"]
    return (TEMPLATES / "Dockerfile").read_text(encoding="utf-8").format(
        base_image=image["base"], url=repo["url"], base_commit=repo["base_commit"], pytest=image["pytest"])
