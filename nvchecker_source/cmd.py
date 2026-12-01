# MIT licensed
# Copyright (c) 2013-2020,2025 lilydjwg <lilydjwg@gmail.com>, et al.

import asyncio
import os
import signal
from functools import partial
from typing import Optional

import structlog

from nvchecker.api import (
  GetVersionError, Entry, AsyncCache, KeyManager,
)

async def run_cmd(name: str, cmd: str, timeout: float = 60) -> str:
  logger = structlog.get_logger(
    logger_name = __name__,
    name = name,
    cmd = cmd,
    timeout = timeout,
  )

  logger.debug('running cmd')
  p = await asyncio.create_subprocess_shell(
    cmd,
    stdout=asyncio.subprocess.PIPE,
    stderr=asyncio.subprocess.PIPE,
    start_new_session=(os.name == 'posix'),
  )

  try:
    output, error = await asyncio.wait_for(p.communicate(), timeout)
  except asyncio.TimeoutError:
    try:
      if os.name == 'posix':
        os.killpg(p.pid, signal.SIGKILL)
      else:
        p.kill()
    except ProcessLookupError:
      pass
    await p.wait()
    raise GetVersionError('command timed out', cmd=cmd)
  output_s = output.strip().decode('latin1')
  error_s = error.strip().decode(errors='replace')

  if p.returncode != 0:
    raise GetVersionError(
      'command exited with error',
      cmd=cmd, error=error_s,
      returncode=p.returncode)
  elif not output_s:
    raise GetVersionError(
      'command exited without output',
      cmd=cmd, error=error_s,
      returncode=p.returncode)
  else:
    return output_s

async def get_version(
  name: str, conf: Entry, *,
  cache: AsyncCache,
  keymanager: Optional[KeyManager] = None,
) -> list[str]:
  cmd = conf['cmd']
  output = await cache.get(cmd, partial(run_cmd, name))
  return [l for line in output.splitlines() if (l := line.strip())]
