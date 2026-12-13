# MIT licensed
# Copyright (c) 2026 lilydjwg <lilydjwg@gmail.com>, et al.

import re
from xml.etree import ElementTree

from nvchecker.api import GetVersionError, RichResult, session


async def get_version(name, conf, *, cache, **kwargs):
  repo = conf.get('sourcehut', name)
  if not re.fullmatch(r'~[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', repo) or repo.split('/')[1] in ('.', '..'):
    raise GetVersionError('SourceHut Git repository must be specified as ~owner/repo')

  url = f'https://git.sr.ht/{repo}/refs/rss.xml'
  body = await cache.get(url, _fetch)
  try:
    feed = ElementTree.fromstring(body)
  except ElementTree.ParseError as exc:
    raise GetVersionError('invalid SourceHut tag feed') from exc

  tags = [node.text.strip() for node in feed.findall('./channel/item/title') if node.text and node.text.strip()]
  if feed.tag != 'rss' or not tags:
    raise GetVersionError('no tags found in SourceHut tag feed')
  return [RichResult(version=tag, gitref=f'refs/tags/{tag}') for tag in tags]


async def _fetch(url):
  return (await session.get(url)).body
