"""Offline platform-selection regression tests for the container source."""
import pytest

import nvchecker_source.container as source

pytestmark = pytest.mark.asyncio


class Response:
  def __init__(self, data):
    self.data = data

  def json(self):
    return self.data


class Registry:
  def __init__(self, manifests, configs):
    self.manifests = manifests
    self.configs = configs
    self.urls = []

  async def get(self, url, **kwargs):
    self.urls.append(url)
    key = url.rsplit('/', 1)[-1]
    if key == 'test':
      return Response({'schemaVersion': 2, 'manifests': self.manifests})
    if '/manifests/' in url:
      return Response({'schemaVersion': 2, 'config': {'digest': key}})
    return Response(self.configs[key])


async def setup_registry(monkeypatch, manifests, configs):
  registry = Registry(manifests, configs)
  async def token(*args):
    return 'fixture'
  monkeypatch.setattr(source, 'get_auth_token', token)
  monkeypatch.setattr(source, 'session', registry)
  return registry


def manifest(digest, os, arch, variant=None):
  p = {'os': os, 'architecture': arch}
  if variant:
    p['variant'] = variant
  return {'digest': digest, 'platform': p}


def config(os, arch, created, variant=None):
  d = {'os': os, 'architecture': arch, 'created': created}
  if variant:
    d['variant'] = variant
  return d


async def test_platform_uses_amd64_even_when_arm_and_attestation_come_first(monkeypatch):
  r = await setup_registry(monkeypatch, [manifest('attestation', 'unknown', 'unknown'), manifest('arm', 'linux', 'arm64'), manifest('amd', 'linux', 'amd64')],
      {'amd': config('linux', 'amd64', 'amd-date'), 'arm': config('linux', 'arm64', 'arm-date')})
  result = await source.get_container_tag_update_time(('repo', 'test', 'host', None, 'linux/amd64'))
  assert result == 'amd-date'
  assert r.urls[1].endswith('/amd')


async def test_only_selected_platform_changes_the_result(monkeypatch):
  configs = {'amd': config('linux', 'amd64', 'amd-1'), 'arm': config('linux', 'arm64', 'arm-1')}
  await setup_registry(monkeypatch, [manifest('arm','linux','arm64'), manifest('amd','linux','amd64')], configs)
  info = ('repo', 'test', 'host', None, 'linux/amd64')
  assert await source.get_container_tag_update_time(info) == 'amd-1'
  configs['arm']['created'] = 'arm-2'
  assert await source.get_container_tag_update_time(info) == 'amd-1'
  configs['amd']['created'] = 'amd-2'
  assert await source.get_container_tag_update_time(info) == 'amd-2'


async def test_missing_or_ambiguous_platform_fails_closed(monkeypatch):
  await setup_registry(monkeypatch, [manifest('one','linux','arm','v6'), manifest('two','linux','arm','v7')], {})
  with pytest.raises(ValueError, match='matched 0 manifests'):
    await source.get_container_tag_update_time(('repo','test','host',None,'linux/amd64'))
  with pytest.raises(ValueError, match='matched 2 manifests'):
    await source.get_container_tag_update_time(('repo','test','host',None,'linux/arm'))


async def test_variant_is_selected_and_config_verified(monkeypatch):
  await setup_registry(monkeypatch, [manifest('v6','linux','arm','v6'), manifest('v7','linux','arm','v7')],
      {'v7': config('linux','arm','date','v7')})
  assert await source.get_container_tag_update_time(('repo','test','host',None,'linux/arm/v7')) == 'date'


async def test_invalid_platform_and_mismatched_config_fail(monkeypatch):
  await setup_registry(monkeypatch, [manifest('amd','linux','amd64')], {'amd': config('linux','arm64','date')})
  with pytest.raises(ValueError, match='e.g. linux/amd64 or linux/arm/v7'):
    await source.get_container_tag_update_time(('repo','test','host',None,'linux'))
  with pytest.raises(ValueError, match='image config does not match'):
    await source.get_container_tag_update_time(('repo','test','host',None,'linux/amd64'))


async def test_no_platform_preserves_first_manifest_behavior(monkeypatch):
  await setup_registry(monkeypatch, [manifest('arm','linux','arm64'), manifest('amd','linux','amd64')],
      {'arm': config('linux','arm64','arm-date')})
  assert await source.get_container_tag_update_time(('repo','test','host',None,None)) == 'arm-date'


async def test_schema1_rejects_unverifiable_platform(monkeypatch):
  class LegacyRegistry:
    async def get(self, url, **kwargs):
      return Response({'schemaVersion': 1, 'history': [{'v1Compatibility': '{"created":"date"}'}]})
  async def token(*args):
    return 'fixture'
  monkeypatch.setattr(source, 'get_auth_token', token)
  monkeypatch.setattr(source, 'session', LegacyRegistry())
  with pytest.raises(ValueError, match='cannot verify platform'):
    await source.get_container_tag_update_time(('repo','test','host',None,'linux/amd64'))
  assert await source.get_container_tag_update_time(('repo','test','host',None,None)) == 'date'


async def test_platform_is_part_of_cache_key():
  class Cache:
    def __init__(self):
      self.keys = []
    async def get(self, key, callback):
      self.keys.append(key)
      return None if isinstance(key, str) else 'date'
  cache = Cache()
  base = {'container': 'library/example:stable'}
  await source.get_version('test', {**base, 'platform': 'linux/amd64'}, cache=cache)
  await source.get_version('test', {**base, 'platform': 'linux/arm64'}, cache=cache)
  assert cache.keys[1] != cache.keys[3]
  assert cache.keys[1][-1] == 'linux/amd64'
  assert cache.keys[3][-1] == 'linux/arm64'


async def test_single_manifest_is_verified_against_image_config(monkeypatch):
  class SingleRegistry:
    async def get(self, url, **kwargs):
      if '/manifests/' in url:
        return Response({'schemaVersion': 2, 'config': {'digest': 'config'}})
      return Response(config('linux', 'amd64', 'date'))
  async def token(*args):
    return 'fixture'
  monkeypatch.setattr(source, 'get_auth_token', token)
  monkeypatch.setattr(source, 'session', SingleRegistry())
  assert await source.get_container_tag_update_time(('repo','test','host',None,'linux/amd64')) == 'date'
  with pytest.raises(ValueError, match='image config does not match'):
    await source.get_container_tag_update_time(('repo','test','host',None,'linux/arm64'))


async def test_get_version_applies_configured_platform(monkeypatch):
  registry = await setup_registry(
      monkeypatch,
      [manifest('arm', 'linux', 'arm64'), manifest('amd', 'linux', 'amd64')],
      {'arm': config('linux', 'arm64', 'arm-date'),
       'amd': config('linux', 'amd64', 'amd-date')},
  )

  class Cache:
    async def get(self, key, callback):
      if isinstance(key, str):
        return None
      return await callback(key)

  result = await source.get_version('test', {
      'container': 'library/example:test',
      'platform': 'linux/amd64',
  }, cache=Cache())

  assert result == 'amd-date'
  assert registry.urls[1].endswith('/amd')


@pytest.mark.parametrize(('alias', 'canonical'), [
    ('x86_64', 'amd64'),
    ('x86-64', 'amd64'),
    ('aarch64', 'arm64'),
    ('i386', '386'),
])
async def test_architecture_aliases_match_manifest_and_config(monkeypatch, alias, canonical):
  registry = await setup_registry(
      monkeypatch,
      [manifest('other', 'linux', 's390x'), manifest('target', 'linux', canonical)],
      {'target': config('linux', canonical, 'target-date')},
  )
  assert await source.get_container_tag_update_time(('repo', 'test', 'host', None, 'linux/' + alias)) == 'target-date'
  assert registry.urls[1].endswith('/target')

  await setup_registry(
      monkeypatch,
      [manifest('target', 'linux', alias)],
      {'target': config('linux', alias, 'target-date')},
  )
  assert await source.get_container_tag_update_time(('repo', 'test', 'host', None, 'linux/' + canonical)) == 'target-date'


async def test_aliases_do_not_hide_ambiguous_manifests(monkeypatch):
  await setup_registry(monkeypatch, [
      manifest('one', 'linux', 'amd64'),
      manifest('two', 'linux', 'x86_64'),
  ], {})
  with pytest.raises(ValueError, match='matched 2 manifests'):
    await source.get_container_tag_update_time(('repo', 'test', 'host', None, 'linux/amd64'))


async def test_alias_does_not_normalize_variants(monkeypatch):
  await setup_registry(monkeypatch, [manifest('arm', 'linux', 'arm64', 'v8')],
      {'arm': config('linux', 'arm64', 'arm-date', 'v8')})
  assert await source.get_container_tag_update_time(('repo', 'test', 'host', None, 'linux/aarch64/v8')) == 'arm-date'
  with pytest.raises(ValueError, match='matched 0 manifests'):
    await source.get_container_tag_update_time(('repo', 'test', 'host', None, 'linux/aarch64/v8.0'))
