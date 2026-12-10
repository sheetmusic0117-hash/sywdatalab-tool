"""第一次開啟的彈窗（2026-12-10）：告訴使用者工具已在運作，問要不要註冊並自動上傳；只問一次。
執行：python -m unittest discover -s tests"""
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, 'app'), os.path.join(ROOT, 'proto')]
import main  # noqa: E402

URL = 'http://127.0.0.1:8770/'


class FakeUp:
    def __init__(self, fail=False):
        self.account, self.fail, self.calls = None, fail, 0

    def register(self):
        self.calls += 1
        if self.fail:
            raise RuntimeError('連不上伺服器：502')
        self.account = 'acc'


class FirstRun(unittest.TestCase):
    def run_prompt(self, answers, up, settings):
        shown, opened = [], []

        def box(text, title, style):
            shown.append(text)
            return answers.pop(0)
        with mock.patch.object(main, 'save_settings', lambda s: None):
            ok = main.first_run_prompt(up, settings, lambda m: None, lambda s: s, URL, box=box, open_url=opened.append)
        return ok, shown, opened

    def test_yes_registers_and_opens_run_tab(self):
        up, settings = FakeUp(), {}
        self.assertTrue(main.first_run_due(up, settings))
        ok, shown, opened = self.run_prompt([6], up, settings)            # 6＝是
        self.assertTrue(ok)
        self.assertEqual(up.calls, 1)
        self.assertIn('已在背景運作', shown[0])
        self.assertEqual(opened, [URL + '#run'])                          # 打開「運作」看恢復碼
        self.assertFalse(main.first_run_due(up, settings))                # 不再問

    def test_no_does_not_register_and_asks_once(self):
        up, settings = FakeUp(), {}
        ok, _, opened = self.run_prompt([7], up, settings)                # 7＝否
        self.assertFalse(ok)
        self.assertEqual(up.calls, 0)
        self.assertEqual(opened, [URL])
        self.assertTrue(settings['register_asked'])
        self.assertFalse(main.first_run_due(up, settings))                # 選否也不再問

    def test_register_failure_is_reported(self):
        up, settings = FakeUp(fail=True), {}
        ok, shown, opened = self.run_prompt([6, 1], up, settings)
        self.assertFalse(ok)
        self.assertEqual(len(shown), 2)
        self.assertIn('註冊失敗', shown[1])
        self.assertEqual(opened, [URL + '#run'])

    def test_existing_install_not_asked(self):
        # 已經在用（有設定檔或資料庫）但沒註冊的人，更新後不跳彈窗；新安裝才問
        with mock.patch.object(main, 'save_settings', lambda s: None):
            old = {'res': '1920x1080'}
            main.mark_existing_install(old, new_install=False)
            self.assertFalse(main.first_run_due(FakeUp(), old))
            new = {}
            main.mark_existing_install(new, new_install=True)
            self.assertTrue(main.first_run_due(FakeUp(), new))
            asked = {'register_asked': True}                               # 新安裝時已經問過：之後不會被改掉
            main.mark_existing_install(asked, new_install=False)
            self.assertEqual(asked, {'register_asked': True})

    def test_not_shown_when_registered_or_unavailable(self):
        up = FakeUp()
        up.account = 'acc'
        self.assertFalse(main.first_run_due(up, {}))
        self.assertFalse(main.first_run_due(None, {}))                    # 上傳功能無法使用


if __name__ == '__main__':
    unittest.main()
