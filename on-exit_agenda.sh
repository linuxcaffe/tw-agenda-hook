#!/usr/bin/env bash
# agenda-edate: the edate of tasks no add or modify hook saw, such as the instances Taskwarrior 2.7 makes.
# The work is in on-add_zz-agenda.py. Shell, because it runs after every command: most change nothing, and
# are done here without starting Python.
hook="${BASH_SOURCE[0]%/*}/on-add_zz-agenda.py"
IFS= read -r first || [ -n "$first" ] || exit 0
[ -f "$hook" ] || exit 0
{ printf '%s\n' "$first"; cat; } | python3 "$hook" exit "$@"
exit 0          # an edate is never worth failing a command for
