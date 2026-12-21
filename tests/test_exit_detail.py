"""讀字排隊時，上一場的詳情頁在下一場離開之後才讀完，不能讓下一場的詳情頁被跳過。
2026-12-20：連續強化兩件，讀字落後約 3 分鐘，第二件 +20 的命中只有詳情頁拍得到，卻被當成讀過而跳過。
執行：python -m unittest discover -s tests"""
import os
import sys
import unittest
from unittest import mock

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, 'app'), os.path.join(ROOT, 'proto')]
import engine  # noqa: E402


class LateWorker:
    """工作先排著，最後才依序執行。"""
    def __init__(self):
        self.q = []

    def submit(self, fn, kind=''):
        self.q.append(fn)

    def drain(self):
        for fn in self.q:
            fn(None)


class ExitDetail(unittest.TestCase):
    def run_two(self, shots_each=1):
        e = object.__new__(engine.Engine)
        e.log = lambda m: None
        e.worker = LateWorker()
        e.snap_dir = e.shot_dir = None
        e._save_items = lambda items: None
        e._shot = lambda *a, **k: None
        e.screen, e.screen_t, e.alive_t, e.elsewhere_since = 'enhance', 0.0, -1e9, None
        e.card_box, e.card_find_t = None, -1e9
        got, reads = [], []
        e.sink = type('S', (), {'events': lambda self, ev: None})()
        frame = np.zeros((72, 128, 3), np.uint8)
        mask = np.ones((4, 4), bool)

        def read(ocr, f):
            reads.append(1)
            return {'tab': 'detail', 'main': {'level': 20}, 'subs': [1, 2, 3, 4]}

        with mock.patch.multiple(engine, header_orange=lambda f: False, has_choice=lambda f: False,
                                 panel_thumb=lambda f: (np.zeros((4, 4), np.int16), mask), read_detail=read,
                                 assemble=lambda items: got.append(items) or []):
            for t0 in (10.0, 40.0):                # 兩場：各強化過一次，W/S 圖示消失後看到詳情頁
                e._reset_upgrade()
                e.state, e.page_ok, e.entered_t, e.last_badge = 'page', True, t0, t0
                e.session_steps = 1
                for k in range(shots_each + 1):
                    e._upgrade(t0 + 0.5 + 0.4 * k, frame)
                e._end_session(t0 + 2.5)
            e.worker.drain()
        return got, reads

    def test_second_session_keeps_its_detail(self):
        got, _ = self.run_two()
        self.assertEqual([[i['t'] for i in items] for items in got], [[10.9], [40.9]])

    def test_read_once_per_session(self):
        got, reads = self.run_two(shots_each=3)
        self.assertEqual([len(items) for items in got], [1, 1])   # 同一場送了好幾張，讀到一張就不再讀
        self.assertEqual(len(reads), 2)


if __name__ == '__main__':
    unittest.main()
