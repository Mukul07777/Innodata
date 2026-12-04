"""python -m tugboat: the same as the tugboat command (handy where .exe launchers are blocked)."""

from tugboat.cli import app

app(prog_name="tugboat")
