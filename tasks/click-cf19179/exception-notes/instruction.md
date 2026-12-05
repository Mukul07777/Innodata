# Show exception notes in error output

The repository in /app/click is the click library at version 8.5.1.

Since Python 3.11 any exception can carry notes, added with add_note().
Python prints them under a traceback, but when a command raises a
ClickException, click prints only "Error: <message>" and the notes are
lost. Users want the notes shown with the error.

## Required behaviour

R1. When a ClickException, or an instance of any of its subclasses, has
    notes, show() prints each note on its own line directly after the
    "Error: ..." line, to the same stream as the message.
R2. Notes are printed in the order they were added.
R3. For a UsageError and its subclasses (such as BadParameter), the usage
    line and the "Try '... --help' for help." hint keep their place before
    the "Error: ..." line; the notes follow the "Error: ..." line.
R4. A note that spans several lines is printed as written, every line of
    it.
R5. A note that is not a string is printed as its repr(), as Python's own
    traceback does.
R6. Exceptions without notes print exactly as before, str() of an
    exception does not include its notes, and exit codes do not change.

## Out of scope

Exceptions that are not ClickException (click does not catch them), Abort
and Exit. Styling or indenting notes.
