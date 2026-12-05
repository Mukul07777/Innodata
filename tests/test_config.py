"""Settings come from tugboat.toml: the code reads them instead of fixing them."""

import json

from tugboat import trials
from tugboat.agents import context, triage
from tugboat.config import settings, source_dirs, workdir
from tugboat.gates import checks
from tugboat.gates.checks import Gate


def test_the_repository_layout_comes_from_the_settings():
    repo = settings()["repo"]
    assert workdir() == repo["workdir"]
    assert source_dirs() == repo["source_dirs"]
    assert context.PARTS == list(settings()["parts"])
    for part, p in settings()["parts"].items():
        assert context.modules_for(part) == [f"{repo['package']}/{m}" for m in p["modules"]]
    assert context.modules_for("no-such-part") == [f"{repo['package']}/{m}" for m in repo["default_modules"]]


def test_prompts_get_the_repository_names_from_the_settings():
    repo = settings()["repo"]
    text = context.fill("{repo} via {test_runner}; import {import_name}")
    assert text == f"{repo['name']} via {repo['test_runner']}; import {repo['import_name']}"


def test_mutate_gets_its_caps_and_hang_limit_from_the_settings():
    g = settings()["gates"]
    args = checks.mutate_args()
    pairs = dict(zip(args[::2], args[1::2]))
    assert pairs == {"--repo": workdir(), "--mutants": str(g["mutants_per_file"]),
                     "--sabotages": str(g["sabotages_per_file"]), "--timeout": str(g["hang_seconds"])}


def test_g4_uses_the_configured_share():
    m = {"control": 1.0, "G4": [{"id": f"m{i}", "operator": "x", "line": 1, "caught": i < 7} for i in range(10)]}
    need = settings()["gates"]["mutation_catch_share"]
    assert checks.g4_mutation(m).passed == (0.7 >= need)
    assert checks.g4_mutation(m, need=0.7).passed
    assert checks.g4_mutation(m).detail["need"] == need


def test_a_rerun_of_some_checks_keeps_the_other_verdicts(tmp_path):
    old = {"gates": [{"gate": f"G{i} x", "passed": True, "detail": {}, "pending": i == 6} for i in range(8)]}
    (tmp_path / "gates.json").write_text(json.dumps(old), encoding="utf-8")
    merged = checks.merged_gates(tmp_path / "gates.json", [Gate("G6 fairness", True, {"solve": 1.0})])
    assert [g.gate.split()[0] for g in merged] == [f"G{i}" for i in range(8)]
    assert merged[6].passed and not merged[6].pending and merged[6].detail == {"solve": 1.0}
    assert merged[0].gate == "G0 x"


def test_triage_batches_fit_the_room_and_the_size():
    blocks = ["x" * 700] * 7  # about 200 tokens each
    assert triage.batches(blocks, 8, None) == [list(range(7))]
    assert triage.batches(blocks, 3, None) == [[0, 1, 2], [3, 4, 5], [6]]
    groups = triage.batches(blocks, 8, 450)
    assert all(sum(context.tokens(blocks[i]) for i in g) <= 450 for g in groups)
    assert sorted(i for g in groups for i in g) == list(range(7))
    assert triage.batches(["y" * 7000], 8, 10) == [[0]]  # a block larger than the room still goes alone


def test_trial_configurations_come_from_the_settings():
    configs = settings()["trials"]["configs"]
    assert trials.configs() == configs
    for name, c in configs.items():
        agent, model, extra = trials.harbor_args(name)
        table = settings()["groq"] if c["provider"] == "groq" else settings()["models"]
        assert (agent, model) == (c["agent"], c["model"])
        assert extra[:2] == ["-m", f"{table['litellm_prefix']}/{c['model']}"]
        if agent == table["harbor_agent"]:
            assert extra[2::2] == ["--ak"] * len(table.get("agent_kwargs", {}))
    t = settings()["trials"]
    assert trials.label(t["easy_from"]) == "easy"
    assert trials.label(t["medium_from"]) == "medium"
    assert trials.label(t["medium_from"] - 0.01) == "hard"


def test_prompts_name_the_repository_only_through_the_settings():
    from tugboat.agents import judge, spec, testwriter

    name = settings()["repo"]["name"]
    prompts = {"triage": triage.TRIAGE, "mine": triage.MINE, "spec": spec.WRITER, "critic": spec.CRITIC,
               "tests": testwriter.WRITER}
    prompts.update({f"judge.{k}": v for k, v in vars(judge).items() if k.isupper() and isinstance(v, str)})
    for station, prompt in prompts.items():
        assert name not in prompt.replace("{repo}", ""), station
    assert f"for the {name}\nlibrary" in context.fill(triage.TRIAGE)


def test_the_task_image_comes_from_the_settings():
    from tugboat.dock import dockerfile

    image, repo = settings()["image"], settings()["repo"]
    text = dockerfile()
    assert f"WORKDIR {workdir()}\n" in text
    assert "--no-install-recommends git " + " ".join(image["packages"]) + " \\\n" in text
    assert f"FROM {image['base']}\n" in text and f"{repo['url']}.git" in text and repo["base_commit"] in text
    assert repo["name"] not in text.replace(repo["url"], "").replace(workdir(), "")
