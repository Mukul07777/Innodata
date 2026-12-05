"""Finished tasks as a SWE-bench-style dataset (JSON Lines), so tools built for SWE-bench can use them.

One row per task, with SWE-bench's fields:
  instance_id, repo, base_commit, environment_setup_commit, version, created_at,
  problem_statement   the task's instruction.md, exactly what the agent reads;
  patch               the reference solution (solution/solution.patch);
  test_patch          the hidden tests (tests/feature and tests/guard) as new files under tests/;
  FAIL_TO_PASS        tests that fail before the change and pass after (tests/fail_to_pass.json);
  PASS_TO_PASS        click's old tests and the guard tests, which must keep passing;
  hints_text          empty: the statement is the only text the agent gets.
plus Tugboat's own: the request it came from, the kind of change, the canary string and the Harbor
task's folder. The test ids are relative to the repository, as pytest prints them there.

Given the source cache, every row's patch and test_patch are applied together to a worktree of the
base commit (git apply --check), so a row that would not apply is never written.
"""

from __future__ import annotations

import json
import subprocess
import tempfile
import tomllib
from pathlib import Path


def test_patch(task: Path) -> str:
    """The hidden tests as one diff that adds them under tests/ (where the test ids say they run)."""
    from tugboat.agents.agentless import to_patch

    files = {}
    for part in ("feature", "guard"):
        for f in sorted((task / "tests" / part).glob("test_*.py")):
            files[f"tests/{f.name}"] = (None, f.read_text(encoding="utf-8"))
    return to_patch(files)


def row(task: Path) -> dict:
    meta = tomllib.loads((task / "task.toml").read_text(encoding="utf-8"))
    m, t = meta.get("metadata", {}), meta.get("task", {})
    owner_repo = "/".join(m["repo"].rstrip("/").split("/")[-2:])
    read = lambda rel: json.loads((task / rel).read_text(encoding="utf-8"))  # noqa: E731
    stamp = subprocess.run(["git", "log", "-1", "--format=%cI", "--", str(task)], capture_output=True, text=True,
                           cwd=task).stdout.strip()
    return {
        "instance_id": f"{owner_repo.replace('/', '__')}-{task.name}",
        "repo": owner_repo,
        "base_commit": m["base_commit"],
        "environment_setup_commit": m["base_commit"],
        "version": ".".join(str(m.get("repo_tag", "")).split(".")[:2]),
        "created_at": stamp,
        "problem_statement": (task / "instruction.md").read_text(encoding="utf-8"),
        "hints_text": "",
        "patch": (task / "solution" / "solution.patch").read_text(encoding="utf-8"),
        "test_patch": test_patch(task),
        "FAIL_TO_PASS": json.dumps(read("tests/fail_to_pass.json")),
        "PASS_TO_PASS": json.dumps(read("tests/pass_to_pass.json")),
        "tugboat": {"upstream_request": m.get("upstream_request", ""), "change_kind": m.get("change_kind", ""),
                    "surface": m.get("surface", ""), "difficulty": m.get("difficulty", ""),
                    "canary": m.get("canary", ""), "harbor_task": task.as_posix(), "description": t.get("description", "")},
    }


def applies(source: Path, r: dict) -> str:
    """'' when the row's patch and test_patch apply together to the source at its base commit, else why not."""
    with tempfile.TemporaryDirectory() as tmp:
        for key in ("patch", "test_patch"):
            f = Path(tmp) / f"{key}.diff"
            f.write_bytes(r[key].encode("utf-8"))
        got = subprocess.run(["git", "-C", str(source), "apply", "--check", str(Path(tmp) / "patch.diff"),
                              str(Path(tmp) / "test_patch.diff")], capture_output=True, text=True)
    return "" if got.returncode == 0 else (got.stderr.strip() or "git apply failed")


def build(tasks_dir: Path, cache: Path | None = None, base: str = "") -> tuple[list[dict], list[str]]:
    """Rows for every task under tasks_dir, and the reasons any task was left out. With a source cache
    and its base commit, each row is checked in a temporary worktree of that commit first."""
    rows, skipped = [], []
    with tempfile.TemporaryDirectory() as tmp:
        tree = Path(tmp) / "src"
        if cache:
            subprocess.run(["git", "-C", str(cache), "worktree", "add", "-q", "--detach", str(tree), base],
                           check=True, capture_output=True)
        try:
            for task in sorted(p for p in tasks_dir.iterdir() if (p / "task.toml").exists()):
                try:
                    r = row(task)
                except (OSError, KeyError, ValueError) as e:
                    skipped.append(f"{task.name}: {e}")
                    continue
                why = applies(tree, r) if cache else ""
                if why:
                    skipped.append(f"{task.name}: does not apply at the base commit: {why}")
                    continue
                rows.append(r)
        finally:
            if cache:
                subprocess.run(["git", "-C", str(cache), "worktree", "remove", "--force", str(tree)], capture_output=True)
                subprocess.run(["git", "-C", str(cache), "worktree", "prune"], capture_output=True)
    return rows, skipped


def write(rows: list[dict], out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8", newline="\n")
