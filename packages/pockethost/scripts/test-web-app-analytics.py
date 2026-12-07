import contextlib
import pathlib
import tempfile
import unittest

import web_app_analytics as m


class PerformanceTests(unittest.TestCase):
    def test_retention_aggregation_and_scope(self):
        with tempfile.TemporaryDirectory() as work:
            root = pathlib.Path(work)
            app, other = 'a' * 15, 'b' * 15
            now = 1800000000 + 101
            with contextlib.closing(m.open_store(root)) as db:
                m.append(db, [(app, 120, 400, None, None, 2)], now - m.RETENTION - 1)
                m.append(db, [(app, 0, 100, None, None, 2), (other, 999, 999, 999, 999, 99)], now - 60)
                m.append(db, [(app, 40, 300, 12, 0, 4)], now)
                self.assertEqual(db.execute('SELECT MIN(t) FROM samples').fetchone()[0], now - 60)
            view = m.history(root, app, '7d', now)
            self.assertEqual(view['points'], [dict(at=now, cpu=20, cpuPeak=40, ram=200, ramPeak=300, rx=12, tx=0, pids=4)])
            self.assertEqual(len(m.history(root, app, '1h', now)['points']), 2)
            self.assertFalse(m.history(root, 'c' * 15, '24h', now)['points'])

    def test_overview_adds_simultaneous_readings_before_calculating_peaks(self):
        apps = ['a' * 15, 'b' * 15, 'c' * 15]
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            with contextlib.closing(m.open_store(root)) as db:
                m.append(db, [(apps[0], 95, 10, 0, 7, 1), (apps[1], 5, 15, 2, 0, 1),
                              (apps[2], 800, 700, 500, 300, 10)], 3600)
                m.append(db, [(apps[0], 0, 20, None, 2, 1), (apps[1], 90, 20, 4, 2, 2)], 3660)
            result = m.overview(root, apps[:2], '24h', 3700)
            point, = result['points']
            self.assertEqual((point['cpuPeak'], point['cpu'], point['ramPeak']), (100, 95, 40))
            self.assertEqual((point['rx'], point['minApps']), (2, 2))
            self.assertEqual({row['id'] for row in result['apps']}, set(apps[:2]))
            self.assertFalse(m.overview(root, [], '24h', 3700)['points'])
            self.assertFalse(m.overview(root, apps, '1h', 9999)['apps'])

    def test_reset_gap_and_network_rates(self):
        first = {'time': 100, 'ram': 11, 'pids': 2, 'cpu': 5, 'network': {'eth0': (20, 40)}}
        second = {**first, 'time': 160, 'cpu': 60000000005, 'network': {'eth0': (80, 160)}}
        self.assertEqual(m.rates(second, first), dict(cpu=100, ram=11, rx=1, tx=2, pids=2))
        self.assertIsNone(m.rates(first, None)['rx'])
        self.assertIsNone(m.rates({**second, 'time': 900}, first)['cpu'])
        self.assertIsNone(m.rates({**second, 'network': {'eth0': (3, 5)}}, first)['rx'])

    def test_live_and_minute_use_independent_counter_baselines(self):
        def snap(t, cpu):
            return {'time': t, 'ram': 50, 'pids': 3, 'cpu': cpu, 'network': {'eth0': (20 * t, 80 * t)}}
        apps = {'app': ['cid']}
        current = {'cid': snap(160, 20000000000)}
        live = m.measurements(apps, current, {'cid': snap(150, 10000000000)})[0]
        minute = m.measurements(apps, current, {'cid': snap(100, 5000000000)})[0]
        self.assertEqual(live, ('app', 100, 50, 20, 80, 3))
        self.assertEqual(minute, ('app', 25, 50, 20, 80, 3))

    def test_complete_generation_and_legacy_route(self):
        app, deployment = 'a' * 15, 'b' * 15
        name = f'ph-web-{app}-{deployment}'
        def row(n, cid):
            return {'Names': ['/' + n], 'State': 'running', 'Id': cid * 64, 'Labels': {'pockethost.web': 'true', 'pockethost.web.app': app}}
        web, api = row(name, 'c'), row(name + '-api', 'd')
        pub = {app: dict(state='running', deploymentId=deployment, container=name, services=[{'container': name + '-api'}])}
        self.assertEqual(m.published_groups(pub, [], [web]), {})
        self.assertEqual(m.published_groups(pub, [], [web, api, row(name + '-job', 'e')]), {app: ['c' * 64, 'd' * 64]})
        web['Ports'] = [{'IP': '127.0.0.1', 'PublicPort': 12345}]
        self.assertEqual(m.published_groups({}, [{'active': True, 'appId': app, 'target': 'http://127.0.0.1:12345'}], [web, api]), {app: ['c' * 64]})


if __name__ == '__main__':
    unittest.main()
