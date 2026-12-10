"""第一次設定（2026-12-10）：新安裝時主畫面跳出設定（註冊、自動上傳、上傳 UID、保留截圖）；只問新安裝的人一次。
執行：python -m unittest discover -s tests"""
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, 'app'), os.path.join(ROOT, 'proto')]
import main  # noqa: E402
import uploader  # noqa: E402


class FakeUp:
    def __init__(self, fail=False):
        self.account, self.fail, self.calls = None, fail, 0

    def register(self):
        self.calls += 1
        if self.fail:
            raise RuntimeError('連不上伺服器：502')
        self.account = 'acc'


def apply(body, up, settings):
    shots = []
    with mock.patch.object(main, 'save_settings', lambda s: None):
        out = main.first_run_apply(body, up, settings, shots.append, lambda m: None)
    return out, shots


DEFAULT = {'register': True, 'auto_upload': True, 'send_uid': True, 'shots': False}


class FirstRun(unittest.TestCase):
    def test_defaults_register_and_upload(self):
        up, settings = FakeUp(), {}
        self.assertTrue(main.first_run_due(up, settings))
        out, shots = apply(DEFAULT, up, settings)
        self.assertEqual(out, {'ok': True})
        self.assertEqual(up.calls, 1)
        self.assertEqual(shots, [False])                                   # 保留截圖預設關
        self.assertEqual((settings['auto_upload'], settings['send_uid_default']), (True, True))
        self.assertFalse(main.first_run_due(up, settings))                 # 不再問

    def test_no_register(self):
        up, settings = FakeUp(), {}
        out, shots = apply({'register': False, 'auto_upload': False, 'send_uid': False, 'shots': True}, up, settings)
        self.assertEqual(out, {'ok': True})
        self.assertEqual(up.calls, 0)
        self.assertEqual(shots, [True])
        self.assertTrue(settings['auto_upload'])        # 沒註冊：之後在「運作」註冊時照預設全部開啟
        self.assertFalse(settings['send_uid_default'])
        self.assertFalse(main.first_run_due(up, settings))

    def test_register_without_auto_upload(self):
        up, settings = FakeUp(), {}
        apply(dict(DEFAULT, auto_upload=False), up, settings)
        self.assertEqual(up.calls, 1)
        self.assertIs(settings['auto_upload'], False)

    def test_register_failure_can_retry(self):
        up, settings = FakeUp(fail=True), {}
        out, _ = apply(DEFAULT, up, settings)
        self.assertFalse(out['ok'])
        self.assertIn('502', out['error'])
        self.assertTrue(main.first_run_due(up, settings))                  # 失敗不算設定完成：重整頁面還會出現

    def test_existing_install_not_asked(self):
        # 已經在用（有設定檔或資料庫）但沒註冊的人，更新後不跳出；新安裝才問
        with mock.patch.object(main, 'save_settings', lambda s: None):
            old = {'res': '1920x1080'}
            main.mark_existing_install(old, new_install=False)
            self.assertFalse(main.first_run_due(FakeUp(), old))
            new = {}
            main.mark_existing_install(new, new_install=True)
            self.assertTrue(main.first_run_due(FakeUp(), new))
            asked = {'register_asked': True}
            main.mark_existing_install(asked, new_install=False)
            self.assertEqual(asked, {'register_asked': True})

    def test_not_shown_when_registered_or_unavailable(self):
        up = FakeUp()
        up.account = 'acc'
        self.assertFalse(main.first_run_due(up, {}))
        self.assertFalse(main.first_run_due(None, {}))                     # 上傳功能無法使用


class UploadDefaults(unittest.TestCase):
    """第一次設定的選擇套用到上傳：不自動上傳時不自動開啟 UID；「上傳 UID」成為之後每個 UID 的預設。"""
    def make(self, settings):
        u = object.__new__(uploader.Uploader)
        u.settings, u.account = settings, 'acc'
        return u

    def test_send_uid_default(self):
        self.assertTrue(self.make({}).send_uid_pref('800000001'))
        self.assertFalse(self.make({'send_uid_default': False}).send_uid_pref('800000001'))
        self.assertTrue(self.make({'send_uid_default': False, 'send_uid': {'800000001': True}}).send_uid_pref('800000001'))

    def test_auto_upload_off(self):
        self.assertEqual(self.make({'auto_upload': False}).auto_enable(), [])


if __name__ == '__main__':
    unittest.main()
