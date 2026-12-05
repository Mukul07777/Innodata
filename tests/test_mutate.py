"""Tugboat's own tests for the G4 and G5 mutation engine (no Docker needed)."""

from tugboat.gates import mutate

PATCH = """diff --git a/src/pkg/x.py b/src/pkg/x.py
index 1111111..2222222 100644
--- a/src/pkg/x.py
+++ b/src/pkg/x.py
@@ -1,3 +1,6 @@
 def f(color=None):
     if color is None:
+        if os.environ.get("NO_COLOR"):
+            return True
+        return False
     return not color
diff --git a/CHANGES.md b/CHANGES.md
--- a/CHANGES.md
+++ b/CHANGES.md
@@ -1,1 +1,2 @@
+- new
 old
"""

PATCHED = """import os


def f(color=None):
    if color is None:
        if os.environ.get("NO_COLOR"):
            return True
        return False
    return not color
"""


def test_added_lines_only_counts_python_files():
    assert mutate.added_lines(PATCH) == {"src/pkg/x.py": {3, 4, 5}}


def test_env_lines_get_the_env_rule_mutants():
    ops = {op for op, _ in mutate.line_mutants('        if os.environ.get("NO_COLOR"):')}
    assert {"negate-condition", "drop-block", "empty-counts-as-set", "unset-counts-as-set", "change-string"} <= ops


def test_comments_and_blank_lines_are_left_alone():
    assert mutate.line_mutants("    # if x == 1: return True") == []
    assert mutate.line_mutants("   ") == []


def test_mutants_are_valid_and_never_equivalent():
    found = mutate.mutants_for("x.py", PATCHED, {6, 7, 8}, "G4", limit=None)
    assert found, "expected mutants"
    for m in found:
        assert m["text"] != PATCHED
        compile(m["text"], "x.py", "exec")  # every mutant still parses


def test_dropped_block_affects_its_body():
    lines = PATCHED.splitlines()
    m = {"operator": "drop-block", "line": 6}
    assert mutate.affected(lines, m) == {7}
    assert mutate.affected(lines, {"operator": "flip-boolean", "line": 7}) == {7}


def test_old_lines_near_are_the_changed_function_minus_added_lines():
    near = mutate.old_lines_near(PATCHED, {6, 7, 8})
    assert near == {5, 9}


def test_pick_tries_every_operator_first():
    found = [{"operator": op, "file": "x.py", "line": i} for i, op in enumerate("aaab")]
    picked = mutate.pick(found, 2)
    assert {m["operator"] for m in picked} == {"a", "b"}


def test_docstring_changes_are_equivalent_mutants():
    source = 'def f(x):\n    """Return x when it is set."""\n    return x\n'
    mutants = mutate.mutants_for("a.py", source, {2, 3}, "G4", limit=None)
    assert [m["line"] for m in mutants] == [3]


def test_operators_inside_strings_are_left_alone():
    line = '    raise TypeError("separator is not valid for flags and counts")'
    ops = {op for op, _ in mutate.line_mutants(line)}
    assert "swap-comparison" not in ops and "swap-boolean-operator" not in ops
    assert "swap-comparison" in {op for op, _ in mutate.line_mutants("    if a is not b and c:")}
