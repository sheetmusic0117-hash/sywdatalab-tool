"""真實畫面的回歸測試（簡中、繁中各一組，tests/fixtures/<語言>/，右下角 UID 已塗掉）。

- 每張畫面用它的語言包模型讀，結果要和 fixtures/expected.json 一樣（expected 已對照畫面人工確認）。
  簡中那組在改成語言包之前的程式讀出的結果也一樣（2026-12-04 比對過）。
- 語言判斷：預設模型讀出的字裡數各語言專用字，讀幾張之後要判斷出畫面的語言，中途也不能判斷成別的語言。

執行（要 OCR，約 2～4 分鐘）：python -m unittest tests.test_screens   （在 統計工具 資料夾）
語言包指定了自己的辨識模型時要先下載：python tools/fetch_models.py
"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import screens  # noqa: E402
import lang  # noqa: E402

_ocr = {}


def ocr(code):
    if code not in _ocr:
        _ocr[code] = lang.make_ocr(code, intra_op_num_threads=4, inter_op_num_threads=1)
    return _ocr[code]


@unittest.skipUnless(all(lang.has_model(c) for c in lang.codes()), '缺少辨識模型：python tools/fetch_models.py')
class Screens(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not os.path.isdir(screens.FIX):
            raise unittest.SkipTest('沒有測試用遊戲截圖（公開版不附 tests/fixtures）')
        with open(os.path.join(screens.FIX, 'expected.json'), encoding='utf-8') as f:
            cls.expected = json.load(f)
        cls.texts = {}            # (畫面語言, 模型語言) → [讀到的文字…]

    def test_read_with_own_model(self):
        for code, name, path in screens.fixtures():
            with self.subTest(f'{code}/{name}'):
                got, text = screens.read(ocr(code), name, screens.load(path))
                self.assertEqual(json.loads(json.dumps(got)), self.expected[f'{code}/{name}'])

    def test_detect(self):
        """引擎的做法：讀字時順便拿到的文字（詳情卡、獲得列表、強化／重塑面板；不用詳情頁），
        數各語言專用字（lang.probe，一定是預設模型讀的字）。讀幾張之後要判斷出畫面的語言，中途也不能判斷成別的語言。"""
        for screen_lang in lang.codes():
            with self.subTest(screen=screen_lang):
                d = lang.Detector()
                verdicts = []
                for code, name, path in screens.fixtures():
                    if code != screen_lang or name.startswith('detail'):
                        continue
                    _, text = screens.read(ocr(lang.DEFAULT), name, screens.load(path))
                    d.feed(lang.probe([text]))
                    verdicts.append(d.verdict())
                self.assertFalse([v for v in verdicts if v not in (None, screen_lang)], verdicts)
                self.assertEqual(verdicts[-1], screen_lang, verdicts)

if __name__ == '__main__':
    unittest.main()
