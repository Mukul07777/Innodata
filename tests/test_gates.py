"""Tugboat's own tests: the parts of the checks that need no Docker."""

from pathlib import Path

from tugboat import harbor
from tugboat.gates.checks import Trial, g1_empty_agent, g2_reference, g3_sorting, json_array
from tugboat.gates.g3_matrix import sort_tests

F2P = ["tests/test_new.py::test_feature"]
P2P = ["tests/test_old.py::test_kept", "tests/test_tugboat_guard.py::test_guard"]
BASE = {F2P[0]: "failed", P2P[0]: "passed", P2P[1]: "passed", "tests/test_old.py::test_skip": "skipped"}
AFTER = {F2P[0]: "passed", P2P[0]: "passed", P2P[1]: "passed", "tests/test_old.py::test_skip": "skipped"}


def test_sort_tests_splits_by_outcome():
    m = sort_tests(BASE, AFTER)
    assert m["fail_to_pass"] == F2P
    assert m["pass_to_pass"] == sorted(P2P)
    assert m["problems"] == []


def test_sort_tests_reports_a_test_the_patch_breaks():
    after = dict(AFTER, **{P2P[0]: "failed"})
    m = sort_tests(BASE, after)
    assert m["problems"] == [{"test": P2P[0], "base": "passed", "after": "failed"}]


def test_g1_needs_zero_reward_and_exact_outcomes():
    assert g1_empty_agent(Trial("t", 0.0, BASE), F2P, P2P).passed
    assert not g1_empty_agent(Trial("t", 0.0, AFTER), F2P, P2P).passed  # feature test passes at base
    assert not g1_empty_agent(Trial("t", 0.5, BASE), F2P, P2P).passed


def test_g2_needs_full_reward_on_every_run_with_identical_results():
    good = [Trial(str(i), 1.0, AFTER) for i in range(3)]
    assert g2_reference(good, 3).passed
    flaky = good[:2] + [Trial("2", 1.0, dict(AFTER, extra="passed"))]
    assert not g2_reference(flaky, 3).passed
    assert not g2_reference(good[:2], 3).passed  # a run is missing


def test_g3_needs_the_task_lists_to_match_exactly():
    assert g3_sorting(Trial("b", 0.0, BASE), Trial("a", 1.0, AFTER), F2P, P2P).passed
    assert not g3_sorting(Trial("b", 0.0, BASE), Trial("a", 1.0, AFTER), F2P, P2P[:1]).passed


def test_json_array_skips_lines_before_the_array():
    assert json_array("Checking...\n[]\n") == []
    assert json_array('[\n {"rule": "x"}\n]') == [{"rule": "x"}]
    assert json_array("no json here") is None


def test_docker_path_maps_the_repository():
    p = harbor.in_container(harbor.ROOT / "tasks")
    assert p.endswith("/tasks")
    assert p.startswith("/")
    try:
        harbor.in_container(Path(harbor.ROOT.anchor))
    except ValueError:
        pass
    else:
        raise AssertionError("a folder outside the repository must be refused")
