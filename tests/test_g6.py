"""Tugboat's own tests for G6: requirement trace and leak check (no model, no Docker)."""

from tugboat.gates import g6_fairness as g6

INSTRUCTION = """# Do a thing

## Required behaviour

R1. The first rule,
    which goes on.
R2. The second rule.

## Out of scope
Nothing.
"""

FEATURE = '''
def test_one():
    """R1: the first rule holds."""

def test_both():
    """R1 and R2: both hold together."""
'''

GUARD = '''
def test_untagged():
    """Checks something nobody asked for."""

def test_wrong_tag():
    """R9: a rule that is not in the instruction."""
'''

PATCH = """diff --git a/src/pkg/_impl.py b/src/pkg/_impl.py
--- a/src/pkg/_impl.py
+++ b/src/pkg/_impl.py
@@ -1,2 +1,3 @@ def _helper(x):
+    return x.strip().lower() if x else None
"""


def make_task(tmp_path, instruction=INSTRUCTION, guard=GUARD):
    (tmp_path / "tests" / "feature").mkdir(parents=True)
    (tmp_path / "tests" / "guard").mkdir()
    (tmp_path / "solution").mkdir()
    (tmp_path / "instruction.md").write_text(instruction)
    (tmp_path / "tests" / "feature" / "test_f.py").write_text(FEATURE)
    (tmp_path / "tests" / "guard" / "test_g.py").write_text(guard)
    (tmp_path / "solution" / "solution.patch").write_text(PATCH)
    return tmp_path


def test_requirements_join_continuation_lines():
    assert g6.requirements(INSTRUCTION) == {"R1": "The first rule, which goes on.", "R2": "The second rule."}


def test_trace_finds_untagged_and_unknown_tests(tmp_path):
    t = g6.trace(make_task(tmp_path))
    assert t["tests_per_requirement"] == {"R1": ["test_both", "test_one"], "R2": ["test_both"]}
    assert t["tests_without_requirement"] == ["test_untagged"]
    assert t["unknown_requirements"] == ["R9"]
    assert not t["passed"]


def test_trace_passes_when_every_rule_and_test_line_up(tmp_path):
    assert g6.trace(make_task(tmp_path, guard='def test_g():\n    """R2: still fine."""\n'))["passed"]


def test_leak_catches_patch_code_and_hints_at_private_names(tmp_path):
    leaky = INSTRUCTION + "\nUse `return x.strip().lower() if x else None` inside _helper.\n"
    lk = g6.leak(make_task(tmp_path, instruction=leaky))
    assert lk["patch_lines_in_instruction"] == ["return x.strip().lower() if x else None"]
    assert lk["private_names_in_instruction"] == ["_helper"]
    assert not lk["passed"]


def test_solve_waits_without_a_key(tmp_path, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert g6.solve(tmp_path, tmp_path, None, "claude-sonnet-5-5")["status"] == "waiting"


def test_solve_waits_when_the_rate_limit_stops_the_agent(tmp_path, monkeypatch):
    from tugboat.model import RateLimited

    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")

    def run_agent(*args, **kwargs):
        raise RateLimited("G6 solve: m reached its rate limit (tokens per day). Rerun the same run to resume.")

    sv = g6.solve(tmp_path, tmp_path, run_agent, "m")
    assert sv["status"] == "waiting" and sv["limit"] and "tokens per day" in sv["reason"]
