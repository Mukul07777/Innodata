"""Tugboat's own tests for the Cartographer and the Dock template (no Docker)."""

from tugboat.chart import code_map, coverage
from tugboat.config import ROOT
from tugboat.dock import dockerfile

SOURCE = '''"""Module doc."""
import os

__all__ = ["echo"]


def echo(message=None, *, color=None, **extra):
    """Print a message."""
    if os.environ.get("NO_COLOR") or os.getenv("CLICOLOR") == "0":
        color = False
    return message


class Option:
    """An option."""

    def get_help(self, ctx):
        def inner():
            return os.environ["PAGER"]
        return inner()

    def _private(self):
        pass
'''


def test_dockerfile_template_renders_the_hand_built_task_image():
    task = ROOT / "tasks/click-cf19179/no-color-env/environment/Dockerfile"
    assert dockerfile() == task.read_text(encoding="utf-8")


def test_exported_names_read_imports_and_all():
    assert code_map.exported_names("from .core import Option as Opt, echo\n__all__ = ['x']\n") == {"Opt", "echo", "x"}


def test_module_map_has_qualnames_params_env_and_privacy():
    m = code_map.map_module("src/pkg/core.py", SOURCE, {"echo", "Option"})
    items = {i["name"]: i for i in m["items"]}
    assert set(items) == {"echo", "Option", "Option.get_help", "Option.get_help.<locals>.inner", "Option._private"}
    assert items["echo"]["params"] == ["message", "color", "**extra"]
    assert items["echo"]["env"] == ["CLICOLOR", "NO_COLOR"]
    assert items["Option.get_help.<locals>.inner"]["env"] == ["PAGER"]
    assert items["Option.get_help"]["exported"] and not items["Option._private"]["public"]
    assert 1 not in m["statement_lines"]  # the module docstring never runs


def test_coverage_inverts_tests_per_function_and_counts_lines():
    cmap = {"modules": [code_map.map_module("src/pkg/core.py", SOURCE, set())]}
    raw = {"functions": {"t1": ["src/pkg/core.py::echo"], "t2": ["src/pkg/core.py::echo", "src/pkg/core.py::Option.get_help"],
                         "<collection>": ["src/pkg/core.py::Option._private"]},
           "lines": {"src/pkg/core.py": [2, 4, 7, 9]}}
    cov = coverage(raw, cmap)
    assert cov["tests"] == ["t1", "t2"]
    assert cov["functions"]["src/pkg/core.py::echo"] == [0, 1]
    assert "src/pkg/core.py::Option._private" in cov["functions_never_run"]
    assert cov["files"]["src/pkg/core.py"]["run"] == 4
