import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone


def run_check(tmp_path, *flags):
    new = tmp_path / 'new.json'
    new.write_text(json.dumps({'version': 2, 'data': {
        'failed': {'version': '1', 'url': 'https://example.org/old'},
        'ok': {'version': '1'}, 'removed': {'version': '1'}}}))
    config = tmp_path / 'config.toml'
    config.write_text(f'''[__config__]
oldver = "{tmp_path / 'old.json'}"
newver = "{new}"
[failed]
source = "cmd"
cmd = "exit 1"
[ok]
source = "cmd"
cmd = "echo 2"
[first_failure]
source = "cmd"
cmd = "exit 1"
''')
    result = subprocess.run([sys.executable, '-m', 'nvchecker', '-c', str(config), *flags],
                            capture_output=True, text=True)
    return result, json.loads(new.read_text())['data']


def test_keep_failed_retains_only_configured_previous_results(tmp_path):
    result, data = run_check(tmp_path, '--keep-failed', '--failures')
    assert result.returncode == 3
    assert data['failed'] == {'version': '1', 'url': 'https://example.org/old'}
    assert data['ok']['version'] == '2'
    assert 'removed' not in data and 'first_failure' not in data
    assert 'retained previous result' in result.stdout + result.stderr


def test_default_drops_failed_entries(tmp_path):
    result, data = run_check(tmp_path)
    assert result.returncode == 0
    assert set(data) == {'ok'} and data['ok']['version'] == '2'


def test_age_survives_repeated_failures_and_resets_after_success(tmp_path):
    value = tmp_path / 'value'
    value.write_text('2\n')
    config = tmp_path / 'config.toml'
    config.write_text(f'''[__config__]
oldver = "{tmp_path / 'old.json'}"
newver = "{tmp_path / 'new.json'}"
[item]
source = "cmd"
cmd = "cat {value}"
''')
    args = [sys.executable, '-m', 'nvchecker', '-c', str(config), '--keep-failed', '--logger=json']
    def run():
        result = subprocess.run(args, capture_output=True, text=True, check=True)
        return [json.loads(line) for line in result.stdout.splitlines()]
    run()
    meta = tmp_path / 'new.json.freshness.json'
    data = json.loads(meta.read_text())
    old = (datetime.now(timezone.utc) - timedelta(days=5)).isoformat()
    data['entries']['item']['checked_at'] = old
    meta.write_text(json.dumps(data))
    value.unlink()
    for _ in range(2):
        warnings = [e for e in run() if e.get('event', '').startswith('retained previous result')]
        assert len(warnings) == 1 and warnings[0]['checked_at'] == old
        assert 5*86400 <= warnings[0]['age_seconds'] < 5*86400+60
        assert json.loads(meta.read_text())['entries']['item']['checked_at'] == old
    value.write_text('3\n')
    run()
    assert json.loads(meta.read_text())['entries']['item']['checked_at'] != old
    assert json.loads((tmp_path / 'new.json').read_text())['data']['item']['version'] == '3'


def test_legacy_result_age_is_unknown(tmp_path):
    result, data = run_check(tmp_path, '--keep-failed', '--logger=json')
    events = [json.loads(line) for line in result.stdout.splitlines()]
    warning = next(e for e in events if e.get('event', '').startswith('retained previous result'))
    assert warning['checked_at'] is None and warning['age_seconds'] is None
    assert data['failed']['version'] == '1'


def test_single_entry_failure_keeps_other_entries_and_reports_unknown_age(tmp_path):
    result, data = run_check(tmp_path, '--keep-failed', '--entry', 'failed', '--logger=json')
    events = [json.loads(line) for line in result.stdout.splitlines()]
    warning = next(e for e in events if e.get('event', '').startswith('retained previous result'))
    assert warning['name'] == 'failed' and warning['age_seconds'] is None
    assert set(data) == {'failed', 'ok', 'removed'}


def test_invalid_metadata_does_not_create_false_age(tmp_path):
    metadata = tmp_path / 'new.json.freshness.json'
    metadata.write_text('{broken')
    result, data = run_check(tmp_path, '--keep-failed', '--logger=json')
    events = [json.loads(line) for line in result.stdout.splitlines()]
    assert any(e.get('event') == 'freshness metadata unavailable' for e in events)
    warning = next(e for e in events if e.get('event', '').startswith('retained previous result'))
    assert warning['age_seconds'] is None and data['failed']['version'] == '1'


def test_metadata_symlink_must_not_overwrite_newver(tmp_path):
    new = tmp_path / 'new.json'
    new.write_text('{"item": "1"}')
    (tmp_path / 'new.json.freshness.json').symlink_to(new)
    config = tmp_path / 'config.toml'
    config.write_text(f'''[__config__]
oldver = "{tmp_path / 'old.json'}"
newver = "{new}"
[item]
source = "cmd"
cmd = "echo 2"
''')
    result = subprocess.run([sys.executable, '-m', 'nvchecker', '-c', str(config), '--keep-failed'],
                            capture_output=True, text=True)
    assert result.returncode != 0 and 'conflicts with an input file' in result.stderr
    assert json.loads(new.read_text()) == {'item': '1'}


def test_retained_result_remains_readable_by_nvtake(tmp_path):
    result, data = run_check(tmp_path, '--keep-failed')
    assert result.returncode == 0 and data['failed']['version'] == '1'
    config = tmp_path / 'config.toml'
    take = subprocess.run([sys.executable, '-c', 'from nvchecker.tools import take; take()',
                           '-c', str(config), '--all'], capture_output=True, text=True)
    assert take.returncode == 0
    old = json.loads((tmp_path / 'old.json').read_text())
    assert old['version'] == 2 and old['data']['failed']['version'] == '1'
    assert 'checked_at' not in old['data']['failed']
