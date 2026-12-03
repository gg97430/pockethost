"""Host-local, root-owned exceptions; never supplied by a tenant or deployment."""
import json
import pathlib
import re
import stat

POLICY_FILE = pathlib.Path('/etc/kolab/web-app-overrides.json')


def operator_policy(app=None):
    if not isinstance(app, str) or not re.fullmatch(r'[a-z0-9]{15}', app):
        return {}
    try:
        path = POLICY_FILE
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022 or info.st_size > 65536:
            return {}
        data = json.loads(path.read_text())
        if data.get('version') != 1:
            return {}
        item = data.get('applications', {}).get(app, {})
        if not isinstance(item, dict):
            return {}
        volume, total = item.get('maxVolumeMiB', 2048), item.get('maxTotalMiB', 4096)
        names = item.get('unboundedStorage', [])
        snapshots = item.get('snapshotProviders', {})
        if (type(volume) is not int or not 2048 <= volume <= 1048576
            or type(total) is not int or not volume <= total <= 4194304
            or type(item.get('unboundedMemory', False)) is not bool
            or not isinstance(names, list) or len(names) > 4
            or any(not isinstance(n, str) or not re.fullmatch(r'[a-z][a-z0-9-]{0,30}', n) for n in names)
            or not isinstance(snapshots, dict) or len(snapshots) > 4
            or any(not re.fullmatch(r'[a-z][a-z0-9-]{0,30}', n) or provider != 'typesense'
                   for n, provider in snapshots.items())):
            return {}
        cpu = item.get('maxCpuMillicores', 4000)
        return {'maxCpuMillicores': cpu if type(cpu) is int and 4000 <= cpu <= 32000 else 4000,
                'maxVolumeMiB': volume, 'maxTotalMiB': total,
                'unboundedMemory': item.get('unboundedMemory', False), 'unboundedStorage': names,
                'snapshotProviders': snapshots}
    except (OSError, ValueError, TypeError, AttributeError):
        return {}
