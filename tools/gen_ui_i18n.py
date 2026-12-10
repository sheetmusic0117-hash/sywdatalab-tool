"""產生 proto/data/ui_i18n.json：統計工具介面的簡中與英文對照（2026-12-09）。

    python tools/gen_ui_i18n.py

簡中：每段中文用 OpenCC（tw2sp）轉換；英文：tools/ui_en.py。
會列出頁面上還沒有英文的中文（註解不算），有缺就結束碼 1。
（需要 pip install opencc）
"""
import json
import os
import re
import sys

import opencc

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'proto'))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import i18n  # noqa: E402
import report  # noqa: E402
import ui_en  # noqa: E402

# 簡中也保持原樣的字（檔名等）
KEEP = ['聖遺物統計工具.exe', '啟動統計工具.bat', '获得／獲得']
_cc = opencc.OpenCC('tw2sp')


def hans(text):
    # 佔位用私用區字元：OpenCC 遇到 \x00 會當成字串結尾，後面整段消失（2026-12-09「请双击「」）
    for i, k in enumerate(KEEP):
        text = text.replace(k, chr(0xE000 + i))
    text = _cc.convert(text)
    for i, k in enumerate(KEEP):
        text = text.replace(chr(0xE000 + i), k)
    return text


def code_lines(src):
    """要翻譯的行：去掉註解行、行尾註解、i18n:keep 的行。"""
    out = []
    in_block = False
    for line in src.split('\n'):
        t = line.strip()
        if in_block:
            in_block = '*/' not in t
            continue
        if t.startswith('/*'):
            in_block = '*/' not in t
            continue
        if t.startswith('//') or t.startswith('#') or 'i18n:keep' in line:
            continue
        out.append(re.sub(r'\s//\s.*$', '', line))
    return out


def sv_hans_re(pattern):
    """把 SV_RE 的比對式換成簡中的替換字串：(…) 依序換成 $1、$2。"""
    n = [0]

    def g(_):
        n[0] += 1
        return f'${n[0]}'
    return hans(re.sub(r'\((?:\\d\+|\.\*)\)', g, pattern).replace('\\', ''))


def main():
    page = report.PAGE
    lines = code_lines(page)
    segs = sorted({m.group(0) for line in lines for m in i18n.SEG.finditer(line)})

    # 英文：檢查缺的
    en_page = page
    for a, b in ui_en.PHRASES:
        if a not in en_page:
            print('PHRASE 找不到：', a[:80])
        en_page = en_page.replace(a, b)
    missing = sorted({m.group(0) for line in code_lines(en_page) for m in i18n.SEG.finditer(line)} - set(ui_en.SEGS))
    for s in missing:
        print('缺英文：', s)

    all_segs = {m.group(0) for line in page.split('\n') for m in i18n.SEG.finditer(line)}
    out = {
        'zh-Hans': {
            'phrases': [['"Microsoft JhengHei", "PingFang TC"', '"Microsoft YaHei", "PingFang SC"']],
            'segs': {s: hans(s) for s in sorted(all_segs) if hans(s) != s},
            'sv': {'exact': {k: hans(k) for k in ui_en.SV if hans(k) != k},
                   're': [[p, sv_hans_re(p)] for p, _ in ui_en.SV_RE]},
            'py': {k: hans(k) for k in ui_en.PY if hans(k) != k},
        },
        'en': {
            'phrases': [list(x) for x in ui_en.PHRASES],
            'segs': ui_en.SEGS,
            'sv': {'exact': ui_en.SV, 're': [list(x) for x in ui_en.SV_RE]},
            'py': ui_en.PY,
        },
    }
    path = os.path.join(ROOT, 'proto', 'data', 'ui_i18n.json')
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(out, f, ensure_ascii=False, indent=0)
    print(f'寫入 {path}：頁面中文 {len(segs)} 段，英文缺 {len(missing)} 段')
    return 1 if missing else 0


if __name__ == '__main__':
    sys.exit(main())
