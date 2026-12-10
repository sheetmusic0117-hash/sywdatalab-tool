"""讀測試畫面（test_screens.py 與產生預期結果共用）。檔名開頭決定種類：card／reward／panel／detail。"""
import os
import sys

import cv2
import numpy as np

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, os.path.join(ROOT, 'proto'))

from scan_video import find_card, read_card  # noqa: E402
from parse import parse_card  # noqa: E402
from panel import read_panel, read_detail  # noqa: E402
from reward import reward_tiles, read_reward, five_star_artifacts  # noqa: E402

FIX = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fixtures')


def load(path):
    return cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_COLOR)


def fixtures():
    """[(語言, 檔名, 路徑)]"""
    out = []
    if not os.path.isdir(FIX):          # 公開版不含遊戲截圖（tests/fixtures 不公開）
        return out
    for code in sorted(os.listdir(FIX)):
        d = os.path.join(FIX, code)
        if os.path.isdir(d):
            out += [(code, f, os.path.join(d, f)) for f in sorted(os.listdir(d)) if f.endswith('.jpg')]
    return out


def subs(xs, count=False):
    return [[x['stat'], x['value']] + ([x.get('count')] if count else [x.get('pending', False)]) for x in xs]


def read(ocr, name, img, crops=None):
    """回傳 (摘要 dict, 讀到的全部文字)。摘要只放要比對的欄位。
    crops：給一個 list 時放進判斷語言用的文字行小圖（詳情卡各行、強化／重塑面板各行），跟引擎一樣。"""
    kind = name.split('_')[0]
    if kind == 'card':
        x0, y0, x1, y1, stars = find_card(img)
        lines = read_card(ocr, img[y0:y1, x0:x1], crops_out=crops)
        a = parse_card(lines)
        text = ''.join(t for _, _, t, _ in lines)
        if a is None:
            return None, text
        from reward import match_piece
        hit = match_piece(a['name'])
        return {'stars': stars, 'slot': a['slot'], 'main': a['main_id'], 'main_value': a['main_value'], 'level': a['level'],
                'piece': hit[2] if hit else None, 'subs': subs(a['subs']), 'elixir': a['elixir']}, text
    if kind == 'reward':
        info = read_reward(ocr, img, reward_tiles(img))
        text = info['title'] + info['buttons'] + ''.join(x.get('label_first', x['label']) for x in info['items'])
        return {'kind': info['kind'], 'five': [x['piece'][2] for x in five_star_artifacts(info)]}, text
    if kind == 'panel':
        lines = []
        s = read_panel(ocr, img, crops_out=lines)
        if s is None:
            return None, ''
        if crops is not None and s['tab'] in ('enhance', 'reshape'):
            crops.extend(lines)
        return {'tab': s['tab'], 'level': s['main']['level'], 'main_value': s['main']['value'],
                'subs': subs(s['subs'], count=True)}, s['raw']
    if kind == 'detail':
        s = read_detail(ocr, img)
        if s is None:
            return None, ''
        return {'level': s['main']['level'], 'main': s['main']['id_guess'], 'slot': s['slot'],
                'subs': subs(s['subs'], count=True)}, (s.get('name') or '')
    raise ValueError(name)
