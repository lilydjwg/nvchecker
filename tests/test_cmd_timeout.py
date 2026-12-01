import asyncio
import os
import shlex
import subprocess
import sys

import pytest

from nvchecker.api import GetVersionError
from nvchecker_source.cmd import run_cmd

pytestmark = pytest.mark.asyncio


def _python_command(code: str) -> str:
  args = [sys.executable, '-c', code]
  if os.name == 'nt':
    return subprocess.list2cmdline(args)
  return shlex.join(args)


async def test_fast_command_still_returns_output():
  command = _python_command("print('result')")
  assert await run_cmd('fixture', command, timeout=2) == 'result'


async def test_timeout_when_asyncio_timeout_is_unavailable(monkeypatch):
  monkeypatch.delattr(asyncio, 'timeout', raising=False)
  command = _python_command("import time; time.sleep(0.3); print('late')")
  with pytest.raises(GetVersionError, match='command timed out'):
    await asyncio.wait_for(run_cmd('fixture', command, timeout=0.05), timeout=5)


@pytest.mark.skipif(os.name != 'posix', reason='process-group cleanup is POSIX-specific')
async def test_timeout_stops_shell_and_child_process(tmp_path):
  marker = tmp_path / 'child-finished'
  child = 'sleep 0.5; printf leaked > ' + shlex.quote(str(marker))
  command = 'sh -c ' + shlex.quote(child) + ' & wait'
  with pytest.raises(GetVersionError, match='command timed out'):
    await asyncio.wait_for(run_cmd('fixture', command, timeout=0.05), timeout=2)
  await asyncio.sleep(0.7)
  assert not marker.exists()
