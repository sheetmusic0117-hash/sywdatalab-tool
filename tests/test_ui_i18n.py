"""工具介面語言（簡中／繁中／英文）的檢查。執行：python -m unittest discover -s tests"""
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'proto'))
import i18n  # noqa: E402
import report  # noqa: E402

DATA = {'generated': 'x', 'sources': [], 'uids': [], 'artifacts': [], 'records': [], 'icons': {}, 'names': {}}


class UiI18n(unittest.TestCase):
    def test_pages_render(self):
        for lang in i18n.LANGS:
            html = report.render_page(DATA, lang)
            self.assertIn(f'<html lang="{lang}">', html)
            for ph in ('__UILANG__', '__SVMAP__', '__PRIVACY__', '__HOME__', '__DATA__'):
                self.assertNotIn(ph, html)

    def test_english_has_no_untranslated_ui(self):
        """英文頁面：除了註解、i18n:keep 的行、人名與檔名，不應該還有中文。"""
        html = report.render_page(DATA, 'en')
        allowed = ('聖遺物統計工具.exe', '啟動統計工具.bat', '一個杯子', '天才沫大王', '不要再吃了(悲', '获得／獲得', '繁體中文', '简体中文')
        in_block = False
        for line in html.split('\n'):
            t = line.strip()
            if in_block:
                in_block = '*/' not in t
                continue
            if t.startswith('/*') and '*/' not in t:
                in_block = True
                continue
            if 'i18n:keep' in line or t.startswith('//') or t.startswith('/*') or t.startswith('const SVMAP'):
                continue
            t = re.sub(r'\s//\s.*$', '', t)
            t = re.sub(r'/\*.*?\*/', '', t)
            for a in allowed:
                t = t.replace(a, '')
            self.assertIsNone(re.search(r'[一-鿿]', t), line[:160])

    def test_server_values(self):
        self.assertEqual(i18n.sv('記錄中', 'en'), 'Recording')
        self.assertEqual(i18n.sv('已找到（2560×1440）', 'en'), 'Found (2560×1440)')
        self.assertEqual(i18n.sv('記錄中', 'zh-Hant'), '記錄中')
        self.assertEqual(i18n.sv('連不上伺服器（URLError），稍後自動重試', 'zh-Hans'), '连不上服务器（URLError），稍后自动重试')
        self.assertEqual(i18n.tr('開啟主畫面', 'en'), 'Open main page')


if __name__ == '__main__':
    unittest.main()
