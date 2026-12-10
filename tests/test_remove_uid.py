"""本地移除 UID（2026-12-10）。執行：python -m unittest discover -s tests"""
import os
import sqlite3
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'proto'))
import store  # noqa: E402


class RemoveUid(unittest.TestCase):
    def setUp(self):
        db = self.db = sqlite3.connect(':memory:')
        db.executescript(store.SCHEMA)
        db.executescript('''
          CREATE TABLE IF NOT EXISTS upload_sent (rid INTEGER PRIMARY KEY, sent_at TEXT);
          CREATE TABLE IF NOT EXISTS upload_shots (rid INTEGER PRIMARY KEY, n INTEGER, sent_at TEXT);
          CREATE TABLE IF NOT EXISTS upload_cycles (cycle_id TEXT PRIMARY KEY, uid TEXT, start TEXT, stop_at TEXT, uid_mode TEXT, period_days INTEGER);
          CREATE TABLE IF NOT EXISTS record_reports (record_id INTEGER PRIMARY KEY, "desc" TEXT, status TEXT);
          CREATE TABLE IF NOT EXISTS record_shots (record_id INTEGER, name TEXT, PRIMARY KEY (record_id, name));
          CREATE TABLE IF NOT EXISTS drops (batch TEXT PRIMARY KEY, uid TEXT);
          CREATE TABLE IF NOT EXISTS upload_drops (batch TEXT PRIMARY KEY, sent_at TEXT);''')
        for i, uid in ((1, '111111111'), (2, '222222222')):
            db.execute('INSERT INTO uids (uid) VALUES (?)', (uid,))
            db.execute('INSERT INTO sources (id, name, uid) VALUES (?, ?, ?)', (i, f's{i}', uid))
            db.execute('INSERT INTO artifacts (id, uid, slot) VALUES (?, ?, ?)', (i, uid, 'flower'))
            db.execute('INSERT INTO records (id, uid, artifact_id, kind, source_id) VALUES (?, ?, ?, ?, ?)', (i, uid, i, 'acquire', i))
            db.execute('INSERT INTO upload_sent VALUES (?, ?)', (i, 'x'))
            db.execute('INSERT INTO record_reports VALUES (?, ?, ?)', (i, 'd', 'active'))
            db.execute('INSERT INTO record_shots VALUES (?, ?)', (i, f'a/{i}.jpg'))
            db.execute('INSERT INTO drops VALUES (?, ?)', (f'b{i}', uid))
            db.execute('INSERT INTO upload_drops VALUES (?, ?)', (f'b{i}', 'x'))
            db.execute('INSERT INTO upload_cycles VALUES (?, ?, ?, ?, ?, ?)', (f'c{i}', uid, 's', 't', 'raw', 1))
        db.execute('INSERT INTO record_shots VALUES (?, ?)', (1, 'a/shared.jpg'))
        db.execute('INSERT INTO record_shots VALUES (?, ?)', (2, 'a/shared.jpg'))

    def test_removes_only_that_uid(self):
        counts, shots = store.remove_uid(self.db, '111111111')
        self.assertEqual(counts, {'records': 1, 'artifacts': 1})
        self.assertEqual(shots, ['a/1.jpg'])          # 另一個 UID 也用到的截圖不刪
        n = lambda sql: self.db.execute(sql).fetchone()[0]
        for t in ('uids', 'sources', 'artifacts', 'records', 'upload_sent', 'record_reports', 'drops', 'upload_drops'):
            self.assertEqual(n(f'SELECT COUNT(*) FROM {t}'), 1, t)
        self.assertEqual(n("SELECT COUNT(*) FROM records WHERE uid='222222222'"), 1)
        self.assertEqual(n('SELECT COUNT(*) FROM record_shots'), 2)
        self.assertEqual(n('SELECT COUNT(*) FROM upload_cycles'), 2)   # 上傳期間留著，不會被自動重新開啟


if __name__ == '__main__':
    unittest.main()
