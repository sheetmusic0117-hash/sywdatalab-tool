"""套裝反查：OCR 漏字時（2026-12-09）。執行：python -m unittest discover -s tests"""
import itertools
import os
import sqlite3
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'proto'))
import store  # noqa: E402


def resolve(slot, pname, sname):
    db = sqlite3.connect(':memory:')
    db.execute('CREATE TABLE artifacts (id INTEGER PRIMARY KEY, slot TEXT, piece_name TEXT, set_name TEXT, set_id INTEGER)')
    db.execute('INSERT INTO artifacts (slot, piece_name, set_name) VALUES (?, ?, ?)', (slot, pname, sname))
    store.resolve_sets(db)
    return db.execute('SELECT set_id, piece_name FROM artifacts').fetchone()


class DroppedChars(unittest.TestCase):
    def test_real_case(self):
        self.assertEqual(resolve('goblet', '靈露的狂詩', '谐律想章'), (15035, '灵露倾洒的狂诗'))

    def test_never_wrong_set(self):
        """每個部位名稱（簡、繁）漏 1～2 個字：要嘛對到正確的套裝，要嘛對不到，絕不能對錯。"""
        wrong = []
        for st in store.load_sets():
            for slot, hans in st['pieces'].items():
                hant = st['names']['zh-Hant']['pieces'][slot]
                for name in {hans, hant}:
                    for k in (1, 2):
                        for drop in itertools.combinations(range(len(name)), k):
                            read = ''.join(c for i, c in enumerate(name) if i not in drop)
                            sid, _ = resolve(slot, read, None)
                            if sid is not None and sid != st['id']:
                                wrong.append((name, read, sid))
        self.assertEqual(wrong, [])

    def test_set_name_only(self):
        """部位名稱讀不到、只有套裝名稱漏字時也不能對錯。"""
        wrong = []
        for st in store.load_sets():
            for name in {st['name'], st['names']['zh-Hant']['name']}:
                for drop in itertools.combinations(range(len(name)), 2 if len(name) >= 5 else 1):
                    read = ''.join(c for i, c in enumerate(name) if i not in drop)
                    sid, _ = resolve('flower', None, read)
                    if sid is not None and sid != st['id']:
                        wrong.append((name, read, sid))
        self.assertEqual(wrong, [])


if __name__ == '__main__':
    unittest.main()
