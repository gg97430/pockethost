#!/usr/bin/env python3
"""Disposable native API contract, real first-login TOTP, no production data or Docker writes."""
import argparse
import base64
import hashlib
import hmac
import json
import os
import pathlib
import secrets
import socket
import struct
import subprocess
import tempfile
import time
import urllib.error
import urllib.request

ROUTES = r'''
routerAdd('GET','/api/web-projects/analytics',e=>require(`${__hooks}/mothership`).HandleWebHostingAnalytics(e),$apis.requireAuth('users'))
routerAdd('GET','/api/web-apps/{id}/analytics',e=>require(`${__hooks}/mothership`).HandleWebPerformance(e),$apis.requireAuth('users'))
routerAdd('POST','/api/account/totp/setup',e=>require(`${__hooks}/mothership`).HandleDashboardTotpSetup(e),$apis.requireAuth('users'))
routerAdd('POST','/api/account/totp/confirm',e=>require(`${__hooks}/mothership`).HandleDashboardTotpConfirm(e),$apis.requireAuth('users'))
onBootstrap(e=>{e.next();require(`${__hooks}/mothership`).InitializeDashboardTotp()})
routerUse(e=>require(`${__hooks}/mothership`).GuardDashboardTotp(e))
onRecordAuthRequest(e=>require(`${__hooks}/mothership`).HandleDashboardTotpAuth(e),'users')
'''


def main():
    parser = argparse.ArgumentParser(); parser.add_argument('--source', type=pathlib.Path, required=True); parser.add_argument('--pocketbase', required=True)
    args = parser.parse_args(); source = args.source.resolve() / 'packages/pockethost/src/mothership-app'
    with tempfile.TemporaryDirectory(prefix='kolab-analytics-api-') as folder:
        root = pathlib.Path(folder); root.chmod(0o700)
        identity = {}
        if os.geteuid() == 0:
            os.chown(root, 1000, 1000); identity = {'user': 1000, 'group': 1000, 'extra_groups': []}
        hooks = root / 'hooks'; hooks.mkdir(); hooks.chmod(0o755)
        collector = args.source.resolve() / 'packages/pockethost/scripts/web_app_analytics.py'
        bundle = (source / 'pb_hooks/mothership.js').read_text()
        (hooks / 'mothership.js').write_text(bundle.replace('/opt/pockethost-web/web_app_analytics.py', str(collector))); (hooks / 'mothership.js').chmod(0o644)
        (hooks / 'fixture.pb.js').write_text(ROUTES); (hooks / 'fixture.pb.js').chmod(0o644)
        web = root / 'web'; web.mkdir(); web.chmod(0o755)
        password = 'P' + secrets.token_urlsafe(32)
        env = {**os.environ, 'WEB_APPS_ENABLED': 'true', 'WEB_APPS_MASTER_KEY': 'k' * 32, 'WEB_APPS_ROOT': str(web),
               'DATA_ROOT': str(root / 'data'), 'APEX_DOMAIN': 'example.invalid', 'PH_SUPPORT_EMAIL': 'qa@example.invalid'}
        with socket.socket() as listener:
            listener.bind(('127.0.0.1', 0)); port = listener.getsockname()[1]
        command = [args.pocketbase, 'superuser', 'upsert', 'su@example.invalid', password, '--dir', str(root / 'pb_data'),
                   '--hooksDir', str(root / 'empty'), '--migrationsDir', str(source / 'pb_migrations')]
        bootstrap = subprocess.run(command, env=env, capture_output=True, text=True, **identity)
        if bootstrap.returncode: raise RuntimeError('Fixture bootstrap failed: ' + bootstrap.stderr[-1500:] + bootstrap.stdout[-1000:])
        with (root / 'process.log').open('wb') as log:
            process = subprocess.Popen(['setpriv', '--no-new-privs', args.pocketbase, 'serve', '--dir', str(root / 'pb_data'),
                '--hooksDir', str(hooks), '--migrationsDir', str(source / 'pb_migrations'), '--http', f'127.0.0.1:{port}'],
                env=env, stdout=log, stderr=subprocess.STDOUT, **identity)
        def req(path, token='', body=None, method=None, status=200):
            request = urllib.request.Request(f'http://127.0.0.1:{port}' + path, data=None if body is None else json.dumps(body).encode(),
                method=method, headers={'Content-Type': 'application/json', **({'Authorization': token} if token else {})})
            try:
                with urllib.request.urlopen(request, timeout=15) as result: code, raw = result.status, result.read()
            except urllib.error.HTTPError as error: code, raw = error.code, error.read()
            assert code in ((status,) if isinstance(status, int) else status), (path, code, raw[:700])
            return json.loads(raw) if raw else {}
        def create(collection, value): return req('/api/collections/' + collection + '/records', su, value)
        def user(name, admin=False):
            value = create('users', {'email': name + '@example.invalid', 'username': name, 'password': password, 'passwordConfirm': password,
                'verified': True, 'superAdmin': admin, 'subscription': 'premium', 'subscription_quantity': 5})
            token = req('/api/collections/users/auth-with-password', body={'identity': value['email'], 'password': password})['token']
            return value['id'], token
        def enroll(token):
            setup = req('/api/account/totp/setup', token, {'password': password}); key = base64.b32decode(setup['secret'] + '=' * (-len(setup['secret']) % 8))
            digest = hmac.new(key, struct.pack('>Q', int(time.time()) // 30), hashlib.sha1).digest(); offset = digest[-1] & 15
            otp = str((struct.unpack('>I', digest[offset:offset + 4])[0] & 0x7fffffff) % 1000000).zfill(6)
            return req('/api/account/totp/confirm', token, {'password': password, 'code': otp})['token']
        def fixture(owner):
            app = create('web_apps', {'name': 'Analytics fixture', 'uid': owner, 'status': 'running', 'config': {'repository': 'fixture/app', 'branch': 'main', 'rootDirectory': '.', 'healthPath': '/api/health/probe'}})['id']
            project = create('web_projects', {'name': 'Analytics project', 'actorId': owner, 'repository': 'fixture/app'})['id']
            create('web_project_members', {'project': project, 'user': owner, 'role': 'owner'})
            create('web_app_environments', {'projectId': project, 'appId': app, 'environment': 'production', 'slug': 'production', 'state': 'active'})
            return app, project
        try:
            for _ in range(100):
                if process.poll() is not None: raise RuntimeError((root / 'process.log').read_text()[-2000:])
                try: req('/api/health'); break
                except OSError: time.sleep(.1)
            assert 'NoNewPrivs:\t1' in pathlib.Path('/proc/' + str(process.pid) + '/status').read_text()
            su = req('/api/collections/_superusers/auth-with-password', body={'identity': 'su@example.invalid', 'password': password})['token']
            _, admin = user('admin', True); owner_id, owner = user('owner'); outsider_id, outsider = user('outsider'); viewer_id, viewer = user('viewer')
            app, project = fixture(owner_id)
            analytics = '/api/web-apps/' + app + '/analytics'
            overview = '/api/web-projects/analytics'
            req(overview, status=401)
            for token in [admin, owner]:
                denied = req(analytics, token, status=403)
                assert denied['data']['totpEnrollmentRequired']['code'] == 'totp_enrollment_required'
                assert req(overview, token, status=403)['data']['totpEnrollmentRequired']['code'] == 'totp_enrollment_required'
            admin, owner, outsider, viewer = [enroll(token) for token in [admin, owner, outsider, viewer]]
            create('web_project_members', {'project': project, 'user': viewer_id, 'role': 'viewer'})
            req(overview + '?range=1y', viewer, status=400)
            assert req(overview, outsider)['totalApps'] == 0
            other, _ = fixture(outsider_id)
            req(analytics, status=401)
            req(analytics, outsider, status=(403, 404))
            req(analytics + '?range=1y', owner, status=400)
            live = analytics + '?range=live'
            req(live, status=401)
            req(live, outsider, status=(403, 404))
            assert req(live, viewer)['latest'] is None
            live_path = web / 'application-performance-live.json'
            stamp = int(time.time())
            live_path.write_text(json.dumps({'at': stamp, 'apps': {
                app: {'cpu': 2.5, 'ram': 345, 'rx': None, 'tx': 0, 'pids': 2, 'extra': 'private'},
                'z' * 15: {'cpu': 999}}}))
            assert req(live, viewer)['latest'] == {'at': stamp, 'cpu': 2.5, 'ram': 345, 'rx': None, 'tx': 0, 'pids': 2}

            for role in (owner, viewer):
                empty = req(analytics, role)
                assert empty['retentionDays'] == 7 and empty['points'] == []
            import sqlite3
            db = sqlite3.connect(web / 'application-performance.sqlite3')
            with db:
                db.execute('CREATE TABLE samples(app TEXT,t INTEGER,cpu REAL,ram INTEGER,rx REAL,tx REAL,pids INTEGER)')
                db.executemany('INSERT INTO samples VALUES(?,?,?,?,?,?,?)', [(app, stamp, 8, 24, 10, 0, 2), (other, stamp, 777, 999, 999, 999, 99)])
            db.close()
            (web / 'application-performance.sqlite3').chmod(0o644)
            points = req(analytics + '?range=1h', viewer)['points']
            assert len(points) == 1 and points[0]['cpuPeak'] == 8 and points[0]['tx'] == 0
            for token, expected, cpu in [(owner, {app}, 8), (viewer, {app}, 8), (outsider, {other}, 777), (admin, {app, other}, 785)]:
                result = req(overview + '?range=1h', token)
                assert {row['id'] for row in result['apps']} == expected and result['totalApps'] == len(expected)
                assert result['points'][0]['cpuPeak'] == cpu
            print(json.dumps({'nativeAnalyticsApi': True, 'scopedLiveReadings': True, 'scopedHistory': True, 'scopedOverview': True}))
        finally:
            process.terminate()
            try: process.wait(timeout=10)
            except subprocess.TimeoutExpired: process.kill(); process.wait()


if __name__ == '__main__': main()
