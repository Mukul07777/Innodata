"""Hidden feature tests: exception notes in error output. They fail at the base commit."""

import io

import click
from click.testing import CliRunner


def shown(exc):
    out = io.StringIO()
    exc.show(file=out)
    return out.getvalue()


def raising(exc_factory):
    @click.command()
    @click.pass_context
    def cli(ctx):
        raise exc_factory(ctx)

    return cli


def test_note_follows_the_message():
    """R1: a note is printed on its own line right after the error line."""
    e = click.ClickException("boom")
    e.add_note("check the config file")
    assert shown(e) == "Error: boom\ncheck the config file\n"


def test_command_prints_note_on_stderr():
    """R1: a command's error and its note both go to stderr."""

    def make(ctx):
        e = click.ClickException("cannot deploy")
        e.add_note("run login first")
        return e

    result = CliRunner().invoke(raising(make))
    assert result.stderr == "Error: cannot deploy\nrun login first\n"
    assert result.stdout == ""


def test_subclass_with_its_own_message_shows_notes():
    """R1: subclasses that format their own message show notes too."""

    class Custom(click.ClickException):
        def format_message(self):
            return "custom text"

    e = Custom("ignored")
    e.add_note("a note")
    assert shown(e) == "Error: custom text\na note\n"


def test_file_error_shows_note_last():
    """R1: FileError shows its note after the error line."""
    e = click.FileError("data.csv", hint="permission denied")
    e.add_note("try sudo")
    lines = shown(e).splitlines()
    assert lines[0].startswith("Error: ") and "data.csv" in lines[0]
    assert lines[1:] == ["try sudo"]


def test_notes_keep_their_order():
    """R2: several notes print in the order they were added."""
    e = click.ClickException("boom")
    for note in ("first", "second", "third"):
        e.add_note(note)
    assert shown(e) == "Error: boom\nfirst\nsecond\nthird\n"


def test_notes_keep_their_order_from_a_command():
    """R2: the order holds when a command raises the exception."""

    def make(ctx):
        e = click.ClickException("boom")
        e.add_note("b")
        e.add_note("a")
        return e

    result = CliRunner().invoke(raising(make))
    assert result.stderr.splitlines() == ["Error: boom", "b", "a"]


def test_usage_error_notes_follow_the_error_line():
    """R3: usage and help hint first, then the error, then the notes."""

    def make(ctx):
        e = click.UsageError("bad combination", ctx=ctx)
        e.add_note("use --a or --b, not both")
        return e

    result = CliRunner().invoke(raising(make))
    assert result.exit_code == 2
    assert result.stderr == (
        "Usage: cli [OPTIONS]\n"
        "Try 'cli --help' for help.\n"
        "\n"
        "Error: bad combination\n"
        "use --a or --b, not both\n"
    )


def test_bad_parameter_note_from_a_callback():
    """R3: a BadParameter raised by a callback shows its note after the error."""

    def check(ctx, param, value):
        if value is not None and value < 1:
            e = click.BadParameter("must be positive")
            e.add_note("ports start at 1")
            raise e
        return value

    @click.command()
    @click.option("--port", type=int, callback=check)
    def cli(port):
        pass

    result = CliRunner().invoke(cli, ["--port", "0"])
    lines = result.stderr.splitlines()
    assert lines[0] == "Usage: cli [OPTIONS]"
    assert lines[-2].startswith("Error: Invalid value for '--port'") and lines[-2].endswith("must be positive")
    assert lines[-1] == "ports start at 1"


def test_usage_error_without_context_shows_notes():
    """R3: without a context there is no usage line, and the note still follows the error."""
    e = click.UsageError("wrong")
    e.add_note("see the manual")
    assert shown(e) == "Error: wrong\nsee the manual\n"


def test_multi_line_note_is_printed_whole():
    """R4: every line of a multi-line note is printed."""
    e = click.ClickException("boom")
    e.add_note("line one\nline two")
    assert shown(e) == "Error: boom\nline one\nline two\n"


def test_multi_line_note_from_a_command():
    """R4: a multi-line note keeps its lines when a command raises it."""

    def make(ctx):
        e = click.ClickException("boom")
        e.add_note("Hints:\n  - check A\n  - check B")
        return e

    result = CliRunner().invoke(raising(make))
    assert result.stderr == "Error: boom\nHints:\n  - check A\n  - check B\n"


class Thing:
    def __str__(self):
        return "as str"

    def __repr__(self):
        return "Thing(as repr)"


def test_non_string_note_uses_repr():
    """R5: a note that is not a string is shown as its repr()."""
    e = click.ClickException("boom")
    e.__notes__ = [Thing()]
    assert shown(e) == "Error: boom\nThing(as repr)\n"


def test_non_string_note_among_strings():
    """R2, R5: mixed notes keep their order; only the non-string one uses repr()."""
    e = click.ClickException("boom")
    e.__notes__ = ["first", Thing(), "last"]
    assert shown(e) == "Error: boom\nfirst\nThing(as repr)\nlast\n"
