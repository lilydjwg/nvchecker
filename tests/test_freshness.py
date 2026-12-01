from datetime import datetime, timedelta, timezone

from nvchecker import freshness
from nvchecker.util import RichResult


def test_age_requires_matching_result_and_configuration():
  now = datetime.now(timezone.utc)
  version = RichResult(version='1')
  config = {'source': 'cmd', 'cmd': 'echo 1'}
  item = freshness.record(version, config, now - timedelta(hours=4))
  assert freshness.age(item, version, config, now)[1] == 14400
  assert freshness.age(item, RichResult(version='2'), config, now) == (None, None)
  assert freshness.age(item, version, {**config, 'cmd': 'echo 2'}, now) == (None, None)


def test_invalid_and_future_timestamps_are_unknown():
  now = datetime.now(timezone.utc)
  version, config = RichResult(version='1'), {'source': 'cmd'}
  item = freshness.record(version, config, now + timedelta(days=1))
  assert freshness.age(item, version, config, now) == (None, None)
  for bad in (None, [], 'broken', '2020-01-01T00:00:00'):
    assert freshness.age({**item, 'checked_at': bad}, version, config, now) == (None, None)
