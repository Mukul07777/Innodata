"""Hidden guard tests: options without a separator. They pass before and after."""

import click
from click.testing import CliRunner


def test_plain_option_keeps_commas():
    """R8: without a separator the value is one string."""

    @click.command()
    @click.option("--tag")
    def cli(tag):
        click.echo(repr(tag))

    assert CliRunner().invoke(cli, ["--tag", "a,b"]).output == "'a,b'\n"


def test_prompt_text_of_a_plain_option_unchanged():
    """R8: prompt=True still asks with the option's name, underscores as spaces."""

    @click.command()
    @click.option("--user-name", prompt=True)
    def cli(user_name):
        click.echo(f"hi {user_name}")

    assert click.Option(["--user-name"], prompt=True).prompt == "User name"
    result = CliRunner().invoke(cli, input="ann\n")
    assert result.exit_code == 0
    assert result.output == "User name: ann\nhi ann\n"


def test_multiple_option_keeps_each_value_whole():
    """R8: multiple=True without a separator collects whole values."""

    @click.command()
    @click.option("--tag", multiple=True)
    def cli(tag):
        click.echo(repr(tag))

    assert CliRunner().invoke(cli, ["--tag", "a,b", "--tag", "c"]).output == "('a,b', 'c')\n"


def test_nargs_two_option_unchanged():
    """R8: an option with nargs=2 takes two values as before."""

    @click.command()
    @click.option("--point", nargs=2, type=int)
    def cli(point):
        click.echo(repr(point))

    assert CliRunner().invoke(cli, ["--point", "1", "2"]).output == "(1, 2)\n"


def test_plain_metavar_in_help_unchanged():
    """R8: help for an option without a separator shows TEXT alone."""

    @click.command()
    @click.option("--name", help="Name.")
    def cli(name):
        pass

    out = CliRunner().invoke(cli, ["--help"]).output
    assert "--name TEXT  Name." in out


def test_multiple_envvar_splits_on_whitespace():
    """R8: a multiple option's environment variable still splits on whitespace."""

    @click.command()
    @click.option("--tag", multiple=True, envvar="TAGS")
    def cli(tag):
        click.echo(repr(tag))

    assert CliRunner().invoke(cli, [], env={"TAGS": "a,b c"}).output == "('a,b', 'c')\n"


def test_missing_plain_option_is_none():
    """R8: an option without a separator and without a value gives None."""

    @click.command()
    @click.option("--tag")
    def cli(tag):
        click.echo(repr(tag))

    assert CliRunner().invoke(cli, []).output == "None\n"
