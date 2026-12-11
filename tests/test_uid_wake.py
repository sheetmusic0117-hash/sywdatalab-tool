"""讀到 UID 時通知上傳執行緒（2026-12-11）：新 UID 要馬上自動開啟上傳，不等下一輪（最久 10 分鐘）。"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'app'))
from writer import Writer  # noqa: E402


class UidWake(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.w = Writer(os.path.join(self.dir.name, 'db.db'), source_name='t', log=lambda *a: None)

    def tearDown(self):
        self.w.db.close()
        self.dir.cleanup()

    def test_on_uid_called_after_uid_saved(self):
        seen = []
        self.w.on_uid = lambda uid: seen.append((uid, self.w.db.execute('SELECT uid FROM uids').fetchall()))
        self.w.set_uid('123456789')
        self.assertEqual(seen, [('123456789', [('123456789',)])])   # 叫醒時 uids 已經寫進去

    def test_hook_error_ignored(self):
        def boom(uid):
            raise RuntimeError('x')
        self.w.on_uid = boom
        self.w.set_uid('123456789')                                 # 不會讓記錄中斷


if __name__ == '__main__':
    unittest.main()
