"""The Cartographer: builds the task image at the base commit, runs the package's full test suite to
prove every test passes (the census), and maps the code and which functions each test runs.

    evidence/<repo>/chart/census.json     every selected test passes or is skipped by the suite itself
    evidence/<repo>/chart/code_map.json   modules, classes, functions, the public API, extension points
    evidence/<repo>/chart/coverage.json   for each function, the tests that run it; lines run per file
"""

from __future__ import annotations

import json
import shutil
import subprocess
import time
from collections import Counter
from pathlib import Path

from tugboat.chart import code_map
from tugboat.config import ROOT, settings, workdir
from tugboat.dock import dockerfile
from tugboat.gates import g7_novelty

PLUGIN_DIR = Path(__file__).resolve().parent


def base_image(build_dir: Path) -> str:
    """Build the task image with no task in it: the repository at the base commit."""
    tag = f"tugboat-base-{settings()['repo']['name']}"
    shutil.rmtree(build_dir, ignore_errors=True)
    build_dir.mkdir(parents=True)
    (build_dir / "Dockerfile").write_text(dockerfile(), encoding="utf-8", newline="\n")
    subprocess.run(["docker", "build", "-q", "-t", tag, str(build_dir)], check=True, capture_output=True)
    return tag


def run_suite(tag: str, out: Path) -> dict:
    """The full suite in the image, networking off, with the chart plugin recording everything."""
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    wd = workdir()
    script = (f"cd {wd} && unset NO_COLOR FORCE_COLOR && "
              f"COLUMNS=80 TERM=dumb PYTHONPATH=/tugboat TUGBOAT_CHART_OUT=/out/raw.json "
              f"TUGBOAT_CHART_ROOT={wd}/ TUGBOAT_CHART_SRC={wd}/{settings()['repo']['package']}/ "
              "python -m pytest tests -p chart_plugin -p no:cacheprovider -q > /out/pytest.log 2>&1; true")
    subprocess.run(["docker", "run", "--rm", "--network", "none", "-v", f"{PLUGIN_DIR}:/tugboat:ro",
                    "-v", f"{out}:/out", tag, "sh", "-c", script], check=True, capture_output=True)
    return json.loads((out / "raw.json").read_text(encoding="utf-8"))


def census(raw: dict, tag: str) -> dict:
    counts = Counter(raw["outcomes"].values())
    failures = sorted(t for t, o in raw["outcomes"].items() if o in ("failed", "xpassed"))
    return {"repo": settings()["repo"]["url"], "tag": settings()["repo"]["tag"],
            "base_commit": settings()["repo"]["base_commit"], "image": settings()["image"]["base"],
            "python": raw["python"], "pytest": raw["pytest"], "seconds": raw["seconds"],
            "selected": raw["collected"], "deselected": raw["deselected"],
            "outcomes": dict(sorted(counts.items())), "failures": failures,
            "every_test_passes": not failures and raw["exit_status"] in (0,)}


def coverage(raw: dict, cmap: dict) -> dict:
    tests = sorted(t for t in raw["functions"] if not t.startswith("<"))
    index = {t: i for i, t in enumerate(tests)}
    by_function: dict[str, list[int]] = {}
    for t, fns in raw["functions"].items():
        if t in index:
            for f in fns:
                by_function.setdefault(f, []).append(index[t])
    files = {}
    for m in cmap["modules"]:
        stmts = set(m["statement_lines"])
        run = set(raw["lines"].get(m["path"], [])) & stmts
        files[m["path"]] = {"statements": len(stmts), "run": len(run),
                            "share": round(len(run) / len(stmts), 3) if stmts else 1.0}
    known = {f"{m['path']}::{i['name']}" for m in cmap["modules"] for i in m["items"] if i["kind"] != "class"}
    never = sorted(k for k in known if k not in by_function)
    total = sum(v["statements"] for v in files.values())
    ran = sum(v["run"] for v in files.values())
    return {"tests": tests, "functions": {k: sorted(v) for k, v in sorted(by_function.items())},
            "functions_never_run": never, "files": files,
            "statement_share": round(ran / total, 3) if total else 0.0}


def chart(evidence: Path, jobs: Path, say=print, ledger=None) -> dict:
    repo = settings()["repo"]
    cache = ROOT / ".cache" / "upstream" / repo["name"]

    def step(stage):
        return ledger.step("chart", stage) if ledger else _NullStep()

    say("Building the task image at the base commit ...")
    with step("image") as box:
        tag = base_image(jobs / "chart-build")
        box["result"] = {"image": tag}
    say("Running the full test suite with the chart plugin, networking off ...")
    with step("census") as box:
        raw = run_suite(tag, jobs / "chart-out")
        cen = census(raw, tag)
        box["result"] = {k: cen[k] for k in ("selected", "outcomes", "every_test_passes")}
    say("Mapping the code at the base commit ...")
    with step("code map") as box:
        g7_novelty.upstream(cache, repo["url"], repo["base_commit"])
        cmap = code_map.build(cache, repo["base_commit"], repo["package"])
        box["result"] = {"modules": len(cmap["modules"]), "extension_points": len(cmap["extension_points"])}
    with step("coverage map") as box:
        cov = coverage(raw, cmap)
        box["result"] = {"statement_share": cov["statement_share"], "functions_run": len(cov["functions"])}
    evidence.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    for name, body in (("census", cen), ("code_map", cmap), ("coverage", cov)):
        (evidence / f"{name}.json").write_text(json.dumps({"made_at": stamp, **body}, indent=None if name != "census" else 1)
                                               + "\n", encoding="utf-8", newline="\n")
    items = [i for m in cmap["modules"] for i in m["items"]]
    return {"census": cen, "modules": len(cmap["modules"]), "functions": sum(i["kind"] != "class" for i in items),
            "classes": sum(i["kind"] == "class" for i in items), "exported": len(cmap["exported"]),
            "extension_points": len(cmap["extension_points"]), "statement_share": cov["statement_share"],
            "functions_never_run": len(cov["functions_never_run"])}


class _NullStep:
    def __enter__(self):
        return {}

    def __exit__(self, *exc):
        return False
