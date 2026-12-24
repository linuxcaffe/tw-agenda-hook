"""The agenda hook with a real `task` (2.6 or later), in a throwaway folder: python3 -m pytest tests/"""
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent


@pytest.fixture
def task(tmp_path):
    hooks = tmp_path / 'hooks'
    hooks.mkdir()
    for name in ('on-add_agenda.py', 'on-modify_agenda.py'):
        shutil.copy(REPO / name, hooks / name)
    # A hook that comes after it, and does what the hook API says: it returns the new task
    echo = hooks / 'on-modify_echo.sh'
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
