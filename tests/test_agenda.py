"""The agenda hook with a real `task` (2.6 or later), in a throwaway folder: python3 -m pytest tests/"""
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent


HOOKS = ('on-add_zz-agenda.py', 'on-modify_zz-agenda.py', 'on-exit_agenda.sh')


@pytest.fixture
def task(tmp_path):
    hooks = tmp_path / 'hooks'
    hooks.mkdir()
    for name in HOOKS:
        shutil.copy(REPO / name, hooks / name)
    # A hook that comes after it, and does what the hook API says: it returns the new task
    echo = hooks / 'on-modify_zz-echo.sh'
    echo.write_text('#!/bin/sh\nread -r old; read -r new; printf "%s\\n" "$new"\n')
    echo.chmod(0o755)
    rc = tmp_path / 'taskrc'
    rc.write_text(f'data.location={tmp_path}\nhooks.location={hooks}\nconfirmation=no\n'
                  'uda.edate.type=date\nuda.edate.label=edate\n')
    env = {**os.environ, 'TASKRC': str(rc), 'TASKDATA': str(tmp_path), 'HOME': str(tmp_path)}

    def run(*args):
        return subprocess.run(['task', *args], env=env, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    run.export = lambda: json.loads(run('rc.hooks=off', 'export').stdout)
    return run


def test_edate_is_the_earliest_date(task):
    task('add', 'rent', 'due:2030-01-31', 'scheduled:2030-01-20')
    t, = task.export()
    assert t['edate'] == t['scheduled']
    task('1', 'modify', 'scheduled:')
    t, = task.export()
    assert t['edate'] == t['due']
    task('1', 'modify', 'due:')
    assert 'edate' not in task.export()[0]


def test_undo_of_an_add(task):
    task('add', 'rent', 'due:2030-01-31')
    r = task('undo')
    assert r.returncode == 0, r.stdout + r.stderr
    assert task.export() == []


def test_undo_of_a_modify(task):
    task('add', 'rent', 'due:2030-01-31')
    before = task.export()
    task('1', 'modify', 'due:2030-03-01')
    assert task('undo').returncode == 0
    assert task.export()[0]['edate'] == before[0]['edate']


def test_check_edate_works_them_all_out_again(task, tmp_path):
    alias = next(l for l in (REPO / 'agenda.rc').read_text().splitlines() if l.startswith('alias.check_edate='))
    with (tmp_path / 'taskrc').open('a') as f:
        f.write(f'bulk=0\n{alias}\n')
    task('rc.hooks=off', 'add', 'none', 'due:2030-01-31')
    task('rc.hooks=off', 'add', 'stale', 'due:2030-01-31', 'edate:2020-01-01')
    task('rc.hooks=off', 'add', 'left', 'edate:2020-01-01')
    task('rc.hooks=off', 'add', 'dateless')
    task('check_edate')
    got = {t['description']: t for t in task.export()}
    assert got['none']['edate'] == got['none']['due'] and got['stale']['edate'] == got['stale']['due']
    assert 'edate' not in got['left'] and 'edate' not in got['dateless']
    assert not any(t.get('tags') for t in got.values())


def test_the_two_hooks_are_one_file():
    assert (REPO / HOOKS[0]).read_bytes() == (REPO / HOOKS[1]).read_bytes()


@pytest.mark.parametrize('dates,field', [
    (['scheduled:2030-01-20', 'due:2030-01-31', 'wait:2030-01-10'], 'scheduled'), (['due:2030-01-31', 'wait:2030-01-10'], 'due'),
    (['wait:2030-01-10', 'until:2030-02-10'], 'wait'), (['until:2030-02-10'], 'until')])
def test_the_rule(task, dates, field):
    task('add', 'x', *dates)
    t, = task.export()
    assert t['edate'] == t[field]


def test_dates_another_hook_changes(task, tmp_path):
    """time-defaults gives a bare date its time of day: ours runs after it."""
    hook = tmp_path / 'hooks' / 'on-add_time-defaults.py'
    hook.write_text("#!/usr/bin/env python3\nimport json, sys\nt = json.loads(sys.stdin.readline())\n"
                    "t['due'] = '20300131T210000Z'\nprint(json.dumps(t))\n")
    hook.chmod(0o755)
    task('add', 'x', 'due:2030-01-31')
    t, = task.export()
    assert t['edate'] == t['due'] == '20300131T210000Z'
    assert (tmp_path / 'undo.data').read_text().count('time ') == 1       # no correction at exit


builtin = pytest.mark.skipif(not subprocess.run(['task', '--version'], capture_output=True, text=True).stdout.startswith('2.7'),
                             reason="Taskwarrior's own recurrence is new in 2.7")


@builtin
def test_new_instances(task):
    def instances():
        return {t['rindex']: t for t in task.export() if t['status'] in ('pending', 'waiting')}
    task('add', 'rent', 'due:2030-01-31', 'wait:due-5d', 'r:weekly')
    assert instances()['1']['edate'] == instances()['1']['due']
    task('rent', 'done')
    new = instances()['2']
    assert new['edate'] == new['due'] != instances().get('1', {}).get('due')
    task('undo')                                    # the correction, which isn't made again
    assert instances()['2']['edate'] != new['edate']
    task('undo')
    assert list(instances()) == ['1']


def test_exit_uses_the_commands_own_files_and_leaves_descriptions_alone(task, tmp_path):
    """Without agenda.rc there is no edate: nothing may end up in a description."""
    rc = tmp_path / 'taskrc'
    task('rc.hooks=off', 'add', 'x', 'due:2030-01-31')
    line = json.dumps(task.export()[0])
    rc.write_text(rc.read_text().replace('uda.edate.type=date', ''))
    env = {**os.environ, 'TASKRC': '/dev/null', 'TASKDATA': str(tmp_path / 'nowhere'), 'HOME': str(tmp_path)}
    hook = tmp_path / 'hooks' / 'on-exit_agenda.sh'
    r = subprocess.run([hook, 'api:2', 'command:add', f'rc:{rc}', f'data:{tmp_path}'], input=line, env=env, capture_output=True, text=True)
    t, = json.loads(task('rc.hooks=off', 'rc.uda.edate.type=date', 'export').stdout)
    assert (r.returncode, r.stdout) == (0, '') and t['description'] == 'x' and t['edate'] == t['due']
    before = (tmp_path / 'undo.data').read_bytes()
    subprocess.run([hook, 'api:2', f'rc:{rc}', f'data:{tmp_path}'], input=json.dumps(task.export()[0]), env=env, text=True)
    assert (tmp_path / 'undo.data').read_bytes() == before          # not again and again
