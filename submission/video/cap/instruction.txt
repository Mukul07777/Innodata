# Honour NO_COLOR and FORCE_COLOR

The repository in /app/click is the click library at version 8.5.1.

Click decides whether to print ANSI styles by checking whether the output
stream is a terminal. Users want the common environment variables to
override that check, as many command-line tools allow.

## Required behaviour

R1. If NO_COLOR is set to a non-empty value, click.echo() and click.secho()
    remove ANSI styles, even on a terminal.
R2. If FORCE_COLOR is set to a non-empty value, they keep ANSI styles,
    even when the output is not a terminal.
R3. If both are set to non-empty values, NO_COLOR wins.
R4. An empty value counts as unset.
R5. An explicit color=True or color=False passed to echo() or secho()
    always wins over both variables.
R6. With neither variable set, behaviour does not change.

## Out of scope

click.style() keeps returning styled text; only the decision to strip
styles at output time changes.
