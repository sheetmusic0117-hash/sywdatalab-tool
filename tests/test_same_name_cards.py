"""同一部位同名、只有數值不同的兩件要各讀一次；同一張卡回來看不重讀。
2026-12-25：合成台一次 10 件、活動獎勵一次好幾件，同名的第二件縮圖跟第一件太像，被當成「回到上一張」沒讀，
「沒點開」的比例因此異常地高。
執行：python -m unittest discover -s tests"""
import os
import sys
import unittest
from unittest import mock

import cv2
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, 'app'), os.path.join(ROOT, 'proto')]
import engine  # noqa: E402

H, W = 978, 496      # 1080p 的卡片大小


def card(subs):
    """米白卡片，副詞條四行深色字（位置同遊戲：卡片高度 0.46～0.58）。"""
    c = np.full((H, W, 3), (205, 225, 235), np.uint8)
    for i, s in enumerate(subs):
        cv2.putText(c, s, (40, int(0.47 * H) + 28 * i), cv2.FONT_HERSHEY_SIMPLEX, 0.62, (60, 60, 60), 1, cv2.LINE_AA)
    return c


A = card(['CRIT Rate+3.5%', 'HP+4.1%', 'CRIT DMG+5.4%', 'DEF+19'])
B = card(['CRIT Rate+3.5%', 'HP+4.1%', 'CRIT DMG+5.4%', 'DEF+18'])   # 同名同部位：只差一個數字


class Fade(np.ndarray):
    """淡入中的一格（只取樣一次）。"""


def fade(c, a):
    """卡片淡入：和暗色背景混合，透明度 a。"""
    return (c.astype(np.float32) * a + 30 * (1 - a)).astype(np.uint8).view(Fade)


def art(subs, slot='plume', level=0):
    return {'slot': slot, 'level': level, 'subs': [{'stat': k, 'value': v} for k, v in subs]}


class SameNameCards(unittest.TestCase):
    def test_text_signature(self):
        self.assertEqual(engine.text_diff(engine.card_text(A), engine.card_text(A.copy())), 0)
        self.assertGreater(engine.text_diff(engine.card_text(A), engine.card_text(B)), engine.SAME_TEXT)

    def run_cards(self, seq):
        e = object.__new__(engine.Engine)
        e.log = lambda m: None
        e.card_box, e.card_find_t, e.card_thumb_t = None, -1e9, -1e9
        e.card_prev = e.card_last = e.card_last_text = e.card_lock = e.lock_pending = e.card_retry = e.card_vis = None
        e.card_steady, e.card_seq, e.card_cur = False, 0, 0
        e.card_recent = engine.collections.deque(maxlen=6)
        e.card_prev_text, e.card_arts, e.card_alias = None, engine.collections.deque(maxlen=8), {}
        e._want_uid = lambda t, f: None
        jobs = []
        e._card_job = lambda seq, crop, *a, **k: jobs.append(seq)
        frame = np.zeros((1080, 1920, 3), np.uint8)
        cur = {}
        same_thumb = np.zeros((96, 64), np.int16)      # 縮圖完全一樣：只能靠副詞條文字分辨
        with mock.patch.multiple(engine, find_card=lambda f: None if cur['c'] is None else (700, 26, 700 + W, 26 + H, 5),
                                 card_locked=lambda f, b: False, card_thumb=lambda c: same_thumb):
            t = 0.0
            for c in seq:
                cur['c'] = c
                if c is not None:
                    frame[26:26 + H, 700:700 + W] = c
                for _ in range(1 if isinstance(c, Fade) else 6):
                    e._cards(t, frame)
                    t += 0.06
        return jobs

    def test_second_same_name_piece_is_read(self):
        self.assertEqual(self.run_cards([A, None, B]), [1, 2])

    def test_same_card_again_not_reread(self):
        self.assertEqual(self.run_cards([A, None, A, B, A]), [1, 2])


    def test_fade_in_not_reread_every_sample(self):
        """2026-12-26（危戰的獲得列表）：卡片淡入時文字每次取樣都在變，0.6.15 每次都當成新卡重讀。
        讀過之後要等文字停住才比；停住後最多再讀一次（讀字結果一樣的由 same_piece 合併）。"""
        seq = [fade(A, a) for a in (0.5, 0.6, 0.7, 0.8, 0.9)] + [A]
        self.assertLessEqual(len(self.run_cards(seq)), 2)


class SamePiece(unittest.TestCase):
    """讀字結果是不是同一件（2026-12-26 的三筆重複取得紀錄）。"""
    def test_read_variants_are_same(self):
        a = art([('defp', 6.6), ('cd', 7.8), ('cr', 3.9), ('def', 16)], 'circlet')
        self.assertTrue(engine.same_piece(a, art([('defp', 6.6), ('cd', 7.8), ('cr', 9), ('def', 16)], 'circlet')))   # 少讀一位數
        b = art([('cr', 2.7), ('def', 23), ('hpp', 5.8), ('cd', 7.8)])
        self.assertTrue(engine.same_piece(b, art([('cr', 2.75), ('def', 23), ('hpp', 5.8), ('cd', 7.8)])))           # 多讀一位數
        c = art([('er', 5.8), ('hp', 269), ('cr', 3.5), ('cd', 6.2)])
        self.assertTrue(engine.same_piece(c, art([('er', 5.8), ('hp', 269), ('cr', 3.5)])))                          # 少一行

    def test_different_pieces(self):
        c = art([('er', 5.8), ('hp', 269), ('cr', 3.5), ('cd', 6.2)])
        self.assertFalse(engine.same_piece(c, art([('er', 5.8), ('hp', 269), ('cr', 3.9), ('cd', 6.2)])))   # 差一個檔位
        self.assertFalse(engine.same_piece(c, art([('er', 5.8), ('hp', 239), ('cr', 3.5), ('cd', 6.2)])))
        self.assertFalse(engine.same_piece(c, art([('er', 5.8), ('hp', 269), ('cr', 3.5), ('atk', 16)])))   # 不同詞條
        self.assertFalse(engine.same_piece(c, art([('er', 5.8), ('hp', 269), ('cr', 3.5), ('cd', 6.2)], 'flower')))
        self.assertFalse(engine.same_piece(c, art([('er', 5.8), ('hp', 269), ('cr', 3.5), ('cd', 6.2)], level=4)))


if __name__ == '__main__':
    unittest.main()
