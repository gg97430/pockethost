import copy
import json
import stat
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import web_app_operator_policy as policy

APP = 'a' * 15
OTHER = 'b' * 15
CONFIG = {'version': 1, 'applications': {APP: {
    'maxVolumeMiB': 20480, 'maxTotalMiB': 20480,
    'unboundedMemory': True, 'unboundedStorage': ['typesense-data'],
}}}


class OperatorPolicy(unittest.TestCase):
    def setUp(self):
        self.path = Mock()
        self.path.lstat.return_value = SimpleNamespace(st_mode=stat.S_IFREG | 0o644, st_uid=0, st_size=500)
        self.path.read_text.return_value = json.dumps(CONFIG)
        p = patch.object(policy, 'POLICY_FILE', self.path)
        p.start(); self.addCleanup(p.stop)

    def test_exception_is_scoped_to_the_registered_application(self):
        self.assertTrue(policy.operator_policy(APP)['unboundedMemory'])
        self.assertFalse(policy.operator_policy(OTHER)['unboundedMemory'])
        self.assertEqual(policy.operator_policy('../etc'), {})

    def test_untrusted_policy_is_never_read(self):
        for mode, uid, size in [(stat.S_IFREG | 0o666, 0, 500), (stat.S_IFREG | 0o644, 1001, 500),
                                (stat.S_IFLNK | 0o777, 0, 500), (stat.S_IFREG | 0o644, 0, 65537)]:
            self.path.lstat.return_value = SimpleNamespace(st_mode=mode, st_uid=uid, st_size=size)
            self.assertEqual(policy.operator_policy(APP), {})
        self.path.read_text.assert_not_called()

    def test_cpu_ceiling_only_applies_to_selected_app(self):
        for value, expected in [(6000, 6000), (6000.5, 4000), (True, 4000), (32001, 4000)]:
            config = copy.deepcopy(CONFIG)
            config['applications'][APP]['maxCpuMillicores'] = value
            self.path.read_text.return_value = json.dumps(config)
            self.assertEqual(policy.operator_policy(APP)['maxCpuMillicores'], expected)
            self.assertEqual(policy.operator_policy(OTHER).get('maxCpuMillicores', 4000), 4000)

    def test_invalid_values_fail_closed(self):
        for key, value in [('maxVolumeMiB', True), ('maxTotalMiB', 16), ('unboundedMemory', 'true'), ('unboundedStorage', ['../data']),
                           ('snapshotProviders', {'../data':'typesense'}), ('snapshotProviders', {'data':'shell'}), ('snapshotProviders', [])]:
            data=copy.deepcopy(CONFIG); data['applications'][APP][key]=value
            self.path.read_text.return_value=json.dumps(data)
            self.assertEqual(policy.operator_policy(APP), {})


if __name__ == '__main__': unittest.main()
