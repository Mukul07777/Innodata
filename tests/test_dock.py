"""Tugboat's own tests for the Dock: the templates rebuild the hand-built task exactly (no network)."""

import pytest

from tugboat.config import ROOT
from tugboat.dock import TaskSpec, files_for, render, toml_value

TASK = ROOT / "tasks/click-cf19179/no-color-env"


def test_templates_rebuild_every_file_of_the_hand_built_task():
    files = files_for(TaskSpec.from_task(TASK))
    for rel, text in files.items():
        assert (TASK / rel).read_text(encoding="utf-8") == text, rel
    on_disk = {p.relative_to(TASK).as_posix() for p in TASK.rglob("*") if p.is_file()
               and "regression" not in p.parts and p.name not in ("fail_to_pass.json", "pass_to_pass.json")}
    assert on_disk == set(files)


def test_toml_values_are_quoted_and_lists_inline():
    assert toml_value('say "hi"') == '"say \\"hi\\""'
    assert toml_value(["a", "b"]) == '["a", "b"]'
    assert toml_value([]) == "[]"


def test_an_unfilled_placeholder_is_an_error():
    with pytest.raises(ValueError):
        render("tests/test.sh", {})
