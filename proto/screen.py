"""目前在哪個介面：讀右下角按鈕的文字（2026-12-01，依使用者整理的「動作」截圖）。

右下角按鈕（以畫面高 H 為單位，從右緣與上緣量）：
- 準備（角色的聖遺物清單）：左鈕「装备／卸下／替换」、右鈕「强化／重塑」，R、F 按鍵提示
- 進行（強化頁、重塑頁）：只剩一個加大的「强化／重塑」按鈕，左邊有「需要 …」
  （打開詳情、跳出確認框時整個畫面變暗，但文字還在；強化結果動畫時「需要」可能暫時不見）
- 背包：「强化」「使用」；合成台：「还圣奥迹」；祝聖之霜：「进行定义」；角色介面：「快速装备」「上限突破」…
每個按鈕位置只辨識不偵測；按鈕外觀（正規化後的縮圖）沒變就沿用上次的結果，所以多半不用真的讀字。
按鈕上的字來自語言包（proto/lang/），所有語言的寫法都認得。
"""
import cv2
import numpy as np

import lang

# 各個按鈕文字的位置（從右緣 r0～r1、高度 y0～y1，以 H 為單位；1920×1080 量得）
SLOTS = {
    'need': (0.700, 0.635, 0.926, 0.962),    # 進行頁：「需要」
    'prog': (0.200, 0.125, 0.924, 0.964),    # 進行頁：加大的「强化／重塑」
    'prep_l': (0.372, 0.298, 0.914, 0.952),  # 準備：左鈕「装备／卸下／替换」
    'prep_r': (0.168, 0.098, 0.914, 0.952),  # 準備：右鈕「强化／重塑」
    'bag': (0.240, 0.168, 0.922, 0.962),     # 背包：「强化／使用」
    'wide': (0.320, 0.090, 0.922, 0.962),    # 合成台「还圣奥迹」、祝聖之霜「进行定义」、角色「上限突破」
}
PAGE = ('enhance', 'reshape')                  # 強化頁、重塑頁（進行）
ELSEWHERE = ('prep_enhance', 'prep_reshape', 'character', 'synth', 'elixir', 'bag_enhance', 'bag_use')   # 確定不在強化／重塑頁
NAMES = {'enhance': '強化頁', 'reshape': '重塑頁', 'prep_enhance': '強化準備', 'prep_reshape': '重塑準備',
         'character': '角色介面', 'synth': '合成台', 'elixir': '祝聖之霜定義', 'bag_enhance': '背包', 'bag_use': '背包（道具）'}


def crops(frame):
    H, W = frame.shape[:2]
    return {k: frame[int(y0 * H):int(y1 * H), max(0, int(W - r0 * H)):int(W - r1 * H)]
            for k, (r0, r1, y0, y1) in SLOTS.items()}


def _w(key):
    return tuple(lang.words(key))


# 按鈕上的字（所有語言包的聯集，見 proto/lang/）
ENH, RES, NEED = _w('btn_enhance_chars'), _w('btn_reshape_chars'), _w('btn_need_chars')
ENH_FULL, RES_FULL = _w('btn_enhance'), _w('btn_reshape')
QUICK, EQUIP = _w('btn_quick'), _w('btn_equip_chars')
SYNTH, ELIXIR, ASCEND, USE = _w('btn_synth'), _w('btn_elixir'), _w('btn_ascend'), _w('btn_use')


def classify(t):
    """t：{槽位: 辨識出的文字} → 介面標籤或 None（看不出來）。"""
    has = lambda k, *ws: any(w in t.get(k, '') for w in ws)
    quick = has('prep_l', *QUICK)
    prep_left = has('prep_l', *EQUIP) and not quick
    # 進行頁：加大的按鈕完整落在 prog 位置（背包的「强化」鈕較小、較靠左，prog 只讀到半個字）。
    # 還沒放素材時按鈕是灰的、也沒有「需要」，所以「需要」只當輔助
    prog_full_enh = has('prog', *ENH_FULL)
    bag_full = has('bag', *ENH_FULL, *USE)
    if not prep_left and not quick:
        if has('prog', *RES_FULL) or (has('need', *NEED) and has('prog', *RES)):
            return 'reshape'
        if (prog_full_enh and not bag_full) or (has('need', *NEED) and has('prog', *ENH)):
            return 'enhance'
    if prep_left:
        # 準備：角色的聖遺物清單。右鈕的位置依左鈕的字數略有不同，兩個位置都看
        if has('prep_r', *RES) or has('prog', *RES):
            return 'prep_reshape'
        if has('prep_r', *ENH) or has('prog', *ENH):
            return 'prep_enhance'
    if has('wide', *SYNTH):
        return 'synth'
    if has('wide', *ELIXIR):
        return 'elixir'
    if quick or has('wide', *ASCEND):
        return 'character'
    if has('bag', *USE):
        return 'bag_use'
    if has('bag', *ENH):
        return 'bag_enhance'
    return None


def page_alive(t):
    """強化／重塑頁的加大按鈕還在（強化結果動畫時「需要」可能暫時不見）。"""
    w = t.get('prog', '')
    return any(x in w for x in ENH_FULL + RES_FULL) and not t.get('prep_l')


def read_slots(ocr, cs):
    """cs：crops() 的結果。一次辨識全部槽位（只辨識不偵測）→ (標籤, {槽位: 文字})。"""
    rec, _ = ocr.text_rec(list(cs.values()))
    t = {k: (txt if sc > 0.4 else '') for k, (txt, sc) in zip(cs.keys(), rec)}
    return classify(t), t


def slot_signature(cs):
    """各槽位的外觀指紋（16×4 灰階、正規化、粗量化）：畫面變暗時不變；同樣的按鈕不用重讀。"""
    parts = []
    for k in SLOTS:
        c = cs[k]
        if c.size == 0:
            parts.append(b'')
            continue
        g = cv2.resize(cv2.cvtColor(c, cv2.COLOR_BGR2GRAY), (16, 4), interpolation=cv2.INTER_AREA).astype(np.float32)
        sd = g.std()
        parts.append(b'flat' if sd < 6 else (np.clip((g - g.mean()) / sd, -2, 2) * 1.5).round().astype(np.int8).tobytes())
    return b'|'.join(parts)
