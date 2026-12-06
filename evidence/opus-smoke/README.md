# Dry run of Harbor's Claude Code agent, before any Claude key (6 Dec 2026)

`harbor run -p tasks/click-cf19179/no-color-env -a claude-code -m anthropic/claude-opus-5-5` with a fake key
(`sk-ant-invalid-smoke-test`), so nothing was billed.

1. With Harbor's default setup time (360 s), the agent never started: installing Node from apt and then
   Claude Code took longer (AgentSetupTimeoutError).
2. With `--agent-setup-timeout-multiplier 4` (now `[harbor] agent_setup_timeout_multiplier` in tugboat.toml,
   applied to every real agent), the agent installed, started on claude-opus-5-5, and stopped only at the
   key: `api_error_status 401, "Invalid API key"` (AgentAuthenticationError). `trial.log` and
   `exception.txt` are that run.

With a real `ANTHROPIC_API_KEY` in `.env`, this is the point where the agent starts work.
