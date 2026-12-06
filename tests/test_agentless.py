"""The agentless station's local half: edits to a patch, with no model and no Docker."""

import subprocess

import pytest

from tugboat.agents import agentless
from tugboat.agents.agentless import EditError, apply_edits, compile_errors, to_patch

BASE = {"src/click/utils.py": "def echo(x):\n    return x\n\n\ndef other():\n    return 1\n"}


def read(rel):
    if rel not in BASE:
        raise KeyError(rel)
    return BASE[rel]


def test_exact_search_replaced():
    files = apply_edits([{"file": "src/click/utils.py", "search": "    return x\n", "replace": "    return x * 2\n"}],
                        read)
    assert files["src/click/utils.py"][1].startswith("def echo(x):\n    return x * 2\n")


def test_search_with_wrong_blank_line_whitespace_still_found():
    e = {"file": "src/click/utils.py", "search": "    return x\n  \n\ndef other():", "replace": "    return -x\n\n\ndef other():"}
    files = apply_edits([e], read)
    assert "return -x" in files["src/click/utils.py"][1] and "def other()" in files["src/click/utils.py"][1]


def test_missing_and_ambiguous_search_named():
    with pytest.raises(EditError, match="not in"):
        apply_edits([{"file": "src/click/utils.py", "search": "nope", "replace": ""}], read)
    with pytest.raises(EditError, match="2 times"):
        apply_edits([{"file": "src/click/utils.py", "search": "    return", "replace": ""}], read)


def test_only_library_code_may_change():
    with pytest.raises(EditError, match="not in the library"):
        apply_edits([{"file": "tests/test_x.py", "search": "", "replace": "x = 1\n"}], read)


def test_edits_apply_in_order_and_new_files():
    files = apply_edits([
        {"file": "src/click/utils.py", "search": "return x\n", "replace": "return y\n"},
        {"file": "src/click/utils.py", "search": "return y\n", "replace": "return z\n"},
        {"file": "src/click/new.py", "search": "", "replace": "A = 1\n"},
    ], read)
    assert "return z" in files["src/click/utils.py"][1]
    assert files["src/click/new.py"] == (None, "A = 1\n")


def test_compile_errors_reported():
    assert compile_errors({"src/click/a.py": ("", "def f(:\n")}).startswith("src/click/a.py line 1")
    assert compile_errors({"src/click/a.py": ("", "x = 1\n")}) == ""


def test_patch_applies_with_git(tmp_path):
    repo = tmp_path / "r"
    (repo / "src" / "click").mkdir(parents=True)
    (repo / "src" / "click" / "utils.py").write_bytes(BASE["src/click/utils.py"].encode())
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    files = apply_edits([{"file": "src/click/utils.py", "search": "    return 1\n", "replace": "    return 2\n"},
                         {"file": "src/click/new.py", "search": "", "replace": "A = 1"}], read)
    (tmp_path / "p.diff").write_bytes(to_patch(files).encode())
    subprocess.run(["git", "-C", str(repo), "apply", str(tmp_path / "p.diff")], check=True)
    assert (repo / "src" / "click" / "utils.py").read_text().endswith("return 2\n")
    assert (repo / "src" / "click" / "new.py").read_text() == "A = 1\n"


def test_groq_uses_agentless_and_claude_agents(monkeypatch):
    monkeypatch.setenv("TUGBOAT_PROVIDER", "groq")
    assert agentless.mode("build") == agentless.mode("solve") == "agentless"
    monkeypatch.setenv("TUGBOAT_PROVIDER", "anthropic")
    assert agentless.mode("build") == agentless.mode("solve") == "agent"


def test_a_capped_model_hands_over_to_its_fallback(tmp_path, monkeypatch):
    from tugboat.ledger import Ledger, Usage
    from tugboat.model import Model, RateLimited

    monkeypatch.setenv("TUGBOAT_PROVIDER", "groq")
    monkeypatch.setenv("GROQ_API_KEY", "x")
    seen = []

    def send(req):
        seen.append(req["model"])
        if req["model"] == "openai/gpt-oss-120b":
            raise RateLimited("tokens per day")
        return {"text": '{"x": 1}', "stop_reason": "end_turn"}, Usage(10, 0, 0, 5)

    schema = {"type": "object", "properties": {"x": {"type": "integer"}}, "required": ["x"]}
    with Ledger(tmp_path / "run", "run", prices={}) as led:
        m = Model(led, send=send)
        assert m.json("t", "s", "openai/gpt-oss-120b", [], "hi", schema) == {"x": 1}
        assert m.json("t", "s", "openai/gpt-oss-120b", [], "again", schema) == {"x": 1}
    # the second call skips the capped model instead of asking it again
    assert seen == ["openai/gpt-oss-120b", "openai/gpt-oss-20b", "openai/gpt-oss-20b"]


def test_the_daily_budget_stops_short_of_the_cap_and_says_when_it_frees(tmp_path, monkeypatch):
    import time as clock

    from tugboat import groq
    from tugboat.ledger import Ledger, Usage
    from tugboat.model import RateLimited

    monkeypatch.setattr(groq, "config", lambda: {"daily_tokens": 100000, "daily_share": 0.5, "tokens_per_minute": 8000})
    big = Usage(30000, 0, 0, 0)
    with Ledger(tmp_path / "r1", "r1", prices={}) as led:
        for i in range(2):  # 60,000 tokens: past 50,000 minus one request's reserve
            led.call("t", "s", {"model": "m", "n": i}, lambda r: ({"text": "x", "stop_reason": "end_turn"}, big))
    assert sum(n for _, n in groq.spent_today("m", tmp_path)) == 60000
    groq.guard("other", tmp_path)  # another model has its own allowance
    with pytest.raises(RateLimited, match=r"frees up in about \d+ s"):
        groq.guard("m", tmp_path)
    groq.guard("m", tmp_path, now=clock.time() + 86400 + 60)  # a day later the calls have aged out


def test_search_copied_from_an_excerpt_is_anchored_to_its_class():
    text = ("class A:\n    def f(self):\n        return 1\n\n\n"
            "class B:\n    \"\"\"Doc.\"\"\"\n    code = 2\n\n    def f(self):\n        return 1\n")
    edit = {"file": "src/click/x.py",
            "search": "class B:\n    ...\n    def f(self):\n        return 1",
            "replace": "class B:\n    ...\n    def f(self):\n        return 3"}
    files = agentless.apply_edits([edit], read=lambda _r: text)
    now = files["src/click/x.py"][1]
    assert "class A:\n    def f(self):\n        return 1" in now  # the same lines in A are untouched
    assert "    code = 2\n\n    def f(self):\n        return 3" in now  # B keeps what "..." stood for


SHARED = ("class A:\n    def show(self):\n        return 1\n\n\n"
          "class B:\n    def show(self):\n        return 1\n")


def test_inside_names_which_of_several_equal_blocks_to_change():
    edit = {"file": "src/click/x.py", "inside": "B.show", "search": "        return 1", "replace": "        return 2"}
    now = agentless.apply_edits([edit], read=lambda _r: SHARED)["src/click/x.py"][1]
    assert now == SHARED.replace("class B:\n    def show(self):\n        return 1",
                                 "class B:\n    def show(self):\n        return 2")
    with pytest.raises(EditError, match="occurs 2 times in src/click/x.py; include more lines, or name"):
        agentless.apply_edits([{**edit, "inside": ""}], read=lambda _r: SHARED)


def test_a_search_copied_without_the_class_indentation_still_applies_at_the_right_depth():
    edit = {"file": "src/click/x.py", "inside": "B",
            "search": "def show(self):\n    return 1", "replace": "def show(self, x=0):\n    return 1 + x"}
    now = agentless.apply_edits([edit], read=lambda _r: SHARED)["src/click/x.py"][1]
    assert "class B:\n    def show(self, x=0):\n        return 1 + x\n" in now
    assert "class A:\n    def show(self):\n        return 1\n" in now
    with pytest.raises(EditError, match="is not inside B in src/click/x.py"):
        agentless.apply_edits([{**edit, "search": "def hide(self):"}], read=lambda _r: SHARED)


def test_inside_still_finds_its_class_while_an_earlier_edit_left_the_file_unparsed():
    edits = [{"file": "src/click/x.py", "inside": "A", "search": "    def show(self):", "replace": "    def show(self, ("},
             {"file": "src/click/x.py", "inside": "B.show", "search": "return 1", "replace": "return 2"}]
    with pytest.raises(SyntaxError):
        import ast
        ast.parse(SHARED.replace("    def show(self):", "    def show(self, (", 1))
    now = agentless.apply_edits(edits, read=lambda _r: SHARED)["src/click/x.py"][1]
    assert now.endswith("class B:\n    def show(self):\n        return 2\n")
