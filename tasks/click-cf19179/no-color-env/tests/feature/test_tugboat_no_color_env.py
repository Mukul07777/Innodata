"""Hidden feature tests: NO_COLOR and FORCE_COLOR. They fail at the base commit."""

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


def test_no_color_strips_secho_on_terminal(monkeypatch):
    """R1: NO_COLOR removes ANSI styles from secho() even on a terminal."""
    set_env(monkeypatch, no_color="1")
    out = FakeTTY()
    click.secho("ok", fg="green", file=out)
    assert out.getvalue() == "ok\n"


def test_no_color_strips_echo_of_styled_text_on_terminal(monkeypatch):
    """R1: NO_COLOR removes ANSI styles from echo() of styled text on a terminal."""
    set_env(monkeypatch, no_color="true")
    out = FakeTTY()
    click.echo(click.style("deploy", fg="red", bold=True), file=out)
    assert out.getvalue() == "deploy\n"


def test_force_color_keeps_secho_styles_in_pipe(monkeypatch):
    """R2: FORCE_COLOR keeps ANSI styles from secho() when output is not a terminal."""
    set_env(monkeypatch, force_color="1")
    out = io.StringIO()
    click.secho("ok", fg="green", file=out)
    assert out.getvalue() == styled()


def test_force_color_keeps_echo_styles_in_pipe(monkeypatch):
    """R2: FORCE_COLOR keeps ANSI styles from echo() when output is not a terminal."""
    set_env(monkeypatch, force_color="yes")
    out = io.StringIO()
    click.echo(click.style("ok", fg="green"), file=out)
    assert out.getvalue() == styled()


def test_no_color_wins_over_force_color(monkeypatch):
    """R3: with both variables set, NO_COLOR wins, even on a terminal."""
    set_env(monkeypatch, no_color="1", force_color="1")
    out = FakeTTY()
    click.secho("ok", fg="green", file=out)
    assert out.getvalue() == "ok\n"
