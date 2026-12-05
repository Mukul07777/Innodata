"""Hidden guard tests: help without sections. They pass before and after."""

import click
from click.testing import CliRunner


def test_help_without_sections_is_unchanged():
    """R8: a command without sections prints exactly the old help."""

    @click.command()
    @click.option("--host", help="Host name.")
    @click.option("--port", type=int, help="Port.")
    def cli(host, port):
        """Serve files."""

    result = CliRunner().invoke(cli, ["--help"])
    assert result.output == (
        "Usage: cli [OPTIONS]\n"
        "\n"
        "  Serve files.\n"
        "\n"
        "Options:\n"
        "  --host TEXT     Host name.\n"
        "  --port INTEGER  Port.\n"
        "  --help          Show this message and exit.\n"
    )


def test_group_help_without_sections_is_unchanged():
    """R6, R8: a group without sections lists Options then Commands as before."""

    @click.group()
    @click.option("--verbose", is_flag=True, help="Talk more.")
    def cli(verbose):
        pass

    @cli.command()
    def sync():
        """Sync now."""

    result = CliRunner().invoke(cli, ["--help"])
    assert result.output == (
        "Usage: cli [OPTIONS] COMMAND [ARGS]...\n"
        "\n"
        "Options:\n"
        "  --verbose  Talk more.\n"
        "  --help     Show this message and exit.\n"
        "\n"
        "Commands:\n"
        "  sync  Sync now.\n"
    )


def test_hidden_option_without_section_stays_hidden():
    """R5, R8: hidden options stay out of help."""

    @click.command()
    @click.option("--secret", hidden=True)
    def cli(secret):
        pass

    assert "--secret" not in CliRunner().invoke(cli, ["--help"]).output


def test_info_dict_of_plain_option_unchanged():
    """R7: an option without a section has the same info keys as before."""
    info = click.Option(["--host"]).to_info_dict()
    assert "help_section" not in info
    assert {"name", "param_type_name", "opts", "help", "hidden"} <= set(info)


def test_prompt_text_of_an_option_unchanged():
    """R8: prompt=True still asks with the option's name, underscores as spaces."""

    @click.command()
    @click.option("--user-name", prompt=True)
    def cli(user_name):
        click.echo(f"hi {user_name}")

    assert click.Option(["--user-name"], prompt=True).prompt == "User name"
    result = CliRunner().invoke(cli, input="ann\n")
    assert result.exit_code == 0
    assert result.output == "User name: ann\nhi ann\n"


def test_positional_arguments_section_unchanged():
    """R8: documented arguments keep their own section before Options."""

    @click.command()
    @click.argument("src", help="Source.")
    @click.option("--force", is_flag=True, help="Overwrite.")
    def cli(src, force):
        pass

    out = CliRunner().invoke(cli, ["--help"]).output
    assert out.index("Positional arguments:") < out.index("Options:")
