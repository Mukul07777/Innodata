"""Hidden guard tests: error output without notes, exit codes and str(). They pass before and after."""

import io

import click
from click.testing import CliRunner


def test_error_without_notes_is_unchanged():
    """R6: an exception without notes prints only the error line."""
    out = io.StringIO()
    click.ClickException("boom").show(file=out)
    assert out.getvalue() == "Error: boom\n"


def test_error_without_notes_still_goes_to_stderr():
    """R6: show() with no file still writes the error to stderr, never stdout."""

    @click.command()
    def cli():
        raise click.ClickException("boom")

    result = CliRunner().invoke(cli)
    assert result.exit_code == 1
    assert result.stdout == ""
    assert result.stderr == "Error: boom\n"


def test_error_without_notes_shown_directly_goes_to_stderr(capsys):
    """R6: calling show() without a file prints to stderr, as before."""
    click.ClickException("boom").show()
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == "Error: boom\n"


def test_usage_error_without_notes_is_unchanged():
    """R6: a usage error without notes prints usage, hint and error exactly as before."""

    @click.command()
    @click.pass_context
    def cli(ctx):
        raise click.UsageError("bad", ctx=ctx)

    result = CliRunner().invoke(cli)
    assert result.stderr == "Usage: cli [OPTIONS]\nTry 'cli --help' for help.\n\nError: bad\n"


def test_missing_option_message_is_unchanged():
    """R6: click's own usage errors print as before."""

    @click.command()
    @click.option("--name", required=True)
    def cli(name):
        pass

    result = CliRunner().invoke(cli)
    assert result.exit_code == 2
    assert result.stderr.endswith("Error: Missing option '--name'.\n")


def test_exit_code_is_one_with_notes():
    """R6: notes do not change a ClickException's exit code."""

    @click.command()
    def cli():
        e = click.ClickException("boom")
        e.add_note("note")
        raise e

    assert CliRunner().invoke(cli).exit_code == 1


def test_usage_error_exit_code_is_two_with_notes():
    """R6: notes do not change a UsageError's exit code."""

    @click.command()
    @click.pass_context
    def cli(ctx):
        e = click.UsageError("bad", ctx=ctx)
        e.add_note("note")
        raise e

    assert CliRunner().invoke(cli).exit_code == 2


def test_str_does_not_include_notes():
    """R6: str() of an exception is its message alone."""
    e = click.ClickException("boom")
    e.add_note("note")
    assert str(e) == "boom"
    assert e.format_message() == "boom"


def test_custom_exit_code_kept_with_notes():
    """R6: a subclass's own exit code survives notes."""

    class Quota(click.ClickException):
        exit_code = 7

    @click.command()
    def cli():
        e = Quota("over quota")
        e.add_note("delete old files")
        raise e

    assert CliRunner().invoke(cli).exit_code == 7
