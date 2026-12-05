# Split one option value on a separator

The repository in /app/click is the click library at version 8.5.1.

Options cannot take a variable number of values (nargs=-1 is refused for
options), so users who want `--tags a,b,c` split the string themselves in
every command. They ask for click to do it: name a separator, and the
option gives the command a tuple of converted pieces.

## Public interface

- `click.Option(..., separator=None)` and `@click.option(..., separator=",")`:
  a new keyword argument, a string. When it is set, the command always
  receives a tuple for that option.
- `option.separator`: the value given, or None.

## Required behaviour

R1. An option declared with separator="," splits the value it receives on
    that string: `--tags a,b,c` gives the command ("a", "b", "c").
R2. Each piece is converted with the option's type, so type=int gives
    (1, 2, 3); a piece that does not convert is a usage error (exit code
    2), like any bad value.
R3. Empty pieces are dropped and pieces are not stripped: `a,,b,` gives
    ("a", "b"), and `a, b` gives ("a", " b").
R4. With multiple=True, every use is split and the pieces are joined into
    one flat tuple in command-line order: `--tags a,b --tags c` gives
    ("a", "b", "c").
R5. When the option is not on the command line, a string default and a
    value from the option's environment variable are split the same way,
    and a list or tuple default is used piece by piece. With no value at
    all (no default, or default=None) the command receives (), and a
    required option counts as missing.
R6. In --help the option's metavar is its usual metavar followed by the
    separator and "...", such as `--tags TEXT,...` or `--ids INTEGER,...`.
    An explicit metavar= is shown unchanged.
R7. Declaring separator together with is_flag=True, count=True or a nargs
    other than 1, or with an empty separator, raises TypeError when the
    option is created.
R8. Options without a separator behave exactly as before.

## Out of scope

Prompting for a separated option, escaping the separator, shell
completion, splitting an environment variable of a multiple=True option,
and showing the separator in to_info_dict().
