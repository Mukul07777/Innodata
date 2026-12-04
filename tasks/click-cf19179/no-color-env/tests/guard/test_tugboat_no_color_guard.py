"""Hidden guard tests: behaviour that must not change. They pass at the base commit."""

import io

import click


class FakeTTY(io.StringIO):
    """A text stream that says it is a terminal."""

    def isatty(self):
        return True


def styled(text="ok"):
    return click.style(text, fg="green") + "\n"


def set_env(monkeypatch, no_color=None, force_color=None):
    for name, value in (("NO_COLOR", no_color), ("FORCE_COLOR", force_color)):
        if value is None:
            monkeypatch.delenv(name, raising=False)
        else:
            monkeypatch.setenv(name, value)


def test_empty_no_color_keeps_terminal_styles(monkeypatch):
    """R4: an empty NO_COLOR counts as unset, so a terminal keeps its styles."""
    set_env(monkeypatch, no_color="")
    out = FakeTTY()
    click.secho("ok", fg="green", file=out)
    assert out.getvalue() == styled()


def test_empty_force_color_still_strips_in_pipe(monkeypatch):
    """R4: an empty FORCE_COLOR counts as unset, so a pipe still loses its styles."""
    set_env(monkeypatch, force_color="")
    out = io.StringIO()
    click.secho("ok", fg="green", file=out)
    assert out.getvalue() == "ok\n"


def test_explicit_color_true_beats_no_color(monkeypatch):
    """R5: color=True keeps styles even when NO_COLOR is set."""
    set_env(monkeypatch, no_color="1")
    out = io.StringIO()
    click.secho("ok", fg="green", file=out, color=True)
    assert out.getvalue() == styled()


def test_explicit_color_false_beats_force_color(monkeypatch):
    """R5: color=False removes styles even when FORCE_COLOR is set."""
    set_env(monkeypatch, force_color="1")
    out = FakeTTY()
    click.echo(click.style("ok", fg="green"), file=out, color=False)
    assert out.getvalue() == "ok\n"


def test_unset_variables_keep_terminal_styles(monkeypatch):
    """R6: with neither variable set, a terminal keeps its styles."""
    set_env(monkeypatch)
    out = FakeTTY()
    click.secho("ok", fg="green", file=out)
    assert out.getvalue() == styled()


def test_unset_variables_strip_in_pipe(monkeypatch):
    """R6: with neither variable set, a pipe loses its styles."""
    set_env(monkeypatch)
    out = io.StringIO()
    click.secho("ok", fg="green", file=out)
    assert out.getvalue() == "ok\n"
