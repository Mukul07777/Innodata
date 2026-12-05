"""G3 test sorting: compare every test's outcome at the base commit and after the reference patch.

    fail at base, pass after   -> fail_to_pass (the feature tests)
    pass at base, pass after   -> pass_to_pass (the repository's own tests and the guard tests)
    anything else              -> a problem to repair: a test that fails after the patch, or a
                                  feature test that already passes at base

Skipped and expected-failure tests are left out of both lists.

    python -m tugboat.gates.g3_matrix <base results.json> <patched results.json> <task folder>
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

FEATURE_PREFIX = "tests/test_tugboat_"  # hidden tests are copied in under this name


def sort_tests(base: dict[str, str], after: dict[str, str]) -> dict:
    f2p, p2p, problems = [], [], []
    for node in sorted(set(base) | set(after)):
        b, a = base.get(node, "missing"), after.get(node, "missing")
        if b == "failed" and a == "passed":
            f2p.append(node)
        elif b == "passed" and a == "passed":
            p2p.append(node)
        elif b == "skipped" and a == "skipped":
            continue
        else:
            problems.append({"test": node, "base": b, "after": a})
    return {"fail_to_pass": f2p, "pass_to_pass": p2p, "problems": problems}


def main(base_path: str, after_path: str, task: str) -> int:
    base = json.loads(Path(base_path).read_text(encoding="utf-8"))
    after = json.loads(Path(after_path).read_text(encoding="utf-8"))
    m = sort_tests(base, after)
    tests = Path(task) / "tests"
    for name in ("fail_to_pass", "pass_to_pass"):
        (tests / f"{name}.json").write_text(json.dumps(m[name], indent=1) + "\n", encoding="utf-8", newline="\n")
    feature_in_p2p = [t for t in m["pass_to_pass"] if t.startswith(FEATURE_PREFIX + "no_color_env")]
    summary = {
        "fail_to_pass": len(m["fail_to_pass"]),
        "pass_to_pass": len(m["pass_to_pass"]),
        "problems": m["problems"],
        "feature_tests_passing_at_base": feature_in_p2p,
    }
    print(json.dumps(summary, indent=1))
    return 1 if m["problems"] or not m["fail_to_pass"] else 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:4]))
