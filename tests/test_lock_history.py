"""上鎖／解鎖歷程（2026-12-10）。執行：python -m unittest discover -s tests"""
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, 'proto'), os.path.join(ROOT, 'app')]
from writer import Writer  # noqa: E402


def art(seq, locked, hp=299):
    return {'context': 'enhance_fodder', 'slot': 'circlet', 'level': 20, 'name': '形骸之笠', 'set': None,
            'main': '暴擊率', 'main_value': '31.1%', 'main_id': 'cr', 'elixir': False, 'warnings': [],
            'subs': [{'stat': 'atk', 'value': 56, 'pending': False, 'k': [1]},
                     {'stat': 'hp', 'value': hp, 'pending': False, 'k': [1]}],
            'stars': 5, 'locked': locked, 'seq': seq, 't': 0}


class LockHistory(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.w = Writer(os.path.join(self.dir.name, 'db.db'), source_name='t', log=lambda *a: None)
        self.w.set_uid('123456789')

    def tearDown(self):
        self.w.db.close()
        self.dir.cleanup()

    def events(self):
        return [r[0] for r in self.w.db.execute('SELECT locked FROM lock_events ORDER BY rowid')]

    def locked(self):
        return self.w.db.execute('SELECT locked FROM artifacts').fetchone()[0]

    def test_seen_toggle_is_logged(self):
        self.w.card(art(1, True))
        self.assertEqual(self.events(), [])           # 第一次看到：只記狀態
        self.w.lock(1, False, 0)
        self.assertEqual((self.events(), self.locked()), ([0], 0))

    def test_toggle_before_card_read_waits(self):
        # 卡片 #5 讀不出來（提示蓋住）時按了解鎖；提示消失後當成 #6 讀出來
        self.w.lock(5, False, 0)
        self.w.card(art(6, False))
        self.assertEqual((self.events(), self.locked()), ([0], 0))

    def test_state_changed_elsewhere(self):
        self.w.card(art(1, True))
        self.w.recent.clear()
        self.w.card(art(2, False))                    # 之後再看到時已經解鎖了（在別的畫面改的）
        self.assertEqual(self.events(), [0])

    def test_duplicate_card_releases_write_lock(self):
        # 重複的卡片（10 分鐘內同一件）只更新鎖頭／最後看到：也要 commit，否則上傳那邊寫不進去
        import sqlite3
        self.w.card(art(1, True))
        self.w.card(art(2, True))
        other = sqlite3.connect(self.w.db_path if hasattr(self.w, 'db_path') else os.path.join(self.dir.name, 'db.db'), timeout=0.2)
        try:
            other.execute('CREATE TABLE IF NOT EXISTS t (x)')
            other.execute('INSERT INTO t VALUES (1)')
            other.commit()
        finally:
            other.close()


if __name__ == '__main__':
    unittest.main()
