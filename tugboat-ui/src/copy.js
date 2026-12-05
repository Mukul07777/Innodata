/* The web app's words that do not come from a run: what each check asks, the stations, the glossary
   and the published results Tugboat answers. Every number and name in them that Tugboat is set up
   with (thresholds, versions, models, the repository) comes from the run data's settings, which
   `tugboat export` and `tugboat serve` read from tugboat.toml. Nothing here is a run result. */

const pct = x => (x == null ? "…" : Math.round(100 * x) + "%");
const n = x => (x == null || x === "" ? "…" : String(x));

export default function copy(s = {}) {
  const lib = n(s.repo_name);
  const runs = n(s.reference_runs);
  const explain = {
    seed: "A real feature request from the project's issue list, picked as the starting point for one task.",
    statement: "The written instructions for a task: what to build, as numbered rules, and what is out of scope.",
    spec: "The written instructions for a task: what to build, as numbered rules, and what is out of scope.",
    requirement: "One numbered rule in the instruction, such as R1. Every test names the rule it checks.",
    "reference patch": "A finished solution to the task, written by Tugboat. It proves the task can be solved. Agents never see it.",
    "hidden tests": "Tests the agent cannot see. They decide whether its work counts.",
    "feature test": "A test that fails before the change and passes after it. The guide calls it fail_to_pass.",
    "guard test": "A test that passes before and after the change, so old behaviour cannot break. The guide calls it pass_to_pass.",
    oracle: "Harbor's agent that applies the reference patch. It should score 1.0 every time.",
    "empty agent": "Harbor's nop agent, which changes nothing. Its score must be 0.0, or the tests prove nothing.",
    mutant: "A copy of the solution with one small deliberate bug. Good tests fail on it.",
    sabotage: "A deliberate break of nearby old behaviour. Good guard tests notice it.",
    reward: "A run's score: 0.0 if any guard test fails, otherwise the share of feature tests that pass.",
    "base commit": "The exact version of the project that every task starts from.",
    Harbor: "The open-source framework that packages these tasks and runs them in Docker.",
    docked: "Passed all eight checks and saved as a finished task.",
    "rate limit": "The model provider caps how much we can use per minute and per day. When it is reached, work waits and resumes later.",
    agentless: "A fixed recipe: the model is asked for the patch step by step, with no free-roaming agent.",
    "run log": "The record of every step, model call and cost. It can rebuild every task without API keys.",
    replay: "Plays the run log back line by line, oldest first, as it was written.",
    G0: "Check 0, the package check: is the task folder complete and valid?",
    G1: "Check 1, the empty-agent check: do the tests fail when nobody does the work?",
    G2: "Check 2, the reference check: does the reference patch pass every time?",
    G3: "Check 3, test sorting: is each test in the right list?",
    G4: "Check 4, the almost-right check: do the tests catch planted bugs?",
    G5: "Check 5, the old-features check: do the tests notice a broken old feature?",
    G6: "Check 6, the fairness check: is every tested rule written in the instruction?",
    G7: "Check 7, the newness check: is the feature new and different from other tasks?"
  };
  return {
    explain,
    checks: [
      {
        name: "Package check",
        q: "Is the task folder complete and valid?",
        how: "harbor lint, plus a check of task.toml: the full 40-character base commit, the licence and all five parts.",
        rule: "No errors"
      },
      {
        name: "Empty-agent check",
        q: "Do the tests fail when nobody does the work?",
        how: "Harbor runs its nop agent, which changes nothing, against the task.",
        rule: "Score 0.0"
      },
      {
        name: "Reference check",
        q: `Does the reference solution pass every test, ${runs} runs in a row?`,
        how: `Harbor runs its oracle agent, which applies the reference patch, ${runs} times side by side.`,
        rule: `Score 1.0 on all ${runs} runs, with identical results`
      },
      {
        name: "Test sorting",
        q: "Is every test in the right list?",
        how: "Each test runs before and after the patch. Fail then pass makes a feature test; pass then pass makes a guard test.",
        rule: "Both lists exact"
      },
      {
        name: "Almost-right check",
        q: "Do the tests catch code that is nearly correct?",
        how: `Up to ${n(s.mutants_per_file)} small bugs per changed file are planted in the reference patch, plus plausible wrong versions written by the model.`,
        rule: `At least ${pct(s.mutation_catch_share)} caught`
      },
      {
        name: "Old-features check",
        q: "Do the tests notice when an old feature breaks?",
        how: `The reference patch is run with a deliberate break in nearby old behaviour that the tests run, up to ${n(s.sabotages_per_file)} per changed file.`,
        rule: "Every break scores 0.0"
      },
      {
        name: "Fairness check",
        q: "Is every tested rule written in the instructions, with no answer leaked?",
        how: `Each test is traced to a numbered rule, the instruction is scanned for patch code, and a second model (${n(s.solver)}) solves the task from the instruction alone.`,
        rule: "All rules traced, nothing leaked, solved"
      },
      {
        name: "Newness check",
        q: "Is the feature new, and different from every other task?",
        how: `The feature's new names and API are searched for in ${lib} ${n(s.release)} and on upstream main, and its behaviour fingerprint is compared with every other task.`,
        rule: `Absent upstream, distance ${n(s.novelty_distance)} or more`
      }
    ],
    kinds: ["New capability", "New rule on old behaviour", "New interaction", "Opt-in change"],
    evidence: [
      ["Claude 4.5 Opus", "SWE-bench", 74.4, "74.4%", "FeatureBench feature tasks", 11.0, "11.0%", "FeatureBench, 2026", "https://arxiv.org/abs/2602.10975"],
      ["OpenHands with Claude 3.7 Sonnet", "SWE-bench Verified", 43.2, "43.20%", "SWE-bench-Live fresh tasks", 19.25, "19.25%", "SWE-bench-Live, 2025", "https://arxiv.org/abs/2505.23419"],
      ["SWE-Agent with GPT-4", "SWE-bench", 12.47, "12.47%", "After removing leaked and weakly tested tasks", 3.97, "3.97%", "SWE-Bench+, 2024", "https://arxiv.org/abs/2410.06992"]
    ],
    stations: [
      ["Cartographer", "Maps the code", `Builds ${lib} ${n(s.release)} in Docker, checks that every existing test passes, and maps which tests cover which code.`, "census.json, code map"],
      ["Seed Miner", "Finds real requests", `Reads ${lib}'s open feature requests and spots new ideas at its extension points. Drops bug reports, exploit ideas, network-bound ideas and anything that already exists.`, "seed list"],
      ["Spec Writer", "Writes the instructions", "Turns a request into instruction.md with numbered rules (R1, R2 and so on), examples and what is out of scope. A critic asks for fixes where it is unclear.", "instruction.md"],
      ["Builder", "Writes the reference solution", `${n(s.builder_agent)} with ${n(s.generator)} writes the patch inside the task's own Docker image. It never sees the tests.`, "solution.patch"],
      ["Test Writer", "Writes the tests, blind", "Writes feature and guard tests from the instruction alone. It never sees the patch.", "feature and guard tests"],
      ["Packager", "Packs the Harbor task", `Fills the five-part Harbor template and copies ${lib}'s own tests unchanged.`, "task folder"],
      ["Gatekeeper", "Runs the eight checks", `Runs every check in Docker through Harbor and sends failures back for repair, at most ${n(s.check_repairs)} times.`, "evidence files"],
      ["Dock", "Keeps ready tasks", "Saves tasks that pass all eight checks, with their evidence, and sends them to agent tests.", "tasks/ and evidence/"]
    ],
    terms: [
      ["Task", "A coding job for an AI agent: an instruction, a starting repository, hidden tests and a reference solution."],
      ["Harbor", `The open-source framework that packages and runs these tasks in Docker. Tugboat uses version ${n(s.harbor)}.`],
      ["Base commit", `The exact version of ${lib} that every task starts from: release ${n(s.release)}, commit ${n(s.commit)}.`],
      ["Reference solution", "The patch that proves the task can be solved. Harbor's oracle agent applies it."],
      ["Empty agent", "Harbor's nop agent, which changes nothing. Its score must be 0.0."],
      ["Feature tests", "Tests that fail before the change and pass after it. The guide calls them fail_to_pass."],
      ["Guard tests", "Tests that pass before and after the change, so old behaviour cannot break. The guide calls them pass_to_pass."],
      ["Reward", "A run's score: 0.0 if any guard test fails, otherwise the share of feature tests that pass."],
      ["Almost-right code", "A small deliberate bug planted in the reference solution, also called a mutant. Good tests catch it."],
      ["Broken old feature", "A deliberate break of nearby old behaviour, also called sabotage. Guard tests must catch it."],
      ["Requirement", "One numbered rule in the instruction, such as R1. Every test names the rule it checks."],
      ["Distance", `How different two tasks are, from 0 (the same) to 1 (nothing shared). Tasks must be at least ${n(s.novelty_distance)} apart.`],
      ["Agent test", `Real AI agents try a ready task ${n(s.trial_attempts)} times each, to measure how hard it is.`],
      ["Run log", "The record of every step, model call and cost. It can rebuild every task without API keys."]
    ]
  };
}
