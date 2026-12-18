"""開機自動啟動（2026-12-19）：只有正式安裝才動登錄檔；第一次設定預設開啟。不碰真的登錄檔（winreg 換成假的）。
執行：python -m unittest discover -s tests"""
import os
import sys
import tempfile
import types
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, 'app'), os.path.join(ROOT, 'proto')]
import autostart  # noqa: E402
import main  # noqa: E402


def fake_winreg(store):
    class Key:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False
    w = types.SimpleNamespace(HKEY_CURRENT_USER=1, KEY_SET_VALUE=2, KEY_QUERY_VALUE=1, REG_SZ=1)
    w.CreateKeyEx = lambda root, path, res, access: Key()
    w.OpenKey = lambda root, path: Key()
    w.SetValueEx = lambda k, name, res, typ, value: store.__setitem__(name, value)

    def delete(k, name):
        if name not in store:
            raise FileNotFoundError(name)
        del store[name]

    def query(k, name):
        if name not in store:
            raise FileNotFoundError(name)
        return store[name], 1
    w.DeleteValue, w.QueryValueEx = delete, query
    return w


class Available(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = self.tmp.name
        os.makedirs(os.path.join(root, 'python'))
        self.exe = os.path.join(root, autostart.LAUNCHER_EXE)
        open(self.exe, 'w').close()
        self.patches = [mock.patch.object(autostart.sys, 'executable', os.path.join(root, 'python', 'pythonw.exe')),
                        mock.patch.object(autostart.sys, 'platform', 'win32'),
                        mock.patch.dict(os.environ, {'LOCALAPPDATA': os.path.join(root, 'appdata')})]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def test_only_real_install(self):
        real = os.path.join(self.tmp.name, 'appdata', 'sywdatalab')
        self.assertTrue(autostart.available(real))
        self.assertFalse(autostart.available(os.path.join(self.tmp.name, 'scratch')))   # 測試用 STATS_DATA_DIR：不動登錄檔
        os.remove(self.exe)
        self.assertFalse(autostart.available(real))                                     # 從原始碼執行（沒有啟動器）

    def test_apply_writes_and_removes(self):
        store = {}
        with mock.patch.dict(sys.modules, {'winreg': fake_winreg(store)}):
            self.assertIsNone(autostart.apply(True))
            self.assertEqual(store[autostart.NAME], f'"{self.exe}" --no-browser')
            self.assertEqual(autostart.current(), store[autostart.NAME])
            self.assertIsNone(autostart.apply(False))
            self.assertNotIn(autostart.NAME, store)
            self.assertIsNone(autostart.apply(False))                                    # 本來就沒有也不算錯
            self.assertIsNone(autostart.current())


class FirstRun(unittest.TestCase):
    def run_setup(self, body):
        calls = []
        up = types.SimpleNamespace(account='acc')
        with mock.patch.object(main, 'save_settings', lambda s: None):
            main.first_run_apply(body, up, {}, lambda on: None, lambda m: None, calls.append)
        return calls

    def test_default_on(self):
        self.assertEqual(self.run_setup({'register': False}), [True])

    def test_can_turn_off(self):
        self.assertEqual(self.run_setup({'register': False, 'autostart': False}), [False])


if __name__ == '__main__':
    unittest.main()
