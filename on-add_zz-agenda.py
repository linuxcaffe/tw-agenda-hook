#!/usr/bin/env python3
"""agenda-edate: keeps the edate (effective date) of every task, so that reports can sort by one date.

on-add_zz-agenda.py and on-modify_zz-agenda.py are the same file (a test compares them). on-exit_agenda.sh
runs it too, as `on-add_zz-agenda.py exit …`, for the tasks no add or modify hook saw: the instances
Taskwarrior 2.7 makes of a recurring task arrive with their template's edate.

zz-: it has to run after the hooks that change dates (time-defaults), and before zz-alarms.

https://github.com/linuxcaffe/tw-agenda-hook
"""
import os
import sys

if os.environ.get('TW_TIMING'):
    import atexit
    import time
    _t0 = time.perf_counter()
    atexit.register(lambda: print(f"[timing] {os.path.basename(__file__)}: {(time.perf_counter() - _t0) * 1000:.1f}ms",
                                  file=sys.stderr))

TRIGGER = 'edate_checkall'          # the tag `task check_edate` gives: work it out again


def edate(task):
    """The earlier of scheduled and due; without those, the earlier of wait and until; else None.
    tw-web's Agenda and Calendar go by the same rule (TW.edate). Dates are 20261229T140000Z: they sort as text."""
    for fields in (('scheduled', 'due'), ('wait', 'until')):
        dates = [task[f] for f in fields if task.get(f)]
        if dates:
            return min(dates)
    return None


def add_or_modify():
    lines = [line for line in sys.stdin.read().split('\n') if line.strip()]
    if not lines:
        return
    last = lines[-1].strip()
    # No date, no edate and no trigger tag: nothing to work out, so hand it back as it came, without json
    if last.startswith('{"') and TRIGGER not in last and not any(
            f'"{f}":' in last for f in ('scheduled', 'due', 'until', 'wait', 'edate')):
        print(last)
        return
    import json
    try:
        task = json.loads(last)
    except ValueError as e:
        print(f'[agenda-edate] JSON parse error: {e}', file=sys.stderr)
        print(last)
        return
    if not task:
        # Undo of an add: the new task is {}, and Taskwarrior wants the old one back, or it refuses
        print(lines[0].strip())
        return
    when = edate(task)
    if when:
        task['edate'] = when
    else:
        task.pop('edate', None)
    if TRIGGER in task.get('tags', []):
        task['tags'].remove(TRIGGER)
        if not task['tags']:
            del task['tags']
    print(json.dumps(task))


def at_exit(args):
    """Correct the edate of the open tasks this command changed. Each correction is a change of its own to
    `task undo`, so there is none unless the edate is wrong, and none after an undo."""
    if 'command:undo' in args:
        return
    import json
    wrong = {}
    for line in sys.stdin:
        try:
            task = json.loads(line)
        except ValueError:
            continue
        if str(task.get('edate', '')).isdigit():
            continue                # edate isn't defined (agenda.rc is off): task gives it as a number
        if task.get('status') in ('pending', 'waiting') and task.get('edate') != edate(task):
            wrong.setdefault(edate(task) or '', []).append(task['uuid'])
    if not wrong:
        return
    import subprocess
    env = dict(os.environ)
    for arg in args:                # the files this command used, whatever the environment says
        for word, name in (('rc:', 'TASKRC'), ('data:', 'TASKDATA')):
            if arg.startswith(word) and arg[len(word):]:
                env[name] = arg[len(word):]
    for when, uuids in wrong.items():
        # The type too: without agenda.rc, edate:… would be text for the description
        subprocess.run(['task', 'rc.hooks=off', 'rc.confirmation=off', 'rc.bulk=0', 'rc.verbose=nothing', 'rc.gc=off',
                        'rc.recurrence=no', 'rc.context=none', 'rc.uda.edate.type=date', *uuids, 'modify', f'edate:{when}'],
                       env=env, stdin=subprocess.DEVNULL, capture_output=True)


if __name__ == '__main__':
    if sys.argv[1:2] == ['exit']:
        at_exit(sys.argv[2:])
    else:
        add_or_modify()
