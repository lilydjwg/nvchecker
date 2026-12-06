# MIT licensed
# Copyright (c) 2022 lilydjwg <lilydjwg@gmail.com>, et al.

import sys
import tempfile
import subprocess

def test_simple_run():
  '''make sure the tool as a whole can run the simplest check'''
  with tempfile.NamedTemporaryFile(mode='w') as f:
    f.write('''\
[t]
source = "cmd"
cmd = "echo 1"
''')
    f.flush()
    subprocess.check_call([
      sys.executable, '-m', 'nvchecker',
      '-c', f.name,
    ])


def test_preserve_failed_entry_in_newver(tmp_path, monkeypatch):
  import json
  import os
  from nvchecker.__main__ import main as nvchecker_main

  if sys.platform == 'win32':
    monkeypatch.setattr(os, 'rename', os.replace)

  oldver = tmp_path / 'old.json'
  newver = tmp_path / 'new.json'
  oldver.write_text('{"version": 2, "data": {"ok": {"version": "1"}, "bad": {"version": "9"}}}\n')
  newver.write_text('{"version": 2, "data": {"ok": {"version": "1"}, "bad": {"version": "9"}, "removed": {"version": "3"}}}\n')
  cfg = tmp_path / 'nvchecker.toml'
  cfg.write_text(
    f'[__config__]\noldver = "{oldver.as_posix()}"\nnewver = "{newver.as_posix()}"\n\n'
    '[ok]\nsource = "cmd"\ncmd = "echo 2"\n\n'
    '[bad]\nsource = "cmd"\ncmd = "exit 1"\n'
  )
  monkeypatch.setattr(sys, 'argv', ['nvchecker', '-c', str(cfg)])
  nvchecker_main()
  default_data = json.loads(newver.read_text())['data']
  assert default_data['ok']['version'] == '2'
  assert 'bad' not in default_data
  assert 'removed' not in default_data

  newver.write_text('{"version": 2, "data": {"ok": {"version": "1"}, "bad": {"version": "9"}, "removed": {"version": "3"}}}\n')
  monkeypatch.setattr(sys, 'argv', ['nvchecker', '-c', str(cfg), '--keep-existing'])
  nvchecker_main()
  data = json.loads(newver.read_text())['data']
  assert data['ok']['version'] == '2'
  assert data['bad']['version'] == '9'
  assert 'removed' not in data

