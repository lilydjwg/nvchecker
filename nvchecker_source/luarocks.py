# MIT licensed
# Copyright (c) 2026 lilydjwg <lilydjwg@gmail.com>, et al.

from nvchecker.api import GetVersionError, RichResult

DEFAULT_SERVER = 'https://luarocks.org'


async def get_version(name, conf, *, cache, **kwargs):
  rock = conf.get('luarocks') or name
  server = conf.get('server', DEFAULT_SERVER).rstrip('/')
  lua_version = conf.get('lua_version')
  manifest = f'manifest-{lua_version}.json' if lua_version else 'manifest.json'
  url = f'{server}/{manifest}'

  data = await cache.get_json(url)
  repository = data.get('repository')
  if not isinstance(repository, dict):
    raise GetVersionError('Invalid LuaRocks manifest: missing repository mapping')

  versions = repository.get(rock)
  if versions is None:
    versions = repository.get(rock.lower())
  if not isinstance(versions, dict) or not versions:
    raise GetVersionError(f'Rock not found in LuaRocks manifest: {rock}')

  return [
    RichResult(
      version=version,
      url=f'{server}/modules/{rock}' if server == DEFAULT_SERVER else None,
    )
    for version in versions
  ]
