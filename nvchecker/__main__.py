#!/usr/bin/env python3
# MIT licensed
# Copyright (c) 2013-2024 lilydjwg <lilydjwg@gmail.com>, et al.

from __future__ import annotations

import sys
import argparse
import asyncio
from datetime import datetime, timezone
import json
from typing import Coroutine, Dict, Tuple
from pathlib import Path

import structlog

from . import core, freshness
from .util import ResultData, RawResult, KeyManager, EntryWaiter
from .ctxvars import proxy as ctx_proxy

logger = structlog.get_logger(logger_name=__name__)

def main() -> None:
  parser = argparse.ArgumentParser(description='New version checker for software')
  parser.add_argument('-k', '--keyfile',
                      metavar='FILE', type=str,
                      help='use specified keyfile (override the one in configuration file)')
  parser.add_argument('-t', '--tries', default=1, type=int, metavar='N',
                      help='try N times when network errors occur')
  parser.add_argument('--failures', action='store_true',
                      help='exit with code 3 if failures / errors happen during checking')
  parser.add_argument('--keep-failed', action='store_true',
                      help='retain previous newver results for failed entries (may be stale)')
  parser.add_argument('-e', '--entry', type=str,
                      help='only execute on specified entry (useful for debugging)')
  core.add_common_arguments(parser)
  args = parser.parse_args()
  if core.process_common_arguments(args):
    return

  try:
    entries, options = core.load_file(
      args.file, use_keymanager=not bool(args.keyfile))

    if args.entry:
      if args.entry not in entries:
        sys.exit('Specified entry not found in config')
      entries = {args.entry: entries[args.entry]}

    if args.keyfile:
      keymanager = KeyManager(Path(args.keyfile))
    else:
      keymanager = options.keymanager
  except core.FileLoadError as e:
    sys.exit(str(e))

  if options.proxy is not None:
    ctx_proxy.set(options.proxy)

  task_sem = asyncio.Semaphore(options.max_concurrency)
  result_q: asyncio.Queue[RawResult] = asyncio.Queue()
  dispatcher = core.setup_httpclient(
    options.max_concurrency,
    options.httplib,
    options.http_timeout,
    options.resolver,
  )
  entry_waiter = EntryWaiter()
  try:
    futures = dispatcher.dispatch(
      entries, task_sem, result_q,
      keymanager, entry_waiter,
      args.tries,
      options.source_configs,
    )
  except ModuleNotFoundError as e:
    sys.exit(f'Error: {e}')

  if options.ver_files is not None:
    oldvers = core.read_verfile(options.ver_files[0])
  else:
    oldvers = {}
  check_times: Dict[str, datetime] = {}
  result_coro = core.process_result(oldvers, result_q, entry_waiter, verbose=bool(args.entry),
                                    check_times=check_times if args.keep_failed else None)
  runner_coro = core.run_tasks(futures)

  if sys.version_info >= (3, 10):
    # Python 3.10 has deprecated asyncio.get_event_loop
    results, has_failures = asyncio.run(run(result_coro, runner_coro))
  else:
    # Python < 3.10 will create an eventloop when asyncio.Queue is initialized
    results, has_failures = asyncio.get_event_loop().run_until_complete(run(result_coro, runner_coro))

  if options.ver_files is not None:
    newverf = options.ver_files[1]
    previous = core.read_verfile(newverf) if (args.entry or args.keep_failed) else {}
    if args.entry:
      # don't remove other entries when only one entry is specified on cmdline
      vers = previous.copy()
    elif args.keep_failed:
      vers = {name: result for name, result in previous.items()
              if name in entries and name not in results}
    else:
      vers = {}
    vers.update(results)

    if args.keep_failed:
      metadata_path = newverf.with_name(newverf.name + '.freshness.json')
      if metadata_path.resolve() in (options.ver_files[0].resolve(), newverf.resolve(), Path(args.file).resolve()):
        sys.exit('Freshness metadata path conflicts with an input file')
      try:
        metadata = freshness.read(metadata_path)
      except (OSError, ValueError, json.JSONDecodeError) as e:
        logger.warning('freshness metadata unavailable', error=type(e).__name__)
        metadata = {}
      now = datetime.now(timezone.utc)
      for name in entries:
        source = entries[name]['source']
        config = {'entry': entries[name], 'source_options': options.source_configs.get(source, {})}
        if name in results:
          metadata[name] = freshness.record(results[name], config, check_times[name])
        elif name in previous and name in vers:
          timestamp, seconds = freshness.age(metadata.get(name), previous[name], config, now)
          logger.warning('retained previous result after failure; it may be stale', name=name,
                         checked_at=timestamp, age_seconds=seconds)
          if timestamp is None:
            metadata.pop(name, None)
      metadata = {name: value for name, value in metadata.items() if name in vers}
    core.write_verfile(newverf, vers)
    if args.keep_failed:
      freshness.write(metadata_path, metadata)

  if args.failures and has_failures:
    sys.exit(3)

async def run(
  result_coro: Coroutine[None, None, Tuple[ResultData, bool]],
  runner_coro: Coroutine[None, None, None],
) -> Tuple[ResultData, bool]:
  result_fu = asyncio.create_task(result_coro)
  runner_fu = asyncio.create_task(runner_coro)
  await runner_fu
  result_fu.cancel()
  return await result_fu

if __name__ == '__main__':
  main()
