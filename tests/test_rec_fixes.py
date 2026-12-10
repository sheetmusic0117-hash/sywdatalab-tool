"""2026-12-10：強化 +0→+14 被標可疑、截圖對錯。執行：python -m unittest discover -s tests"""
import json
import os
import sqlite3
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, 'proto'), os.path.join(ROOT, 'app')]
import panel  # noqa: E402
import reports_local  # noqa: E402


class MainLevelHint(unittest.TestCase):
    def test_name_breaks_tie(self):
        self.assertEqual(panel.main_level(23.2, True, 'cr'), (14, 'cr'))   # 也符合元素充能 +7
        self.assertEqual(panel.main_level(23.2, True), (7, 'er'))          # 沒有名稱時照舊

    def test_wrong_hint_ignored(self):
        self.assertEqual(panel.main_level(4.7, True, 'em'), panel.main_level(4.7, True))


class LinkedShotsFirst(unittest.TestCase):
    def test_event_uses_saved_shots(self):
        with tempfile.TemporaryDirectory() as d:
            sd = os.path.join(d, 'shots', '2026-12-10_001435')
            os.makedirs(sd)
            names = ['001729_292_169.75s_強化頁.jpg', '001731_214_171.66s_強化結果.jpg', '001732_199_172.65s_離開詳情頁.jpg',
                     '001903_478_263.93s_強化頁.jpg']           # 最後一張：紀錄寫入前不久、別的畫面
            for n in names:
                open(os.path.join(sd, n), 'wb').close()
            db = os.path.join(d, 'db.db')
            c = sqlite3.connect(db)
            c.execute('CREATE TABLE records (id INTEGER PRIMARY KEY, kind TEXT, at_hour TEXT, payload TEXT)')
            c.execute('CREATE TABLE record_shots (record_id INTEGER, name TEXT)')
            # OCR 排隊：紀錄 00:20:13 才寫入，事件在 00:17:30
            c.execute('INSERT INTO records VALUES (1, ?, ?, ?)', ('enhance', '2026-12-10 00:00', json.dumps({'at': '2026-12-10T00:20:13'})))
            for n in names[:3]:
                c.execute('INSERT INTO record_shots VALUES (1, ?)', ('2026-12-10_001435/' + n,))
            c.commit()
            c.close()
            got = reports_local.candidates(db, os.path.join(d, 'shots'), 1)
            self.assertEqual([x['name'].split('/')[1] for x in got if x['main']], names[:3])
            self.assertEqual(reports_local.shot_index(db, os.path.join(d, 'shots')), {1: 3})


if __name__ == '__main__':
    unittest.main()
