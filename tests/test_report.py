"""The validation report is made from the evidence files alone."""

import json

from tugboat import report
from tugboat.agents.builder import task_digest

REPO = {"name": "click", "url": "https://github.com/pallets/click", "tag": "8.5.1", "base_commit": "c" * 40}


def gate(name, passed=True, pending=False, **detail):
    return {"gate": name, "passed": passed, "pending": pending, "detail": detail}


def make_task(tasks, evidence, name, generator="tugboat 0.1.0", gates=None):
    folder = tasks / name
    (folder / "tests").mkdir(parents=True)
    (folder / "task.toml").write_text(
        f'[task]\nname = "tugboat/click-{name}"\ndescription = "Do {name}."\n\n[metadata]\n'
        f'surface = "errors"\nchange_kind = "new-interaction"\ngenerator = "{generator}"\n'
        f'upstream_request = "https://github.com/pallets/click/issues/2740"\n', encoding="utf-8")
    (folder / "instruction.md").write_text("R1. Do it.\n", encoding="utf-8")
    if gates is not None:
        (evidence / name).mkdir(parents=True)
        (evidence / name / "gates.json").write_text(json.dumps({"checked_at": "2026-12-05 12:00:00",
                                                                "gates": gates}), encoding="utf-8")
    return folder


def all_gates(g5_survivor=False):
    survivors = [{"id": "s01", "operator": "drop-block", "line": 58, "reward": 0.77}] if g5_survivor else []
    return [
        gate("G0 lint", findings=[]),
        gate("G1 empty agent", reward=0.0, fail_to_pass_not_failing=[], pass_to_pass_not_passing=[]),
        gate("G2 reference", rewards=[1.0, 1.0, 1.0], identical_per_test_results=True),
        gate("G3 sorting", fail_to_pass=13, pass_to_pass=2441, problems=[]),
        gate("G4 mutation", caught="5 of 5", survivors=[], plausible_wrong="2 of 2"),
        gate("G5 sabotage", passed=not g5_survivor, caught="13 of 15" if g5_survivor else "15 of 15",
             survivors=survivors),
        gate("G6 fairness", passed=False, pending=True, requirements=6, untested=[], untraced_tests=[],
             leaked_lines=0, solve="waiting"),
        gate("G7 newness", new_names=["_show_notes"], found_upstream={}, upstream_main="08b803cf32ce"),
    ]


def test_matrix_and_sections(tmp_path):
    tasks, evidence, runs = tmp_path / "tasks" / "c", tmp_path / "evidence" / "c", tmp_path / "runs"
    runs.mkdir()
    make_task(tasks, evidence, "alpha", generator="tugboat 0.1.0 (hand-built hero task)", gates=all_gates())
    make_task(tasks, evidence, "beta", gates=all_gates(g5_survivor=True))
    make_task(tasks, evidence, "gamma")
    text, fixes = report.build(tasks, evidence, runs, REPO)
    assert "| [alpha](#alpha) | errors | new-interaction | ok · clean | ok · 0.0 | ok · 1.0 x3 | ok · 13 / 2441 |" in text
    assert "wait · 6 of 6 rules" in text
    assert "FAIL · 13 of 15" in text
    assert "3 tasks: 0 pass every check, 1 pass every check that can run without an API key" in text
    assert "Survivors: G5 s01: drop-block at line 58." in text
    assert "model-written wrong versions caught: 2 of 2" in text
    assert "asked for in [click#2740](https://github.com/pallets/click/issues/2740)" in text
    assert "Not checked yet" in text
    assert "None yet: no `tugboat run` has finished." in text
    assert "**0 manual fixes** across 0 pipeline-made tasks." in fixes
    assert "- alpha: tugboat 0.1.0 (hand-built hero task)" in fixes


def test_edit_after_docking_is_a_manual_fix(tmp_path):
    tasks, evidence, runs = tmp_path / "tasks" / "c", tmp_path / "evidence" / "c", tmp_path / "runs"
    folder = make_task(tasks, evidence, "beta", gates=all_gates())
    (runs / "r1").mkdir(parents=True)
    results = [{"seed": "seed-1", "task": "beta", "status": "docked", "reason": "", "digest": task_digest(folder)},
               {"seed": "seed-2", "task": "", "status": "rejected", "reason": "G3: tests fail with the patch"}]
    (runs / "r1" / "pipeline.json").write_text(json.dumps({"run": "r1", "results": results}), encoding="utf-8")
    text, fixes = report.build(tasks, evidence, runs, REPO)
    assert "**0 manual fixes** across 1 pipeline-made task." in fixes
    assert "| r1 | seed-2 | - | G3: tests fail with the patch |" in text

    (folder / "instruction.md").write_text("R1. Do it differently.\n", encoding="utf-8")
    _, fixes = report.build(tasks, evidence, runs, REPO)
    assert "**1 manual fix**" in fixes
    assert "| beta | r1 |" in fixes
