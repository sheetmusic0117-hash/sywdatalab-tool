"""語言包的結構與語言判斷（不用 OCR，很快）。

執行：python -m unittest discover -s tests   （在 統計工具 資料夾）
"""
import os
import sys
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, os.path.join(ROOT, 'proto'))

import lang  # noqa: E402
from stats_table import SUB_NAMES, MAIN_NAMES, SLOTS, TIERS, MAIN_BASE5, fuzzy  # noqa: E402
from reward import match_piece  # noqa: E402


class PackShape(unittest.TestCase):
    def test_packs_loaded(self):
        self.assertEqual(lang.codes()[0], 'zh-Hans')
        self.assertIn('zh-Hant', lang.codes())

    def test_same_keys(self):
        ref = lang.get('zh-Hans').d
        for code, p in lang.PACKS.items():
            for kind in ('stats', 'mains', 'slots'):
                self.assertEqual(list(p.d[kind]), list(ref[kind]), f'{code} {kind}')
            self.assertEqual(set(p.d['text']), set(ref['text']), code)

    def test_ids_match_tables(self):
        self.assertEqual({k[:-1] if k in ('hpp', 'atkp', 'defp') else k for k in TIERS}, set(SUB_NAMES))
        self.assertTrue({k[:-1] if k in ('hpp', 'atkp', 'defp') else k for k in MAIN_BASE5} <= set(MAIN_NAMES))
        self.assertEqual(set(SLOTS), {'flower', 'plume', 'sands', 'goblet', 'circlet'})

    def test_regexes_have_one_group(self):
        for key in ('dialog_pair_re', 'dialog_dust_re', 'guarantee_re'):
            for r in lang.regexes(key):
                self.assertEqual(r.groups, 1, r.pattern)

    def test_model_declared(self):
        for code, p in lang.PACKS.items():
            name = p.ocr_cfg.get('rec_model')
            if name:
                self.assertTrue(p.ocr_cfg.get('rec_model_sha256'), code)
                self.assertTrue(p.ocr_cfg.get('rec_model_url'), code)


class Matching(unittest.TestCase):
    def test_fuzzy_both_scripts(self):
        # 繁體畫面上簡中模型常見的讀法（見實作計畫）
        cases = {'暴擊率': 'cr', '暴率': 'cr', '防力': 'def', '防禦力': 'def', '防架力': 'def', '攻撃力': 'atk',
                 '暴击伤害': 'cd', '元素充能效率': 'er'}
        for text, want in cases.items():
            self.assertEqual(fuzzy(text, SUB_NAMES), want, text)
        self.assertEqual(fuzzy('風元素傷害加成', MAIN_NAMES), 'anemo')
        self.assertEqual(fuzzy('风元素伤害加成', MAIN_NAMES), 'anemo')
        self.assertEqual(fuzzy('风元素傷害加成', MAIN_NAMES), 'anemo')   # 簡中模型讀繁體畫面（舊版會判成火元素）

    def test_pieces_canonical(self):
        # 任何語言的寫法都回傳簡中名稱（資料庫只存簡中）
        self.assertEqual(match_piece('角鬥士的留戀')[2], '角斗士的留恋')
        self.assertEqual(match_piece('角斗士的留恋')[2], '角斗士的留恋')
        self.assertEqual(match_piece('角門士的留戀')[2], '角斗士的留恋')        # 讀錯一個字
        self.assertEqual(match_piece("Gladiator's Nostalgia")[2], '角斗士的留恋')
        self.assertEqual(match_piece('流離者的晶淚')[2], match_piece('流离者的晶泪')[2])
        self.assertIsNone(match_piece('摩拉'))

    def test_every_language_has_every_piece(self):
        sets = lang.sets()
        self.assertTrue(sets)
        for s in sets:
            for code in lang.codes():
                if code == lang.DEFAULT:
                    continue
                n = s['names'][code]
                self.assertEqual(set(n['pieces']), set(s['pieces']), f"{s['id']} {code}")

    def test_canonical_slot(self):
        self.assertEqual(lang.canonical_slot('sands'), '时之沙')


class Detection(unittest.TestCase):
    def test_script_chars(self):
        hans, hant = lang.get('zh-Hans').script, lang.get('zh-Hant').script
        self.assertTrue(hans and hant)
        self.assertFalse(hans & hant)
        self.assertEqual(lang.probe(['暴击伤害']), {'zh-Hans': 2, 'zh-Hant': 0})
        self.assertEqual(lang.probe(['元素傷害加成']), {'zh-Hans': 0, 'zh-Hant': 1})
        self.assertEqual(lang.probe(['+20', '生命值']), {})

    def test_detector_needs_agreement(self):
        d = lang.Detector()
        hant = {'zh-Hans': 6, 'zh-Hant': 12}       # 簡中模型讀繁體畫面：簡繁混雜，繁體專用字約 2 倍（實測）
        d.feed(hant)
        d.feed(hant)
        self.assertIsNone(d.verdict())              # 還不到 3 次
        d.feed(hant)
        self.assertEqual(d.verdict(), 'zh-Hant')
        d.feed({'zh-Hans': 20, 'zh-Hant': 0})
        self.assertIsNone(d.verdict())              # 最近 3 次不一致

    def test_detector_ignores_weak_evidence(self):
        d = lang.Detector()
        for scores in ({'zh-Hans': 3, 'zh-Hant': 4}, {'zh-Hans': 0, 'zh-Hant': 2}, {'zh-Hans': 0, 'zh-Hant': 1}):
            self.assertIsNone(d.feed(scores))
        self.assertIsNone(d.verdict())
        self.assertIsNone(d.feed({}))

    def test_same_model(self):
        self.assertEqual(lang.same_model('zh-Hans', 'zh-Hant'), lang.get('zh-Hant').model == lang.get('zh-Hans').model)

if __name__ == '__main__':
    unittest.main()
