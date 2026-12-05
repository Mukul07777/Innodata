"""Run Harbor 0.25.0 from the runner image (the Dockerfile at the top of the repository).

Harbor starts every task in its own container and mounts the trial's log folders into it. Harbor
itself runs in a container too, so the repository is mounted at the path Docker's daemon uses for
it. Then every folder Harbor asks Docker to mount points at the right place on this machine.

    python -m tugboat.harbor run -p tasks/click-cf19179/no-color-env -a oracle
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PASS_THROUGH = ("ANTHROPIC_API_KEY", "ANTHROPIC_BASE_URL", "GROQ_API_KEY")  # sent to Harbor only when set


def docker_path(p: Path) -> str:
    """The path Docker's daemon uses for a folder on this machine."""
    p = p.resolve()
    if os.name == "nt":  # Docker Desktop on Windows: C:\Users\x -> /run/desktop/mnt/host/c/Users/x
        return "/run/desktop/mnt/host/" + p.drive.rstrip(":").lower() + p.as_posix()[len(p.drive):]
    return p.as_posix()


def in_container(p: Path) -> str:
    """Where a file or folder inside the repository appears to Harbor."""
    p = p.resolve()
    if not p.is_relative_to(ROOT):
        raise ValueError(f"{p} is outside the repository, so Harbor cannot see it")
    return docker_path(p)


def image() -> str:
    """The runner image's name, tugboat.toml [harbor] runner_image."""
    from tugboat.config import settings

    return settings()["harbor"]["runner_image"]


def ensure_image() -> None:
    have = subprocess.run(["docker", "image", "inspect", image()], capture_output=True)
    if have.returncode:
        subprocess.run(["docker", "build", "--target", "runner", "-t", image(), str(ROOT)], check=True)


def command(args: list[str], interactive: bool | None = None) -> list[str]:
    root = docker_path(ROOT)
    cwd = Path.cwd().resolve()
    work = docker_path(cwd) if cwd.is_relative_to(ROOT) else root
    cmd = ["docker", "run", "--rm", "-v", "/var/run/docker.sock:/var/run/docker.sock"]
    cmd += ["-v", f"{root}:{root}", "-w", work]
    if interactive if interactive is not None else sys.stdin.isatty() and sys.stdout.isatty():
        cmd.append("-it")
    for key in PASS_THROUGH:
        if os.environ.get(key):
            cmd += ["-e", key]
    return cmd + [image(), *args]


def run(args: list[str], **kw) -> subprocess.CompletedProcess:
    ensure_image()
    return subprocess.run(command(args, interactive=False), **kw)


def main() -> int:
    from tugboat.config import load_env

    load_env()  # so ANTHROPIC_API_KEY from .env reaches Harbor's agents
    ensure_image()
    return subprocess.run(command(sys.argv[1:])).returncode


if __name__ == "__main__":
    sys.exit(main())
