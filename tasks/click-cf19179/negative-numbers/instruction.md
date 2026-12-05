# Opt-in parsing of negative numbers

The repository in /app/click is the click library at version 8.5.1.

Click reads every token that starts with a dash as an option, so a command
that takes numbers cannot be called as `calc add -5 3`: click stops with
"No such option: -5". Users want a command to be able to opt in to reading
such tokens as numbers, while keeping today's behaviour by default.

## Public interface

A new context setting, `allow_negative_numbers` (bool):

- `click.Context(command, ..., allow_negative_numbers=None)`: a new
  keyword argument; None means "use the command's default".
- `click.Command.allow_negative_numbers`: a class attribute that gives
  the default, False, like `ignore_unknown_options`.
- `ctx.allow_negative_numbers`: the value in effect for that context.
- Usually set with `@click.command(context_settings={"allow_negative_numbers": True})`.

## Required behaviour

R1. When a command's context has allow_negative_numbers set to True, a
    token made of a minus sign and digits, optionally followed by a
    decimal point and more digits (such as -5, -42 or -0.5), is read as a
    positional value instead of an option.
R2. Such values reach arguments of any type and number of values,
    including nargs=-1, and can be mixed with options in any order, as in
    `-1 --verbose -2`.
R3. A token that is exactly the name of one of the command's own options,
    such as -1 when the command defines an option -1, is still that
    option.
R4. Tokens that are not numbers in the R1 sense, such as -1e3, -5x or
    -.5, are handled as before: an unknown option is still an error.
R5. The setting belongs to one command: a group's setting does not apply
    to its subcommands, which opt in through their own context settings.
R6. Without the setting nothing changes: -5 is still reported as an
    unknown option, short option groups such as -vv still work, and an
    option that takes a value still takes a following -5 as that value.

## Out of scope

Exponents and other number formats, tokens after `--` (they are already
arguments), options that may be given without a value, and showing the
setting in to_info_dict().
