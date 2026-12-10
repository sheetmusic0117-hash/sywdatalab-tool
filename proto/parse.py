"""把詳情卡的 OCR 結果轉成聖遺物資料。"""
import re

import lang
from stats_table import SUB_NAMES, MAIN_NAMES, MAIN_BASE5, slot_id, decompose, fuzzy

# 「·暴击率+3.1%」「暴擊傷害+7.8%（待啟動）」
SUB_RE = re.compile(r'^[^\w一-鿿]*([^\d+＋?]+?)\s*[+＋]\s*([\d,]+(?:\.\d+)?)(%?)\s*(.*)$')
LEVEL_RE = re.compile(r'^[+＋](\d{1,2})$')
# 語言包裡的固定文字（所有語言的聯集）
ELIXIR = tuple(lang.words('elixir'))       # 祝聖之霜定製的標記
PENDING = tuple(lang.words('pending'))     # 「待激活」：OCR 常讀錯後半，只看開頭
SET_2PC = tuple(lang.words('set_2pc'))     # 套裝效果「2件套」那一行


def parse_card(lines):
    """lines: [(y, x, text, score)]，已依 y 排序。回傳 dict 或 None。"""
    art = {'name': None, 'slot': None, 'main': None, 'main_value': None,
           'level': None, 'subs': [], 'set': None, 'elixir': False, 'warnings': []}
    texts = [t for _, _, t, _ in lines]
    if not texts:
        return None

    slot_idx = None
    for i, t in enumerate(texts):
        s = slot_id(t)
        if s:
            art['slot'], slot_idx = s, i
            break
    if slot_idx is None:
        return None
    # 名稱在部位的前一行；更上面可能混進背景格子的文字（例如選擇列表的「+18」）
    art['name'] = texts[slot_idx - 1] if slot_idx > 0 else None

    # 主詞條：部位之後第一個「名稱」行與第一個「數值」行
    for t in texts[slot_idx + 1: slot_idx + 5]:
        if art['main'] is None and not re.search(r'\d', t):
            art['main'] = t
        elif art['main'] is not None and re.fullmatch(r'[\d,]+(\.\d+)?%?', t):
            art['main_value'] = t
            break

    for t in texts[slot_idx + 1:]:
        if any(w in t for w in ELIXIR):
            art['elixir'] = True
        m = LEVEL_RE.match(t)
        if m and art['level'] is None:
            art['level'] = int(m.group(1))
            continue
        m = SUB_RE.match(t)
        if m and art['level'] is not None:
            name, num, pct, rest = m.groups()
            sid = fuzzy(name.strip(), SUB_NAMES)
            if sid is None:
                continue
            if sid in ('hp', 'atk', 'def') and pct:
                sid += 'p'
            val = float(num.replace(',', ''))
            pending = any(w in rest for w in PENDING)  # 待激活／待啟動，OCR 常讀錯後半
            ks = decompose(sid, val)
            if not ks:
                art['warnings'].append(f'{sid}={val} 不在檔位表內')
            art['subs'].append({'stat': sid, 'value': val, 'pending': pending, 'k': ks})
        if any(w in t for w in SET_2PC) and art['set'] is None:
            # 套裝名在「2件套」前一行，格式像「千岩牢固：(4)」或「千岩牢固」
            i = texts.index(t)
            if i > 0:
                art['set'] = re.sub(r'\s*([\(（]\d[\)）])?\s*[:：]?\s*([\(（]\d[\)）])?\s*$', '', texts[i - 1]).strip()

    # 主詞條：名稱模糊比對成 id，+0 時用數值表檢查
    mid = {'flower': 'hp', 'plume': 'atk'}.get(art['slot']) or (fuzzy(art['main'], MAIN_NAMES) if art['main'] else None)
    mv = art['main_value']
    if mid in ('hp', 'atk', 'def') and art['slot'] not in ('flower', 'plume'):
        mid += 'p'  # 沙杯冠的生命／攻擊／防禦主詞條一定是百分比
    art['main_id'] = mid
    if art['level'] == 0 and mid in MAIN_BASE5:
        try:
            ok = abs(float(str(mv).replace(',', '').rstrip('%')) - MAIN_BASE5[mid]) < 1e-6
        except ValueError:
            ok = False
        if not ok:
            # +0 的主詞條數值由部位與主詞條決定，可以直接補正，但留下紀錄
            art['warnings'].append(f'主詞條數值 OCR 為 {mv}，已依 +0 表修正為 {MAIN_BASE5[mid]}')
            art['main_value'] = f"{MAIN_BASE5[mid]}{'%' if isinstance(MAIN_BASE5[mid], float) else ''}"

    if art['level'] is None or len(art['subs']) < 3:
        return None
    if len(art['subs']) > 4:
        art['warnings'].append('副詞條超過 4 條')
    art['init_subs'] = 3 if any(s['pending'] for s in art['subs']) else (
        len(art['subs']) if art['level'] == 0 else None)
    return art


def key(art):
    """去重用：同一件聖遺物同一狀態。"""
    # 不含名稱：名稱 OCR 較不穩定，部位＋主詞條＋副詞條已足以區分
    return (art['slot'], art.get('main_id'), art['level'],
            tuple((s['stat'], s['value'], s['pending']) for s in art['subs']))
