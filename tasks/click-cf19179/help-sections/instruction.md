# Group options into help sections

The repository in /app/click is the click library at version 8.5.1.

Commands with many options print one long "Options:" list. argparse lets
programs group arguments under headings with add_argument_group(), and
click users have asked for the same: a way to list related options under a
heading of their own in --help.

## Public interface

- `click.Option(..., help_section=None)` and
  `@click.option(..., help_section="Network")`: a new keyword argument,
  the name of the heading the option is listed under.
- `option.help_section`: the value given, or None.

## Required behaviour

R1. An option's help_section is stored on it as given, and is None when
    not given.
R2. In --help, options without a section stay under the "Options:"
    heading as today. Each section follows as its own block, headed by its
    name and a colon (such as "Network:"), listing its options the way the
    Options block lists them.
R3. Sections appear in the order in which their first option is declared,
    and within a section options keep their declaration order.
R4. The --help option and every option without a section stay under
    "Options:". An option whose section is "Options" is listed there too,
    with no second "Options:" heading.
R5. Hidden options are not listed, and a section whose options are all
    hidden is not shown at all.
R6. For a group, the sections come after the Options block and before the
    Commands block.
R7. to_info_dict() of an option with a section has the key "help_section"
    with the section's name; for an option without one it is unchanged.
R8. Apart from where --help lists them, options behave exactly as before,
    and commands whose options have no section print help exactly as
    before.

## Out of scope

Sections for arguments, nested sections, section descriptions, and how
the columns of different blocks line up with each other.
