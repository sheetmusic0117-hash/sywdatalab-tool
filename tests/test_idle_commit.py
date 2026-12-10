"""停在強化頁不動也要寫入紀錄（2026-12-10：強化完停在強化頁 8 分鐘，紀錄要等離開強化頁才出現）。
執行：python -m unittest discover -s tests"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, 'app'), os.path.join(ROOT, 'proto')]
import engine  # noqa: E402


class NowWorker:
    """馬上執行工作（取代背景讀字執行緒）。"""
    def submit(self, fn, kind=''):
        fn(None)


class Sink:
    def __init__(self):
        self.events = []

    def events_(self, ev):
        self.events += ev


def make():
    e = object.__new__(engine.Engine)
    e.log = lambda m: None
    e.worker = NowWorker()
    sink = Sink()
    e.sink = type('S', (), {'events': lambda self, ev: sink.events_(ev)})()
    e.snap_dir = None
    e._save_items = lambda items: None
    e._reset_upgrade()
    e.state, e.page_ok, e.entered_t = 'page', True, 0.0
    return e, sink


class IdleCommit(unittest.TestCase):
    def setUp(self):
        self.orig = engine.assemble
        engine.assemble = lambda items: [{'type': 'enhance', 'artifact': 'x', 'from_level': 0, 'to_level': 12,
                                          'steps': [1, 2]}] if items else []

    def tearDown(self):
        engine.assemble = self.orig

    def test_commit_after_idle_on_page(self):
        e, sink = make()
        e._start_burst(10.0)
        e.items.append({'kind': 'snap', 't': 10.5})
        e.last_badge = 29.0
        self.assertFalse(e._idle_commit_due(29.0))           # 還沒滿 20 秒
        e.last_badge = 30.5
        self.assertTrue(e._idle_commit_due(30.5))
        e._end_session(30.5, keep_page=True)
        self.assertEqual(len(sink.events), 1)                 # 寫入了
        self.assertEqual((e.state, e.page_ok, e.session_steps, e.items), ('page', True, 0, []))   # 還在強化頁，新的一段
        e.last_badge = 80.0
        self.assertFalse(e._idle_commit_due(80.0))           # 新的一段沒強化過：不再寫
        e._start_burst(81.0)                                  # 接著再強化：新的一段
        e.items.append({'kind': 'snap', 't': 81.5})
        e.last_badge = 101.5
        e._end_session(101.5)                                 # 之後離開強化頁
        self.assertEqual(len(sink.events), 2)
        self.assertEqual(e.state, 'idle')

    def test_not_while_busy(self):
        e, _ = make()
        e._start_burst(10.0)
        e.last_badge = 40.0
        e.dialog_done = True                                  # 確認框還開著
        self.assertFalse(e._idle_commit_due(40.0))
        e.dialog_done = False
        e.choice = {'kind': 'reshape_choice'}                 # 重塑選擇畫面
        self.assertFalse(e._idle_commit_due(40.0))
        e.choice = None
        e.last_badge = 35.0                                   # W/S 圖示被蓋住（素材格子）
        self.assertFalse(e._idle_commit_due(40.0))
        e.page_ok = False                                     # 還沒確認是強化頁
        e.last_badge = 40.0
        self.assertFalse(e._idle_commit_due(40.0))


if __name__ == '__main__':
    unittest.main()
