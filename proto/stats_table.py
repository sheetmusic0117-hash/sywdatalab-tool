"""詞條名稱與五星副詞條檔位表。

名稱來自語言包（proto/lang/），檔位表與網頁 engine.js 相同（第七～第十檔）。
"""
from itertools import combinations_with_replacement

import lang

# id: (各語言寫法…)：取自語言包（proto/lang/*.json）的聯集
SUB_NAMES = lang.table('stats')

# 名稱 + 是否百分比 → 詞條 id
def sub_id(name, pct):
    for sid, names in SUB_NAMES.items():
        if name in names:
            if sid in ('hp', 'atk', 'def') and pct:
                return sid + 'p'
            return sid
    return None

TIERS = {
    'hp':   [209.13, 239.00, 268.88, 298.75],
    'atk':  [13.62, 15.55, 17.51, 19.45],
    'def':  [16.20, 18.52, 20.83, 23.15],
    'em':   [16.32, 18.65, 20.98, 23.31],
    'hpp':  [4.08, 4.66, 5.25, 5.83],
    'atkp': [4.08, 4.66, 5.25, 5.83],
    'defp': [5.10, 5.83, 6.56, 7.29],
    'er':   [4.53, 5.18, 5.83, 6.48],
    'cr':   [2.72, 3.11, 3.50, 3.89],
    'cd':   [5.44, 6.22, 6.99, 7.77],
}
PCT = {'hpp', 'atkp', 'defp', 'er', 'cr', 'cd'}

SLOTS = lang.table('slots')

def slot_id(text):
    for sid, names in SLOTS.items():
        if any(n in text for n in names):
            return sid
    return None


def decompose(sid, value, max_k=6):
    """回傳所有可能的命中次數 k（數值四捨五入到遊戲顯示精度後吻合）。"""
    tiers = TIERS[sid]
    pct = sid in PCT
    out = []
    for k in range(1, max_k + 1):
        for combo in combinations_with_replacement(range(4), k):
            s = sum(tiers[t] for t in combo)
            # 表中檔位已四捨五入，留一點誤差（與 engine.js 相同）
            tol = (0.05 if pct else 0.5) + 0.006 * k
            if abs(s - value) <= tol:
                out.append(k)
                break
    return out


# 主詞條：id → 名稱（副詞條的七種＋治療、物理與七元素傷害加成）
MAIN_NAMES = {**SUB_NAMES, **lang.table('mains')}

# 五星 +0 主詞條數值
MAIN_BASE5 = {'hp': 717, 'atk': 47, 'hpp': 7.0, 'atkp': 7.0, 'defp': 8.7, 'em': 28, 'er': 7.8,
              'cr': 4.7, 'cd': 9.3, 'heal': 5.4, 'phys': 8.7,
              **{e: 7.0 for e in ('pyro', 'hydro', 'electro', 'cryo', 'anemo', 'geo', 'dendro')}}


def edit_distance(a, b):
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def fuzzy(text, table):
    """在封閉詞彙中找最接近的 id。OCR 常把繁體字讀成簡體或日文字形，差一兩個字仍可對上。
    比之前先把簡繁異體字換成同一種寫法（lang.fold）：模型讀出簡繁混雜的字時才不會在兩個詞之間同分。"""
    best, best_d = None, 99
    ft = lang.fold(text)
    for sid, names in table.items():
        for n in names:
            d = edit_distance(ft, lang.fold(n))
            if d < best_d:
                best, best_d = sid, d
    limit = max(1, len(text) // 3)
    return best if best_d <= limit else None
