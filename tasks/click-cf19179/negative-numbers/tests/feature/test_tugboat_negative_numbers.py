"""Hidden feature tests: opt-in parsing of negative numbers. They fail at the base commit."""

import click
from click.testing import CliRunner

ON = {"allow_negative_numbers": True}


def run(cli, args):
    return CliRunner().invoke(cli, args)


def numbers_command(**settings):
    @click.command(context_settings=settings)
    @click.argument("values", nargs=-1, type=float)
    @click.option("--verbose", is_flag=True)
    def cli(values, verbose):
        click.echo(f"{list(values)} verbose={verbose}")

    return cli


def test_negative_integer_is_an_argument():
    """R1: -5 reaches an int argument when the setting is on."""

    @click.command(context_settings=ON)
    @click.argument("a", type=int)
    @click.argument("b", type=int)
    def add(a, b):
        click.echo(a + b)

    result = run(add, ["-5", "3"])
    assert result.exit_code == 0, result.output
    assert result.output == "-2\n"


def test_negative_decimal_is_an_argument():
    """R1: -0.5 reaches a float argument."""

    @click.command(context_settings=ON)
    @click.argument("x", type=float)
    def cli(x):
        click.echo(repr(x))

    result = run(cli, ["-0.5"])
    assert result.exit_code == 0, result.output
    assert result.output == "-0.5\n"


def test_multi_digit_negative_is_an_argument():
    """R1: -42 is read whole, not as option -4 with value 2."""

    @click.command(context_settings=ON)
    @click.argument("n")
    def cli(n):
        click.echo(n)

    result = run(cli, ["-42"])
    assert result.exit_code == 0, result.output
    assert result.output == "-42\n"


def test_setting_is_visible_on_the_context():
    """R1: ctx.allow_negative_numbers reports the setting; the Context keyword sets it."""
    seen = []

    @click.command(context_settings=ON)
    @click.pass_context
    def cli(ctx):
        seen.append(ctx.allow_negative_numbers)

    run(cli, [])
    assert seen == [True]
    assert click.Context(click.Command("x"), allow_negative_numbers=True).allow_negative_numbers is True
    assert click.Context(click.Command("x")).allow_negative_numbers is False


def test_command_class_default_is_used():
    """R1: a Command subclass can turn the setting on for every context it makes."""

    class NumberCommand(click.Command):
        allow_negative_numbers = True

    @click.command(cls=NumberCommand)
    @click.argument("n", type=int)
    def cli(n):
        click.echo(n * 2)

    result = run(cli, ["-3"])
    assert result.exit_code == 0, result.output
    assert result.output == "-6\n"


def test_variadic_argument_takes_negative_numbers():
    """R2: nargs=-1 collects negative and positive numbers alike."""
    result = run(numbers_command(**ON), ["-1", "2", "-3.5"])
    assert result.exit_code == 0, result.output
    assert result.output == "[-1.0, 2.0, -3.5] verbose=False\n"


def test_negative_numbers_mix_with_options():
    """R2: negative numbers and options can come in any order."""
    result = run(numbers_command(**ON), ["-1", "--verbose", "-2"])
    assert result.exit_code == 0, result.output
    assert result.output == "[-1.0, -2.0] verbose=True\n"


def test_option_named_like_a_number_wins():
    """R3: an option called -1 is still that option; other numbers are arguments."""

    @click.command(context_settings=ON)
    @click.option("-1", "one", is_flag=True)
    @click.argument("rest", nargs=-1)
    def cli(one, rest):
        click.echo(f"one={one} rest={list(rest)}")

    result = run(cli, ["-1", "-2"])
    assert result.exit_code == 0, result.output
    assert result.output == "one=True rest=['-2']\n"


def test_exponent_is_still_an_unknown_option():
    """R4: -1e3 is not a number in this sense, so it is still an unknown option."""

    @click.command(context_settings=ON)
    @click.argument("x", required=False)
    def cli(x):
        click.echo(x)

    result = run(cli, ["-1e3"])
    assert result.exit_code == 2
    assert "No such option" in result.output


def test_number_with_letters_or_bare_point_is_not_a_number():
    """R4: -5x and -.5 are handled as options, as before."""

    @click.command(context_settings=ON)
    @click.argument("x", required=False)
    def cli(x):
        click.echo(x)

    for token in ("-5x", "-.5"):
        result = run(cli, [token])
        assert result.exit_code == 2, token
        assert "No such option" in result.output


def test_subcommand_opts_in_on_its_own():
    """R5: a subcommand with the setting reads -5 even when its group does not have it."""

    @click.group()
    def cli():
        pass

    @cli.command(context_settings=ON)
    @click.argument("n", type=int)
    def show(n):
        click.echo(n)

    result = run(cli, ["show", "-5"])
    assert result.exit_code == 0, result.output
    assert result.output == "-5\n"


def test_group_setting_does_not_reach_subcommands():
    """R5: the group's setting is its own; a subcommand without it still rejects -5."""

    @click.group(context_settings=ON)
    def cli():
        pass

    @cli.command()
    @click.argument("n", type=int)
    def show(n):
        click.echo(n)

    @cli.command(context_settings=ON)
    @click.argument("n", type=int)
    def keep(n):
        click.echo(n)

    assert run(cli, ["show", "-5"]).exit_code == 2
    result = run(cli, ["keep", "-5"])
    assert result.exit_code == 0 and result.output == "-5\n"


def test_short_option_groups_still_work_with_the_setting():
    """R2, R6: -vv still counts twice when the setting is on."""

    @click.command(context_settings=ON)
    @click.option("-v", "verbose", count=True)
    @click.argument("n", type=int)
    def cli(verbose, n):
        click.echo(f"{verbose} {n}")

    result = run(cli, ["-vv", "-7"])
    assert result.exit_code == 0, result.output
    assert result.output == "2 -7\n"


def test_option_value_still_taken_with_the_setting():
    """R6: an option that takes a value still takes the following -5."""

    @click.command(context_settings=ON)
    @click.option("--offset", type=int)
    @click.argument("n", type=int)
    def cli(offset, n):
        click.echo(f"{offset} {n}")

    result = run(cli, ["--offset", "-5", "-6"])
    assert result.exit_code == 0, result.output
    assert result.output == "-5 -6\n"
