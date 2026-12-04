"""Hidden guard tests: behaviour that must not change. They pass at the base commit."""

import io
import sys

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


def test_echo_into_color_pager_keeps_styles(monkeypatch, capsys):
    """R6: with neither variable set, echo() into a pager opened with color=True keeps styles."""
    set_env(monkeypatch)
    with click.get_pager_file(color=True) as pager:
        click.echo(click.style("paged", fg="red"), file=pager)
    assert capsys.readouterr().out == click.style("paged", fg="red") + "\n"


def test_no_stream_follows_stdin(monkeypatch):
    """R6: with neither variable set and no stream given, the decision follows stdin."""
    set_env(monkeypatch)
    monkeypatch.setattr(sys, "stdin", FakeTTY())
    assert click._compat.should_strip_ansi() is False
    monkeypatch.setattr(sys, "stdin", io.StringIO())
    assert click._compat.should_strip_ansi() is True
