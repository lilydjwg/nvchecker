# MIT licensed
# Copyright (c) 2026 lilydjwg <lilydjwg@gmail.com>, et al.

import pytest

from nvchecker.api import GetVersionError
from nvchecker_source import sourcehut


class FakeCache:
  def __init__(self, body):
    self.body = body
    self.urls = []

  async def get(self, url, _fetch):
    self.urls.append(url)
    return self.body


@pytest.mark.asyncio
async def test_sourcehut_reads_git_tag_feed():
  cache = FakeCache(b"""
    <rss version="2.0"><channel><title>Repository tags</title>
      <item><title>v1.2.0</title></item>
      <item><title>v1.10.0</title></item>
    </channel></rss>
  """.strip())
  results = await sourcehut.get_version('package', {'sourcehut': '~owner/repo'}, cache=cache)
  assert cache.urls == ['https://git.sr.ht/~owner/repo/refs/rss.xml']
  assert [(r.version, r.gitref) for r in results] == [('v1.2.0', 'refs/tags/v1.2.0'), ('v1.10.0', 'refs/tags/v1.10.0')]


@pytest.mark.asyncio
async def test_sourcehut_rejects_non_git_repo_identifier():
  cache = FakeCache(b'')
  with pytest.raises(GetVersionError, match='~owner/repo'):
    await sourcehut.get_version('package', {'sourcehut': 'https://hg.sr.ht/~owner/repo'}, cache=cache)
  assert not cache.urls


@pytest.mark.asyncio
@pytest.mark.parametrize('body', [b'<html>not a feed</html>', b'<rss', b'<rss><channel/></rss>'])
async def test_sourcehut_reports_missing_or_invalid_tag_feed(body):
  with pytest.raises(GetVersionError, match='tag feed'):
    await sourcehut.get_version('~owner/repo', {}, cache=FakeCache(body))


@pytest.mark.asyncio
async def test_sourcehut_version_selection_uses_list_options(get_result, monkeypatch):
  async def fetch(url):
    assert url == 'https://git.sr.ht/~owner/repo/refs/rss.xml'
    return b"""
      <rss><channel>
        <item><title>v1.9</title></item>
        <item><title>v2.0-rc1</title></item>
        <item><title>v1.10</title></item>
      </channel></rss>
    """.strip()

  monkeypatch.setattr(sourcehut, '_fetch', fetch)
  config = {'source': 'sourcehut', 'prefix': 'v', 'exclude_regex': '.*-rc.*'}
  result = await get_result('~owner/repo', config)
  assert result.version == '1.10'
  assert result.gitref == 'refs/tags/v1.10'
