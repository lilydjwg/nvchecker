"""Optional check timestamps, kept outside the backwards-compatible version file."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

from . import core


def fingerprint(value):
  content = json.dumps(value, sort_keys=True, separators=(',', ':'),
                       ensure_ascii=False, default=str).encode('utf-8')
  return hashlib.sha256(content).hexdigest()


def result_fingerprint(result):
  return fingerprint(core._rich_result_to_dict(result))


def read(path):
  try:
    with path.open(encoding='utf-8') as f:
      data = json.load(f)
  except FileNotFoundError:
    return {}
  if not isinstance(data, dict) or data.get('version') != 1 or not isinstance(data.get('entries'), dict):
    raise ValueError('invalid freshness metadata')
  return data['entries']


def record(result, config, checked_at):
  return {'checked_at': checked_at.isoformat().replace('+00:00', 'Z'),
          'result_sha256': result_fingerprint(result), 'config_sha256': fingerprint(config)}


def age(recorded, result, config, now):
  """Return the stored timestamp and elapsed seconds, or unknown for untrusted metadata."""
  if not isinstance(recorded, dict):
    return None, None
  if (recorded.get('result_sha256') != result_fingerprint(result)
      or recorded.get('config_sha256') != fingerprint(config)):
    return None, None
  try:
    timestamp = recorded['checked_at']
    if not isinstance(timestamp, str):
      return None, None
    checked = datetime.fromisoformat(timestamp.replace('Z', '+00:00'))
    if checked.tzinfo is None:
      return None, None
    seconds = (now - checked).total_seconds()
    if seconds < 0:
      return None, None
    return recorded['checked_at'], int(seconds)
  except (KeyError, TypeError, ValueError, OverflowError):
    return None, None


def write(path: Path, entries):
  core.safe_overwrite(path, json.dumps({'version': 1, 'entries': entries},
                                      sort_keys=True, indent=2) + '\n', encoding='utf-8')
