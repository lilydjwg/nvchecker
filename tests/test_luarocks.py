# MIT licensed
# Copyright (c) 2026 lilydjwg <lilydjwg@gmail.com>, et al.

import pytest

from nvchecker.api import GetVersionError
from nvchecker_source import luarocks


class _FakeCache:
  def __init__(self, payload):
    self.payload = payload
    self.urls = []

  async def get_json(self, url):
    self.urls.append(url)
    return self.payload


@pytest.mark.asyncio
async def test_luarocks_default_manifest():
  cache = _FakeCache({
    'repository': {
      'lpeg': {
        '1.0.2-1': [{'arch': 'src'}],
        '1.1.0-1': [{'arch': 'rockspec'}],
      }
    }
  })
  results = await luarocks.get_version('lpeg', {'source': 'luarocks'}, cache=cache)
  assert cache.urls == ['https://luarocks.org/manifest.json']
  assert {r.version for r in results} == {'1.0.2-1', '1.1.0-1'}


@pytest.mark.asyncio
async def test_luarocks_lua_version_and_custom_server():
  cache = _FakeCache({
    'repository': {
      'luasocket': {
        '3.1.0-1': [{'arch': 'rockspec'}],
      }
    }
  })
  results = await luarocks.get_version(
    'lua-socket',
    {
      'source': 'luarocks',
      'luarocks': 'LuaSocket',
      'lua_version': '5.4',
      'server': 'https://luarocks.org/manifests/luarocks/',
    },
    cache=cache,
  )
  assert cache.urls == ['https://luarocks.org/manifests/luarocks/manifest-5.4.json']
  assert [r.version for r in results] == ['3.1.0-1']


@pytest.mark.asyncio
async def test_luarocks_missing_rock_raises():
  cache = _FakeCache({'repository': {}})
  with pytest.raises(GetVersionError, match='nonexistent'):
    await luarocks.get_version('nonexistent', {'source': 'luarocks'}, cache=cache)
