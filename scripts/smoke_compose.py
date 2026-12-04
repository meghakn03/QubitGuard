"""Exercise native or Compose deployment through the public app URL."""
import json
import os
import time
import urllib.request

BASE = 'http://127.0.0.1:' + os.getenv('QUBITGUARD_PORT', '8766')


def get(path):
    with urllib.request.urlopen(BASE + path, timeout=10) as response:
        return response.read()


assert b'root' in get('/')
assert json.loads(get('/api/health'))['status'] == 'ok'
request = urllib.request.Request(BASE + '/api/experiments',
    data=json.dumps({'name': 'Compose smoke check', 'distances': [3], 'physical_error_rates': [0.01], 'shots': 100}).encode(),
    headers={'Content-Type': 'application/json'})
with urllib.request.urlopen(request, timeout=10) as response:
    assert response.status == 202
    key = json.load(response)['id']
for _ in range(100):
    run = json.loads(get('/api/experiments/' + key))
    if run['status'] in ('completed', 'failed'):
        break
    time.sleep(0.1)
assert run['status'] == 'completed', run
assert b'logical_error_rate' in get(f'/api/experiments/{key}/export?format=csv')
assert json.loads(get(f'/api/experiments/{key}/export'))['result']['results']
print(f'Application smoke passed: dashboard, API, simulation, SQLite and exports ({key})')

# The same public entrypoint must expose the new calibration laboratory.
request = urllib.request.Request(BASE + '/api/calibration/runs',
    data=json.dumps({'name': 'Calibration smoke check', 'seeds': [11], 'steps': 8,
        'policies': ['none', 'periodic', 'adaptive', 'gp'], 'settings_per_experiment': 17}).encode(),
    headers={'Content-Type': 'application/json'})
with urllib.request.urlopen(request, timeout=10) as response:
    assert response.status == 202
    key = json.load(response)['id']
for _ in range(300):
    run = json.loads(get('/api/calibration/runs/' + key))
    if run['status'] in ('completed', 'failed'):
        break
    time.sleep(0.1)
assert run['status'] == 'completed', run
assert len(run['result']['summary']) == 4
assert all(r['metrics']['calibration_shots'] <= run['config']['shot_budget'] for r in run['result']['replicates'])
assert b'heldout_validation_error' in get(f'/api/calibration/runs/{key}/export?format=csv')
assert b'QubitGuard / Calibration benchmark' in get(f'/api/calibration/runs/{key}/export?format=html')
assert json.loads(get(f'/api/calibration/runs/{key}/export'))['provenance']['data_sha256']
print(f'Calibration smoke passed: four strategies, physical simulation, fits, SQLite and JSON/CSV/offline HTML ({key})')
