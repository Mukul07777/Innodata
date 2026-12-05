"""Tugboat's own tests for G7: new names, fingerprints, distance and rewording (no network)."""

from tugboat.gates import g7_novelty as g7

PATCH = '''diff --git a/src/click/_compat.py b/src/click/_compat.py
--- a/src/click/_compat.py
+++ b/src/click/_compat.py
@@ -503,6 +503,11 @@ def should_strip_ansi(
     if color is None:
+        # https://no-color.org: a non-empty value counts
+        if os.environ.get("NO_COLOR"):
+            return True
diff --git a/tests/test_x.py b/tests/test_x.py
--- a/tests/test_x.py
+++ b/tests/test_x.py
@@ -1,1 +1,2 @@
+TEST_ONLY_NAME = "IGNORED_NAME"
'''


def test_added_names_skip_comments_tests_and_short_words():
    assert g7.added_names(PATCH) == ["NO_COLOR", "environ"]


DOC_PATCH = '''diff --git a/src/click/core.py b/src/click/core.py
--- a/src/click/core.py
+++ b/src/click/core.py
@@ -1,2 +1,8 @@
 class Option:
+    """Options with a help_section
+    are listed under a heading.
+    """
+
     def __init__(self, help_section=None):
+        grouped = help_section
+        self.help_section = grouped
'''

DOC_SOURCE = '''class Option:
    """Options with a help_section
    are listed under a heading.
    """

    def __init__(self, help_section=None):
        grouped = help_section
        self.help_section = grouped
'''


def test_docstring_prose_is_not_read_for_names():
    skip = {"src/click/core.py": g7.docstring_lines(DOC_SOURCE)}
    assert skip["src/click/core.py"] == {2, 3, 4}
    assert "listed" in g7.added_names(DOC_PATCH)
    assert g7.added_names(DOC_PATCH, skip) == ["grouped", "help_section", "self"]


def test_plain_words_count_only_in_upstream_code():
    assert g7.where("listed") == ["src"]
    assert g7.where("help_section") == ["src", "docs", "CHANGES.md"]
    assert g7.where("NO_COLOR") == ["src", "docs", "CHANGES.md"]


def test_api_reads_classes_methods_parameters_and_attributes():
    assert g7.api(DOC_SOURCE) == {"Option", "Option.__init__", "Option.__init__(help_section)", "Option.help_section"}
    before = g7.api("class Option:\n    def __init__(self):\n        self.name = 1\n")
    assert g7.api(DOC_SOURCE) - before == {"Option.__init__(help_section)", "Option.help_section"}
    assert g7.api("def f(:\n") == set()


def test_touched_functions_come_from_hunk_headers():
    assert g7.touched_functions(PATCH) == ["src/click/_compat.py::should_strip_ansi", "tests/test_x.py::<module>"]


def test_code_part_keeps_hashes_inside_strings():
    assert g7._code_part('x = "#not a comment"  # comment') == 'x = "#not a comment"  '


def fp(part, kind, functions, outputs):
    return {"part": part, "kind": kind, "functions": functions, "outputs": outputs}


def test_distance_is_zero_for_the_same_task_and_one_for_nothing_shared():
    a = fp("help", "new capability", ["core.py::f"], ["stdout"])
    assert g7.distance(a, a) == 0.0
    assert g7.distance(a, fp("parser", "opt-in", ["parser.py::g"], ["exit code"])) == 1.0
    half = g7.distance(a, fp("help", "opt-in", ["parser.py::g"], ["stdout"]))
    assert 0.5 <= half <= 0.6


def test_tfidf_finds_the_reworded_twin():
    sims = g7.tfidf_similarity({
        "a": "Honour NO_COLOR and FORCE_COLOR in echo and secho output",
        "b": "Make echo and secho honour the NO_COLOR and FORCE_COLOR variables",
        "c": "Group options into named sections in the help page",
    })
    assert sims[("a", "b")] > sims[("a", "c")]
