import pytest

import nvchecker_source.container as source

pytestmark = pytest.mark.asyncio


class Reply:
  def __init__(self, value):
    self.value = value

  def json(self):
    return self.value


class Registry:
  def __init__(self, entries, objects):
    self.entries, self.objects, self.requested = entries, objects, []

  async def get(self, url, **kwargs):
    name = url.rsplit('/', 1)[-1]
    self.requested.append(name)
    if name == 'test':
      return Reply({'schemaVersion': 2, 'manifests': self.entries})
    return Reply(self.objects[name])


async def setup(monkeypatch, entries, objects):
  registry = Registry(entries, objects)
  async def token(*args):
    return 'fixture'
  monkeypatch.setattr(source, 'session', registry)
  monkeypatch.setattr(source, 'get_auth_token', token)
  return registry


async def test_annotated_attestation_before_image_is_skipped(monkeypatch):
  entries = [{'digest': 'att', 'annotations': {'vnd.docker.reference.type': 'attestation-manifest'}},
             {'digest': 'image', 'platform': {'os': 'linux', 'architecture': 'amd64'}}]
  registry = await setup(monkeypatch, entries, {'image': {'schemaVersion': 2, 'config': {'digest': 'cfg'}},
                                                'cfg': {'created': 'image-date'}})
  assert await source.get_container_tag_update_time(('repo', 'test', 'host', None, None)) == 'image-date'
  assert registry.requested == ['test', 'image', 'cfg']


async def test_unannotated_oci_artifact_before_image_is_skipped(monkeypatch):
  registry = await setup(monkeypatch, [{'digest': 'artifact'}, {'digest': 'image'}], {
    'artifact': {'schemaVersion': 2, 'mediaType': 'application/vnd.oci.artifact.manifest.v1+json'},
    'image': {'schemaVersion': 2, 'config': {'digest': 'cfg'}}, 'cfg': {'created': 'image-date'}})
  assert await source.get_container_tag_update_time(('repo', 'test', 'host', None, None)) == 'image-date'
  assert registry.requested == ['test', 'artifact', 'image', 'cfg']


async def test_only_attestations_fail_explicitly(monkeypatch):
  await setup(monkeypatch, [{'digest': 'att', 'annotations': {'vnd.docker.reference.type': 'attestation-manifest'}}], {})
  with pytest.raises(ValueError, match='no image manifests'):
    await source.get_container_tag_update_time(('repo', 'test', 'host', None, None))


@pytest.mark.parametrize(('platform', 'expected', 'chosen'), [
  (None, 'arm-date', 'arm'),
  ('linux/amd64', 'amd-date', 'amd'),
  ('linux/arm64', 'arm-date', 'arm'),
])
async def test_same_index_with_and_without_platform(monkeypatch, platform, expected, chosen):
  entries = [
    {'digest': 'att', 'platform': {'os': 'unknown', 'architecture': 'unknown'},
     'annotations': {'vnd.docker.reference.type': 'attestation-manifest'}},
    {'digest': 'arm', 'platform': {'os': 'linux', 'architecture': 'arm64'}},
    {'digest': 'amd', 'platform': {'os': 'linux', 'architecture': 'amd64'}},
  ]
  registry = await setup(monkeypatch, entries, {
    'arm': {'schemaVersion': 2, 'config': {'digest': 'arm-cfg'}},
    'amd': {'schemaVersion': 2, 'config': {'digest': 'amd-cfg'}},
    'arm-cfg': {'os': 'linux', 'architecture': 'arm64', 'created': 'arm-date'},
    'amd-cfg': {'os': 'linux', 'architecture': 'amd64', 'created': 'amd-date'},
  })
  assert await source.get_container_tag_update_time(('repo', 'test', 'host', None, platform)) == expected
  assert registry.requested == ['test', chosen, chosen + '-cfg']


async def test_artifact_type_before_image_is_skipped(monkeypatch):
  registry = await setup(monkeypatch, [{'digest': 'artifact'}, {'digest': 'image'}], {
    'artifact': {'schemaVersion': 2, 'artifactType': 'application/example'},
    'image': {'schemaVersion': 2, 'config': {'digest': 'cfg'}},
    'cfg': {'created': 'image-date'},
  })
  assert await source.get_container_tag_update_time(('repo', 'test', 'host', None, None)) == 'image-date'
  assert registry.requested == ['test', 'artifact', 'image', 'cfg']


async def test_index_with_only_oci_artifacts_fails_explicitly(monkeypatch):
  await setup(monkeypatch, [{'digest': 'artifact'}], {
    'artifact': {'schemaVersion': 2, 'artifactType': 'application/example'},
  })
  with pytest.raises(ValueError, match='no image manifests'):
    await source.get_container_tag_update_time(('repo', 'test', 'host', None, None))


async def test_empty_index_reports_no_image_or_platform_match(monkeypatch):
  await setup(monkeypatch, [], {})
  with pytest.raises(ValueError, match='no image manifests'):
    await source.get_container_tag_update_time(('repo', 'test', 'host', None, None))
  with pytest.raises(ValueError, match='matched 0 manifests'):
    await source.get_container_tag_update_time(('repo', 'test', 'host', None, 'linux/amd64'))


@pytest.mark.parametrize('attestation_first', [True, False])
async def test_platform_skips_annotated_attestation_with_same_platform(monkeypatch, attestation_first):
  platform = {'os': 'linux', 'architecture': 'amd64'}
  att = {'digest': 'att', 'platform': platform,
         'annotations': {'vnd.docker.reference.type': 'attestation-manifest'}}
  image = {'digest': 'image', 'platform': platform}
  entries = [att, image] if attestation_first else [image, att]
  registry = await setup(monkeypatch, entries, {
    'image': {'schemaVersion': 2, 'config': {'digest': 'cfg'}},
    'cfg': {'os': 'linux', 'architecture': 'amd64', 'created': 'image-date'},
  })
  assert await source.get_container_tag_update_time(('repo', 'test', 'host', None, 'linux/amd64')) == 'image-date'
  assert registry.requested == ['test', 'image', 'cfg']


@pytest.mark.parametrize('artifact', [
  {'schemaVersion': 2, 'artifactType': 'application/example'},
  {'schemaVersion': 2, 'mediaType': 'application/vnd.oci.artifact.manifest.v1+json'},
])
async def test_platform_skips_artifact_manifest_with_same_platform(monkeypatch, artifact):
  platform = {'os': 'linux', 'architecture': 'amd64'}
  registry = await setup(monkeypatch, [
    {'digest': 'artifact', 'platform': platform}, {'digest': 'image', 'platform': platform},
  ], {
    'artifact': artifact,
    'image': {'schemaVersion': 2, 'config': {'digest': 'cfg'}},
    'cfg': {'os': 'linux', 'architecture': 'amd64', 'created': 'image-date'},
  })
  assert await source.get_container_tag_update_time(('repo', 'test', 'host', None, 'linux/amd64')) == 'image-date'
  assert registry.requested == ['test', 'artifact', 'image', 'cfg']


async def test_platform_with_only_attestations_has_no_match(monkeypatch):
  platform = {'os': 'linux', 'architecture': 'amd64'}
  registry = await setup(monkeypatch, [
    {'digest': 'att', 'platform': platform,
     'annotations': {'vnd.docker.reference.type': 'attestation-manifest'}},
    {'digest': 'artifact', 'platform': platform},
  ], {'artifact': {'schemaVersion': 2, 'artifactType': 'application/example'}})
  with pytest.raises(ValueError, match='matched 0 manifests'):
    await source.get_container_tag_update_time(('repo', 'test', 'host', None, 'linux/amd64'))
  assert registry.requested == ['test', 'artifact']
