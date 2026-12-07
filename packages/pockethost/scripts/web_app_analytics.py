"""Live counters and minute history for published web services. Docker counters and history stay on this host."""
import concurrent.futures
import contextlib
import json
import logging
import os
import pathlib
import re
import sqlite3
import sys
import threading
import time
import urllib.parse

LIVE_INTERVAL = 10
INTERVAL = 60
RETENTION = 7 * 86400
RANGES = {'1h': (3600, 60), '24h': (86400, 600), '7d': (RETENTION, 3600)}
ID = re.compile(r'[a-z0-9]{15}')
CID = re.compile(r'[a-f0-9]{64}')
COLUMNS = ('cpu', 'ram', 'rx', 'tx', 'pids')
STORE = 'application-performance.sqlite3'


def published_groups(publications, routes, inventory):
    """Match complete published generations by exact name and platform labels."""
    expected = {}
    for app, pub in publications.items():
        deployment = pub.get('deploymentId', '')
        if not ID.fullmatch(app) or not ID.fullmatch(deployment) or pub.get('state') != 'running':
            continue
        base = f'ph-web-{app}-{deployment}'
        names = {pub.get('container'), *(row.get('container') for row in pub.get('services', []))}
        if 1 <= len(names) <= 4 and all(isinstance(n, str) and re.fullmatch(base + '(?:-[a-z][a-z0-9-]{0,30})?', n) for n in names):
            expected[app] = (deployment, names)
    legacy = {(r.get('appId'), r.get('target')) for r in routes if r.get('active') and r.get('appId') not in publications}
    groups = {}
    for row in inventory:
        labels = row.get('Labels') or {}
        app = labels.get('pockethost.web.app', '')
        cid = row.get('Id', '')
        if not ID.fullmatch(app) or not CID.fullmatch(cid) or labels.get('pockethost.web') != 'true' or row.get('State') != 'running':
            continue
        for raw in row.get('Names', []):
            name = raw.lstrip('/')
            match = re.fullmatch(f'ph-web-{app}-([a-z0-9]{{15}})(?:-[a-z][a-z0-9-]{{0,30}})?', name)
            if not match or labels.get('pockethost.web.deployment', match[1]) != match[1]:
                continue
            if app in expected:
                deployment, names = expected[app]
                if deployment != match[1] or name not in names:
                    continue
            elif not any((app, 'http://127.0.0.1:' + str(p.get('PublicPort'))) in legacy
                         for p in row.get('Ports', []) if p.get('IP') == '127.0.0.1'):
                continue
            groups.setdefault(app, {})[name] = cid
    return {app: sorted(members.values()) for app, members in groups.items()
            if app not in expected or members.keys() == expected[app][1]}


def counter(value):
    return value if type(value) is int and value >= 0 else None


def snapshot(stats, sampled):
    memory = stats.get('memory_stats') or {}
    used = counter(memory.get('usage'))
    cache = counter((memory.get('stats') or {}).get('inactive_file')) or 0
    networks = stats.get('networks') or {}
    return {
        'time': sampled,
        'cpu': counter(((stats.get('cpu_stats') or {}).get('cpu_usage') or {}).get('total_usage')),
        'ram': None if used is None else used - cache if cache < used else used,
        'pids': counter((stats.get('pids_stats') or {}).get('current')),
        'network': {name: (counter(v.get('rx_bytes')), counter(v.get('tx_bytes'))) for name, v in networks.items()},
    }


def rates(current, previous):
    values = {**{k: current[k] for k in ('ram', 'pids')}, 'cpu': None, 'rx': None, 'tx': None}
    if not previous:
        return values
    elapsed = current['time'] - previous['time']
    if not 0 < elapsed <= INTERVAL * 2.5:
        return values
    if current['cpu'] is not None and previous['cpu'] is not None and current['cpu'] >= previous['cpu']:
        values['cpu'] = (current['cpu'] - previous['cpu']) / elapsed / 1e7
    net, old = current['network'], previous['network']
    if net and net.keys() == old.keys():
        for i, key in enumerate(('rx', 'tx')):
            if all(net[n][i] is not None and old[n][i] is not None and net[n][i] >= old[n][i] for n in net):
                values[key] = sum(net[n][i] - old[n][i] for n in net) / elapsed
    return values


def collect(engine, root):
    def groups(inventory):
        publications = json.loads((root / 'runtime-publications.json').read_text())
        routes = json.loads((root / 'routes.json').read_text()).get('routes', [])
        return published_groups(publications, routes, inventory)

    query = urllib.parse.urlencode({'filters': json.dumps({'label': ['pockethost.web=true']})})
    inventory = engine.request('GET', '/containers/json?' + query)
    apps = groups(inventory)

    def read(cid):
        try:
            stats = engine.request('GET', '/containers/' + cid + '/stats?stream=false&one-shot=true')
            if stats.get('id') == cid:
                return cid, snapshot(stats, time.monotonic())
        except (OSError, RuntimeError, ValueError):
            pass
        return cid, None

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        current = dict(pool.map(read, {cid for cids in apps.values() for cid in cids}))
    confirmed = groups(inventory)
    complete = {app: cids for app, cids in apps.items()
                if confirmed.get(app) == cids and all(current.get(cid) for cid in cids)}
    return complete, current


def measurements(apps, current, previous):
    rows = []
    for app, cids in apps.items():
        parts = [rates(current[cid], previous.get(cid)) for cid in cids]
        rows.append((app, *(sum(p[k] for p in parts) if all(p[k] is not None for p in parts) else None for k in COLUMNS)))
    return rows


def open_store(root):
    path = root / STORE
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o640)
    try:
        os.fchmod(fd, 0o640)
    finally:
        os.close(fd)
    db = sqlite3.connect(path)
    db.execute('CREATE TABLE IF NOT EXISTS samples (app TEXT, t INTEGER, cpu REAL, ram INTEGER, rx REAL, tx REAL, pids INTEGER, PRIMARY KEY(app,t)) WITHOUT ROWID')
    db.execute('CREATE INDEX IF NOT EXISTS samples_expiry ON samples(t)')
    return db


def append(db, rows, now):
    with db:
        db.execute('DELETE FROM samples WHERE t < ? OR t > ?', (now - RETENTION, now))
        db.executemany('INSERT OR REPLACE INTO samples(app,cpu,ram,rx,tx,pids,t) VALUES(?,?,?,?,?,?,?)',
                       [(*row, now) for row in rows])


def history(root, app, period, now):
    if not ID.fullmatch(app) or period not in RANGES:
        raise ValueError('Invalid history scope')
    duration, width = RANGES[period]
    result = {'start': now - duration, 'end': now, 'interval': width, 'retentionDays': 7, 'points': []}
    path = root / STORE
    if not path.exists():
        return result
    db = sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, timeout=2)
    try:
        db.row_factory = sqlite3.Row
        rows = db.execute('''SELECT MAX(t) AS at, AVG(cpu) AS cpu, MAX(cpu) AS cpuPeak,
                    AVG(ram) AS ram, MAX(ram) AS ramPeak, AVG(rx) AS rx, AVG(tx) AS tx, MAX(pids) AS pids
                    FROM samples WHERE app=? AND t BETWEEN ? AND ? GROUP BY t / ? ORDER BY t / ?''',
                          (app, now - duration, now, width, width))
        result['points'] = [dict(row) for row in rows]
        return result
    finally:
        db.close()


def overview(root, apps, period, now):
    if period not in RANGES or len(apps) > 4096 or not all(ID.fullmatch(app) for app in apps):
        raise ValueError('Invalid hosting overview scope')
    duration, width = RANGES[period]
    start = now - duration
    result = {'start': start, 'end': now, 'interval': width, 'retentionDays': 7, 'points': [], 'apps': []}
    path = root / STORE
    if not apps or not path.exists():
        return result

    # Every published app sampled in one collector pass shares a timestamp. Sum
    # those simultaneous readings before calculating averages or peaks per bin.
    scope = 'app IN (SELECT value FROM json_each(?))'
    totals = ', '.join(f'CASE WHEN COUNT({k}) = COUNT(*) THEN SUM({k}) END AS {k}' for k in COLUMNS)
    ids = json.dumps(apps)
    with contextlib.closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, timeout=2)) as db:
        db.row_factory = sqlite3.Row
        db.execute('BEGIN')
        rows = db.execute(f"""WITH totals AS (
                SELECT t, {totals}, COUNT(*) AS contributors FROM samples
                WHERE {scope} AND t BETWEEN ? AND ? GROUP BY t
            ) SELECT MAX(t) AS at, AVG(cpu) AS cpu, MAX(cpu) AS cpuPeak,
                AVG(ram) AS ram, MAX(ram) AS ramPeak, AVG(rx) AS rx, AVG(tx) AS tx, MAX(pids) AS pids,
                MIN(contributors) AS minApps, MAX(contributors) AS maxApps
            FROM totals GROUP BY t / ? ORDER BY t / ?""", (ids, start, now, width, width))
        result['points'] = [dict(row) for row in rows]
        if result['points']:
            last = result['points'][-1]['at']
            rows = db.execute(f'SELECT app AS id, cpu, ram FROM samples WHERE t = ? AND {scope}', (last, ids))
            result['apps'] = [dict(row) for row in rows]
    return result


def start_monitor(root, socket, atomic):
    from web_app_tasks import DockerTasks

    def loop():
        previous_live, previous_minute = {}, {}
        next_minute = 0
        engine = DockerTasks(socket)
        while True:
            started = time.monotonic()
            apps, current = {}, {}
            try:
                apps, current = collect(engine, root)
            except Exception:
                logging.warning('Web application performance sample unavailable')

            now = int(time.time())
            try:
                live = {row[0]: dict(zip(COLUMNS, row[1:]))
                        for row in measurements(apps, current, previous_live)}
                atomic(root / 'application-performance-live.json', {'at': now, 'apps': live})
            except Exception:
                logging.warning('Web application live readings unavailable')
            previous_live = current

            if started >= next_minute:
                try:
                    rows = measurements(apps, current, previous_minute)
                    with contextlib.closing(open_store(root)) as db:
                        append(db, rows, now)
                except Exception:
                    logging.warning('Web application history sample unavailable')
                previous_minute = current
                next_minute = started + INTERVAL
            time.sleep(max(1, LIVE_INTERVAL - (time.monotonic() - started)))

    thread = threading.Thread(target=loop, name='web-performance', daemon=True)
    thread.start()
    return thread


if __name__ == '__main__':
    root, scope, period = pathlib.Path(sys.argv[1]), sys.argv[2], sys.argv[3]
    now = int(time.time())
    result = overview(root, json.loads(sys.argv[4]), period, now) if scope == 'overview' else history(root, scope, period, now)
    print(json.dumps(result))
