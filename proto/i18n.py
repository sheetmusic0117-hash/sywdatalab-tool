"""工具介面語言（2026-12-09）：zh-Hant（原文）、zh-Hans、en。

頁面原文（report.PAGE）與 Python 端文字都是繁中；其他語言查 data/ui_i18n.json（由 tools/gen_ui_i18n.py 產生）。
頁面的翻譯：先整段換 phrases，再把每一段中文（SEG）逐段查表；有「i18n:keep」的行不翻（例如要和工具傳來的原文比對的地方）。
"""
import json
import os
import re

LANGS = ('zh-Hans', 'zh-Hant', 'en')
DEFAULT = 'zh-Hant'
CJK = r'　-〿一-鿿＀-￯'
# 一段中文：中文開頭、中文結尾，中間不跨過引號、<>、${} 與換行
SEG = re.compile(rf"[{CJK}](?:[^'\"`<>{{}}$\n]*[{CJK}])?[）」】]?")
_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data', 'ui_i18n.json')
# 網站上對應語言的頁面
_SITE = {'zh-Hans': ('', ''), 'zh-Hant': ('zh-Hant.html', 'zh-Hant.html'), 'en': ('en.html', 'en.html')}
_table = None
_pages = {}


def norm(lang):
    return lang if lang in LANGS else DEFAULT


def system_lang():
    """沒設定過介面語言時，依 Windows 顯示語言：簡中地區用簡體、港澳台用繁體、其他用英文。"""
    try:
        import ctypes
        lid = ctypes.windll.kernel32.GetUserDefaultUILanguage()
    except Exception:
        return DEFAULT
    if lid & 0x3ff != 0x04:          # 不是中文
        return 'en'
    return 'zh-Hans' if lid in (0x0804, 0x1004) else 'zh-Hant'


def _load():
    global _table
    if _table is None:
        try:
            with open(_PATH, encoding='utf-8') as f:
                _table = json.load(f)
        except Exception:
            _table = {}
    return _table


def tr(text, lang):
    """Python 端的文字（狀態視窗、系統匣、通知）。找不到就用原文。"""
    lang = norm(lang)
    if lang == DEFAULT:
        return text
    return _load().get(lang, {}).get('py', {}).get(text, text)


def sv(text, lang):
    """工具程式產生的狀態、錯誤文字（和網頁的 SV() 同一張表）。"""
    lang = norm(lang)
    if lang == DEFAULT or text is None:
        return text
    t = _load().get(lang, {}).get('sv', {})
    if text in t.get('exact', {}):
        return t['exact'][text]
    for pat, to in t.get('re', []):
        m = re.fullmatch(pat, text)
        if m:
            return re.sub(r'\$(\d)', lambda g: sv(m.group(int(g.group(1))), lang), to)
    return text


def translate(src, lang):
    lang = norm(lang)
    if lang == DEFAULT:
        return src
    t = _load().get(lang)
    if not t:
        return src
    for a, b in t.get('phrases', []):
        src = src.replace(a, b)
    segs = t.get('segs', {})
    sub = lambda m: segs.get(m.group(0), m.group(0))
    return '\n'.join(line if 'i18n:keep' in line else SEG.sub(sub, line) for line in src.split('\n'))


def page(src, lang):
    """report.PAGE → 指定語言的頁面（快取）。"""
    lang = norm(lang)
    key = (lang, len(src), hash(src))
    if key not in _pages:
        sv = _load().get(lang, {}).get('sv') if lang != DEFAULT else None
        priv, home = _SITE[lang]
        _pages[key] = (translate(src, lang).replace('__UILANG__', lang)
                       .replace('__SVMAP__', json.dumps(sv or {'exact': {}, 're': []}, ensure_ascii=False))
                       .replace('__PRIVACY__', priv).replace('__HOME__', home))
    return _pages[key]
