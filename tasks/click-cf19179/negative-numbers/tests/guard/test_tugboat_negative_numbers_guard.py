"""Hidden guard tests: parsing without the setting. They pass before and after."""

import pytest

import click
from click.exceptions import NoSuchOption
from click.parser import _OptionParser
from click.testing import CliRunner


def test_negative_number_is_an_unknown_option_by_default():
    """R6: without the setting, -5 is still an unknown option."""

    @click.command()
    @click.argument("n", type=int)
    def cli(n):
        click.echo(n)

    result = CliRunner().invoke(cli, ["-5"])
    assert result.exit_code == 2
    assert "No such option" in result.output and "-5" in result.output


def test_short_option_groups_by_default():
    """R6: -vv counts twice without the setting."""

    @click.command()
    @click.option("-v", "verbose", count=True)
    def cli(verbose):
        click.echo(verbose)

    result = CliRunner().invoke(cli, ["-vv"])
    assert result.output == "2\n"


def test_option_takes_a_negative_value_by_default():
    """R6: an option that takes a value takes the following -5 without the setting."""

    @click.command()
    @click.option("--offset", type=int)
    def cli(offset):
        click.echo(offset)

    result = CliRunner().invoke(cli, ["--offset", "-5"])
    assert result.exit_code == 0
    assert result.output == "-5\n"


def test_double_dash_makes_negative_numbers_arguments():
    """R6: after --, -5 is an argument, as before."""

    @click.command()
    @click.argument("values", nargs=-1, type=int)
    def cli(values):
        click.echo(sum(values))

    result = CliRunner().invoke(cli, ["--", "-5", "-2"])
    assert result.exit_code == 0
    assert result.output == "-7\n"


def test_short_option_with_attached_number_value():
    """R3, R6: -n5 still gives option -n the value 5."""

    @click.command()
    @click.option("-n", type=int)
    def cli(n):
        click.echo(n)

    result = CliRunner().invoke(cli, ["-n5"])
    assert result.output == "5\n"


def test_info_dict_of_context_unchanged():
    """R6: to_info_dict() of a context keeps its keys."""
    ctx = click.Context(click.Command("x"))
    assert set(ctx.to_info_dict()) == {"command", "info_name", "allow_extra_args", "allow_interspersed_args",
                                       "ignore_unknown_options", "auto_envvar_prefix"}


def parser_without_context():
    """A parser made without a context, as click's own tests make one, with an option --name."""
    parser = _OptionParser()
    parser.add_option(obj=click.Option(["--name"]), opts=["--name"], dest="name")
    return parser


def test_parser_without_context_reads_options_between_arguments():
    """R6: a parser made without a context still reads options placed between arguments."""
    opts, args, _ = parser_without_context().parse_args(["a", "--name", "x", "b"])
    assert opts == {"name": "x"}
    assert args == ["a", "b"]


def test_parser_without_context_rejects_unknown_options():
    """R6: a parser made without a context still reports an unknown option."""
    with pytest.raises(NoSuchOption):
        parser_without_context().parse_args(["--nope"])


def test_parser_without_context_rejects_negative_numbers():
    """R6: a parser made without a context has no setting, so -5 is still an unknown option."""
    with pytest.raises(NoSuchOption):
        parser_without_context().parse_args(["-5"])
