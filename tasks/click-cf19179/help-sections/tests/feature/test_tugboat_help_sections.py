"""Hidden feature tests: options grouped into help sections. They fail at the base commit."""

import click
from click.testing import CliRunner


def blocks(help_text):
    """Help output as [(heading, [entry, ...]), ...]; entries have their spacing collapsed."""
    out, current = [], None
    for line in help_text.splitlines():
        if line and not line.startswith(" ") and line.endswith(":"):
            current = (line[:-1], [])
            out.append(current)
        elif current is not None and line.startswith("  ") and line.strip():
            current[1].append(" ".join(line.split()))
        elif not line.strip():
            current = None
    return out


def help_of(cli, args=("--help",)):
    result = CliRunner().invoke(cli, list(args))
    assert result.exit_code == 0, result.output
    return result.output


def server():
    @click.command()
    @click.option("--host", help_section="Network", help="Host name.")
    @click.option("--debug", is_flag=True, help="Debug mode.")
    @click.option("--user", help_section="Auth", help="User name.")
    @click.option("--port", type=int, help_section="Network", help="Port.")
    @click.option("--token", help_section="Auth", help="Token.")
    def cli(host, debug, user, port, token):
        pass

    return cli


def test_help_section_is_stored():
    """R1: the option keeps its help_section, None by default."""
    assert click.Option(["--host"], help_section="Network").help_section == "Network"
    assert click.Option(["--host"]).help_section is None


def test_decorator_passes_help_section():
    """R1: @click.option(help_section=...) reaches the option."""
    cli = server()
    sections = {p.name: p.help_section for p in cli.params}
    assert sections == {"host": "Network", "debug": None, "user": "Auth", "port": "Network", "token": "Auth"}


def test_section_gets_its_own_heading():
    """R2: a section is a block headed by its name and a colon."""
    out = help_of(server())
    assert "\nNetwork:\n" in out
    assert "\nAuth:\n" in out


def test_section_lists_options_like_the_options_block():
    """R2: each entry shows the option, its metavar and its help text."""
    b = dict(blocks(help_of(server())))
    assert b["Network"] == ["--host TEXT Host name.", "--port INTEGER Port."]
    assert b["Options"] == ["--debug Debug mode.", "--help Show this message and exit."]


def test_sections_follow_first_declaration_order():
    """R3: Options first, then sections in the order their first option was declared."""
    assert [name for name, _ in blocks(help_of(server()))] == ["Options", "Network", "Auth"]


def test_options_keep_declaration_order_within_a_section():
    """R3: within a section the options keep their order."""

    @click.command()
    @click.option("--zeta", help_section="S")
    @click.option("--alpha", help_section="S")
    @click.option("--mid", help_section="S")
    def cli(zeta, alpha, mid):
        pass

    b = dict(blocks(help_of(cli)))
    assert [e.split()[0] for e in b["S"]] == ["--zeta", "--alpha", "--mid"]


def test_help_option_stays_under_options():
    """R4: --help is listed under Options even when every other option has a section."""

    @click.command()
    @click.option("--host", help_section="Network")
    def cli(host):
        pass

    b = blocks(help_of(cli))
    assert [name for name, _ in b] == ["Options", "Network"]
    assert b[0][1] == ["--help Show this message and exit."]


def test_section_named_options_joins_the_options_block():
    """R4: help_section="Options" lists the option under the one Options heading."""

    @click.command()
    @click.option("--a", help_section="Options", help="A.")
    @click.option("--b", help_section="Extra", help="B.")
    def cli(a, b):
        pass

    out = help_of(cli)
    assert out.count("Options:") == 1
    b = dict(blocks(out))
    assert b["Options"][0] == "--a TEXT A."


def test_hidden_option_not_listed_in_its_section():
    """R5: a hidden option does not appear in its section."""

    @click.command()
    @click.option("--host", help_section="Network")
    @click.option("--secret", help_section="Network", hidden=True)
    def cli(host, secret):
        pass

    b = dict(blocks(help_of(cli)))
    assert [e.split()[0] for e in b["Network"]] == ["--host"]


def test_section_of_only_hidden_options_is_not_shown():
    """R5: a section whose options are all hidden has no heading."""

    @click.command()
    @click.option("--host", help_section="Network")
    @click.option("--secret", help_section="Internal", hidden=True)
    def cli(host, secret):
        pass

    out = help_of(cli)
    assert "Internal" not in out
    assert [name for name, _ in blocks(out)] == ["Options", "Network"]


def test_group_sections_come_before_commands():
    """R6: for a group, Options, then sections, then Commands."""

    @click.group()
    @click.option("--host", help_section="Network")
    def cli(host):
        pass

    @cli.command()
    def sync():
        """Sync now."""

    assert [name for name, _ in blocks(help_of(cli))] == ["Options", "Network", "Commands"]


def test_subcommand_sections_in_its_own_help():
    """R2, R6: a subcommand's sections show in the subcommand's help."""

    @click.group()
    def cli():
        pass

    @cli.command()
    @click.option("--retries", type=int, help_section="Retry", help="Tries.")
    def fetch(retries):
        pass

    b = dict(blocks(help_of(cli, ["fetch", "--help"])))
    assert b["Retry"] == ["--retries INTEGER Tries."]


def test_info_dict_has_help_section():
    """R7: to_info_dict() includes the section's name."""
    info = click.Option(["--host"], help_section="Network").to_info_dict()
    assert info["help_section"] == "Network"


def test_info_dict_through_the_command():
    """R7: the command's info dict carries each option's section, and only where set."""
    cli = server()
    with click.Context(cli) as ctx:
        params = {p["name"]: p for p in cli.to_info_dict(ctx)["params"]}
    assert params["host"]["help_section"] == "Network"
    assert params["token"]["help_section"] == "Auth"
    assert "help_section" not in params["debug"]
