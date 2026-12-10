"""每天上傳一次（2026-12-10）：當天的紀錄等上傳日結束才送，第一天結束前什麼都不送；「立即上傳」全部送出。
執行：python -m unittest discover -s tests"""
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, 'app'), os.path.join(ROOT, 'proto')]
import store  # noqa: E402
import uploader  # noqa: E402

T0 = datetime(2026, 12, 10, 4, 0)     # 開啟上傳的時間（UTC）
UID = '800000001'


class FakeKey:
    device = 'dev0000000000'

    def private_bytes(self):
        return b'k' * 32


class DailyUpload(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.db = os.path.join(self.dir, '紀錄.db')
        con = sqlite3.connect(self.db)
        con.executescript(store.SCHEMA)
        con.execute('INSERT INTO uids (uid) VALUES (?)', (UID,))
        con.commit()
        con.close()
        self.clock = {'t': T0}
        self.sent = []
        u = self.up = uploader.Uploader(self.db, self.dir, {}, lambda s: None, log=lambda m: None, now=lambda: self.clock['t'])
        u.key, u.account = FakeKey(), 'acc'

        def http(path, body=None, sign=False):
            if path == '/api/v1/records':
                self.sent += [r['rid'] for r in body['records']]
                return 200, {'accepted': len(body['records'])}
            return 200, {}
        u._http = http
        u.clock_check = lambda: None
        u._send_reports = u._send_shots = lambda: True
        u.set_upload(UID, True)

    def add(self, rid, t):
        con = sqlite3.connect(self.db)
        con.execute('INSERT INTO records (id, uid, kind, at_hour, status, uploadable, payload) VALUES (?,?,?,?,?,?,?)',
                    (rid, UID, 'acquire', (t + timedelta(hours=8)).strftime('%Y-%m-%d %H:00'), 'ok', 1,
                     json.dumps({'utc': t.strftime('%Y-%m-%dT%H:%M:%SZ'), 'subs': []})))
        con.commit()
        con.close()

    def test_daily(self):
        self.add(1, T0 - timedelta(hours=5))          # 開啟前的紀錄
        self.add(2, T0 + timedelta(hours=2))
        self.clock['t'] = T0 + timedelta(hours=3)
        self.up.sync()
        self.assertEqual(self.sent, [])               # 第一天還沒結束：什麼都不送
        p = self.up.preview(UID)
        self.assertEqual(p['count'], 2)                # 預覽看得到
        self.assertTrue(p['next'])
        self.add(3, T0 + timedelta(hours=24, minutes=30))
        self.clock['t'] = T0 + timedelta(hours=25)
        self.up.sync()
        self.assertEqual(sorted(self.sent), ['1', '2'])   # 第一天結束：第一天（含開啟前）送出，第二天的留著
        self.assertEqual(self.up.preview(UID)['count'], 1)
        self.up.sync_now()
        self.up._force = True
        self.up.sync()
        self.assertEqual(sorted(self.sent), ['1', '2', '3'])   # 立即上傳：全部送出


    def test_status_fields(self):
        # 2026-12-10：status 裡一行註解吃掉了 account／version／update／device，主畫面看不到版本、更新後也不會重新載入
        st = self.up.status()
        for k in ('registered', 'auto_upload', 'recovery_made', 'account', 'version', 'update', 'device', 'server', 'recovery', 'uids'):
            self.assertIn(k, st)
        self.assertEqual(st['version'], uploader.TOOL_VERSION)

    def test_settle_period(self):
        # 掉落的 7 天結算期（2026-12-10）：從開啟上傳起每 7 天一期，只算這一期的掉落與沒點開
        con = sqlite3.connect(self.db)
        con.execute('CREATE TABLE IF NOT EXISTS drops (batch TEXT PRIMARY KEY, uid TEXT, n INTEGER, seen INTEGER, utc TEXT)')
        for b, n, seen, t in (('a', 4, 1, T0 + timedelta(days=1)), ('b', 4, 4, T0 + timedelta(days=8)), ('c', 4, 3, T0 + timedelta(days=9))):
            con.execute('INSERT INTO drops (batch, uid, n, seen, utc) VALUES (?,?,?,?,?)', (b, UID, n, seen, t.strftime('%Y-%m-%dT%H:%M:%SZ')))
        con.commit()
        con.close()
        db = sqlite3.connect(self.db)
        p = self.up._period_missing(db, UID, T0 + timedelta(days=2))
        self.assertEqual((p['first'], p['drops'], p['missing'], p['over']), (True, 4, 3, True))
        p = self.up._period_missing(db, UID, T0 + timedelta(days=10))
        self.assertEqual((p['first'], p['drops'], p['missing'], p['over']), (False, 8, 1, False))
        db.close()


if __name__ == '__main__':
    unittest.main()
