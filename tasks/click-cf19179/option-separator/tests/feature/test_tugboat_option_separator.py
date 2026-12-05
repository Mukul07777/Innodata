"""Hidden feature tests: options that split their value on a separator. They fail at the base commit."""

import pytest

import click
from click.testing import CliRunner


def show(**option_kwargs):
    """A command that prints the repr of its --tags value."""

    @click.command()
    @click.option("--tags", **option_kwargs)
    def cli(tags):
        click.echo(repr(tags))

    return cli


def run(cli, args, **kw):
    return CliRunner().invoke(cli, args, **kw)


def test_value_is_split_into_a_tuple():
    """R1: --tags a,b,c gives ("a", "b", "c")."""
    result = run(show(separator=","), ["--tags", "a,b,c"])
    assert result.exit_code == 0, result.output
    assert result.output == "('a', 'b', 'c')\n"


def test_other_separators_work():
    """R1: the separator can be any string, such as ':' or '::'."""
    assert run(show(separator=":"), ["--tags", "x:y"]).output == "('x', 'y')\n"
    assert run(show(separator="::"), ["--tags=a::b:c"]).output == "('a', 'b:c')\n"


def test_pieces_use_the_option_type():
    """R2: each piece is converted with type=int."""
    result = run(show(separator=",", type=int), ["--tags", "1,2,3"])
    assert result.exit_code == 0, result.output
    assert result.output == "(1, 2, 3)\n"


def test_bad_piece_is_a_usage_error():
    """R2: a piece that does not convert fails with exit code 2 and names the piece."""
    result = run(show(separator=",", type=int), ["--tags", "1,x,3"])
    assert result.exit_code == 2
    assert "'x'" in result.output


def test_empty_pieces_are_dropped():
    """R3: a,,b, gives ("a", "b")."""
    result = run(show(separator=","), ["--tags", "a,,b,"])
    assert result.output == "('a', 'b')\n"


def test_pieces_are_not_stripped():
    """R3: spaces around pieces are kept."""
    result = run(show(separator=","), ["--tags", "a, b"])
    assert result.output == "('a', ' b')\n"


def test_multiple_uses_are_joined_in_order():
    """R4: --tags a,b --tags c gives one flat tuple."""
    result = run(show(separator=",", multiple=True), ["--tags", "a,b", "--tags", "c"])
    assert result.exit_code == 0, result.output
    assert result.output == "('a', 'b', 'c')\n"


def test_multiple_with_type_and_empty_pieces():
    """R2, R3, R4: every use is split, converted and cleaned the same way."""
    result = run(show(separator=",", multiple=True, type=int), ["--tags", "3,", "--tags", ",1,2"])
    assert result.output == "(3, 1, 2)\n"


def test_string_default_is_split():
    """R5: a string default is split like a command-line value."""
    result = run(show(separator=",", default="x,y"), [])
    assert result.output == "('x', 'y')\n"


def test_list_default_is_used_piece_by_piece():
    """R5: a list default is used as its pieces, each converted."""
    result = run(show(separator=",", type=int, default=[4, "5"]), [])
    assert result.output == "(4, 5)\n"


def test_environment_variable_is_split():
    """R5: the option's environment variable is split on the separator."""
    result = run(show(separator=",", envvar="TAGS"), [], env={"TAGS": "p,q"})
    assert result.output == "('p', 'q')\n"


def test_no_value_gives_an_empty_tuple():
    """R5: with no value at all the command receives ()."""
    result = run(show(separator=","), [])
    assert result.exit_code == 0, result.output
    assert result.output == "()\n"


def test_default_none_gives_an_empty_tuple():
    """R5: default=None is no value at all, so the command receives ()."""
    result = run(show(separator=",", default=None), [])
    assert result.exit_code == 0, result.output
    assert result.output == "()\n"


def test_required_option_without_pieces_is_missing():
    """R5: a required option with no value is reported as missing."""
    result = run(show(separator=",", required=True), [])
    assert result.exit_code == 2
    assert "Missing option '--tags'" in result.output


def test_help_shows_the_separator_in_the_metavar():
    """R6: --help shows TEXT,... and INTEGER,..."""

    @click.command()
    @click.option("--tags", separator=",", help="Tags.")
    @click.option("--ids", separator=",", type=int, help="Ids.")
    def cli(tags, ids):
        pass

    out = run(cli, ["--help"]).output
    assert "--tags TEXT,..." in out
    assert "--ids INTEGER,..." in out


def test_explicit_metavar_is_unchanged():
    """R6: an explicit metavar is shown as given."""

    @click.command()
    @click.option("--tags", separator=",", metavar="LIST", help="Tags.")
    def cli(tags):
        pass

    out = run(cli, ["--help"]).output
    assert "--tags LIST " in out and "LIST," not in out


@pytest.mark.parametrize("kwargs", [
    {"is_flag": True},
    {"count": True},
    {"nargs": 2},
])
def test_separator_with_flags_counts_or_nargs_is_refused(kwargs):
    """R7: separator with is_flag, count or nargs other than 1 raises TypeError."""
    assert click.Option(["--tags"], separator=",").separator == ","  # a plain separator is accepted
    with pytest.raises(TypeError):
        click.Option(["--tags"], separator=",", **kwargs)


def test_empty_separator_is_refused():
    """R7: an empty separator raises TypeError; the attribute holds a valid one."""
    with pytest.raises(TypeError):
        click.Option(["--tags"], separator="")
    assert click.Option(["--tags"], separator=";").separator == ";"
    assert click.Option(["--tags"]).separator is None
