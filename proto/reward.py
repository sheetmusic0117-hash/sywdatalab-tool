"""「獲得」列表（秘境結算、合成台產出…）：找出一排物品格子、判斷哪些是五星，讀格子下方的名稱與按鈕。

格子的樣子（16:9 錄屏量得，以畫面高度 H 為單位）：
- 方形格子寬約 0.115H，下緣有一條米白色數量列（高約 0.026H，中間印數量）。
- 格子底色＝稀有度：五星橘（R≈170 G≈110 B≈45）、四星紫、三星藍。
- 秘境結算：格子下方有名稱；底部有「退出秘境」「继续挑战」兩個按鈕。
- 合成台產出：格子下方沒有名稱；底部只有「确认」。
像素檢查每幀約 1 毫秒；讀字（名稱、按鈕）只在列表穩定時做一次。
"""
import os

import numpy as np

import lang

HERE = os.path.dirname(os.path.abspath(__file__))
BAND = (0.40, 0.70)          # 數量列可能出現的高度範圍
STRIP_H = (0.016, 0.036)     # 數量列高度
TILE_W = (0.095, 0.135)      # 格子寬度


def _light(px):
    # 米白數量列：亮、而且幾乎沒有顏色。看相對差異不看絕對亮度（有些電腦擷取的畫面整體偏暗，2026-12-02）
    px = px.astype(int)
    lo, hi = px.min(-1), px.max(-1)
    return (lo > 160) & (hi - lo < hi * 0.13)


def reward_tiles(frame):
    """回傳 [{'x0','x1','y0','y1','five'}...]（y0～y1 是數量列），找不到一排格子回傳 None。"""
    H, W = frame.shape[:2]
    top = int(BAND[0] * H)
    band = frame[top:int(BAND[1] * H):2, ::2]          # 隔行隔列取樣，夠用也快
    light = _light(band)
    rows = light.sum(1)
    hit = rows > band.shape[1] * 0.06
    # 連續的米白列 → 數量列候選
    runs, start = [], None
    for i, v in enumerate(list(hit) + [False]):
        if v and start is None:
            start = i
        elif not v and start is not None:
            runs.append((start, i))
            start = None
    trimmed = []
    for s, e in runs:
        # 數量列是實心的一條；下面的白色物品名稱也算「亮」，會黏在一起讓高度超過上限。
        # 只留下這一段裡接近最密那幾列的部分（名稱那幾列稀疏很多）
        peak = rows[s:e].max()
        keep = [i for i in range(s, e) if rows[i] >= peak * 0.6]
        if keep:
            trimmed.append((keep[0], keep[-1] + 1))
    for s, e in trimmed:
        h = (e - s) * 2 / H
        if not (STRIP_H[0] <= h <= STRIP_H[1]):
            continue
        # 用數量列靠上緣、最完整的一行切成一段段（數字印在中間；1080p 時數量列只有約 26 像素，數字離上緣只有 4 像素）
        y = max(range(s, s + max(1, (e - s) // 3) + 1), key=lambda i: rows[i])
        line = light[y]
        segs, st = [], None
        for x, v in enumerate(list(line) + [False]):
            if v and st is None:
                st = x
            elif not v and st is not None:
                if x - st > 2:
                    segs.append((st * 2, x * 2))
                st = None
        # 合併很小的空隙（反光、雜點）
        merged = []
        for a, b in segs:
            if merged and a - merged[-1][1] < 0.006 * H:
                merged[-1] = (merged[-1][0], b)
            else:
                merged.append((a, b))
        segs = merged
        tiles = [(a, b) for a, b in segs if TILE_W[0] <= (b - a) / H <= TILE_W[1]]
        if len(tiles) < 2:
            continue
        y0, y1 = top + s * 2, top + e * 2
        out = []
        for a, b in tiles:
            w = b - a
            # 底色：格子左上角內側（避開圖示）
            patch = frame[max(0, y0 - int(0.9 * w)):y0 - int(0.75 * w), a + int(0.05 * w):a + int(0.2 * w)].reshape(-1, 3).astype(int)
            if not len(patch):
                continue
            bb, gg, rr = np.median(patch, 0)
            # 橘＝五星：紅明顯大於綠、綠大於藍（四星紫、三星藍都是藍最大）。看比例不看亮度：
            # 有些電腦擷取的畫面偏暗，五星底色只有 (76, 31, 9)，正常是 (143, 95, 49)（2026-12-02）
            five = rr >= 45 and rr > gg * 1.2 and gg >= bb and rr > bb * 1.8
            out.append({'x0': int(a), 'x1': int(b), 'y0': int(y0), 'y1': int(y1), 'five': bool(five)})
        if len(out) >= 2 and _layout_ok(out, W):
            return out
    return None


def _layout_ok(tiles, W):
    """獲得列表的一排格子置中（合成台），或從左邊約 0.126W 開始、超出右緣（秘境結算物品多時）。
    背包、強化頁選素材的格子從畫面最左邊（約 0.02W）開始，排除。"""
    a, b = tiles[0]['x0'] / W, tiles[-1]['x1'] / W
    # 間距要一致：卡片淡出時蓋住中間幾格，會只剩不連續的幾格
    pitch = [y['x0'] - x['x0'] for x, y in zip(tiles, tiles[1:])]
    if pitch and max(pitch) - min(pitch) > 0.006 * W:
        return False
    centered = abs((a + b) / 2 - 0.5) < 0.01            # 合成台：置中；產出很多時佔滿整個寬度（可以左右捲動）
    overflow = 0.10 < a < 0.16 and b > 0.75             # 秘境結算：從左邊開始、物品多時超出右緣
    return centered or overflow


def tiles_sig(tiles):
    """格子排列的指紋（判斷列表是否穩定、是否換了一個列表）。"""
    return tuple((t['x0'] // 8, t['five']) for t in tiles) if tiles else None


# ── 讀字 ────────────────────────────────────────────────

# {任何語言的部位名稱: (套裝 id, 部位, 簡中名稱)}：data/sets.json 的各語言名稱（proto/fetch_sets.py 從同一個來源抓）。
# 對到哪個語言的寫法都回傳簡中名稱（資料庫只存簡中；2026-12-04 以前繁體介面的獲得列表一件都對不上）
PIECES = lang.pieces()


def match_piece(label):
    """格子名稱 → (套裝 id, 部位, 完整名稱（簡體）)。名稱太長會被截斷（結尾「…」），用開頭比對；對不到回傳 None。"""
    if not label:
        return None
    t = label.strip().rstrip('.…·•').strip()
    if t in PIECES:
        return PIECES[t]
    if len(t) >= 3:
        hits = {PIECES[n] for n in PIECES if n.startswith(t)}
        if len(hits) == 1:
            return hits.pop()
        # 辨識偶爾漏掉或讀錯一個字（例如「嗤笑之面」讀成「笑之面」、「角鬥士」讀成「角門士」）：包含關係，再退一步用相似度，都要唯一
        hits = {PIECES[n] for n in PIECES if t in n}
        if len(hits) == 1:
            return hits.pop()
        import difflib
        close = difflib.get_close_matches(t, list(PIECES), n=4, cutoff=0.75)
        ids = []
        for n in close:                       # 同一件的簡繁寫法算同一個
            if PIECES[n] not in [PIECES[m] for m in ids]:
                ids.append(n)
        if len(ids) == 1 or (len(ids) == 2 and difflib.SequenceMatcher(None, t, ids[0]).ratio()
                             > difflib.SequenceMatcher(None, t, ids[1]).ratio() + 0.1):
            return PIECES[ids[0]]
    return None


TITLE_WORDS = tuple(lang.words('reward_title'))       # 「獲得」標題
DOMAIN_WORDS = tuple(lang.words('domain_buttons'))   # 秘境結算的「退出秘境」「繼續挑戰」
STYGIAN_WORDS = tuple(lang.words('stygian_corner'))  # 幽境危戰領取時左上角的「階段獎勵進度」「已累積」


def read_reward(ocr, frame, tiles):
    """讀格子下方的名稱與底部按鈕。回傳 {'kind': 'domain'／'stygian'／'list', 'items': [{'five', 'label', 'piece'}...]}。"""
    H, W = frame.shape[:2]
    # 每個格子的名稱分開辨識（只辨識不偵測：相鄰名稱不會黏在一起，也比較快）
    crops = []
    for t in tiles:
        x0, x1 = max(0, int(t['x0'] - 0.012 * H)), min(W, int(t['x1'] + 0.012 * H))
        crops.append(frame[int(t['y1'] + 0.002 * H):int(t['y1'] + 0.032 * H), x0:x1])
    rec, _ = ocr.text_rec(crops)
    items = []
    for t, (txt, sc) in zip(tiles, rec):
        label = txt.strip() if sc > 0.5 else ''
        items.append({'five': t['five'], 'label': label, 'piece': match_piece(label)})
    # 五星格子的名稱對不上：用預設語言的模型再讀一次（只在介面不是預設語言時，見 lang.second_opinion）
    miss = [i for i, x in enumerate(items) if x['five'] and not x['piece']]
    alt = lang.second_opinion(ocr) if miss else None
    if alt is not None:
        rec2, _ = alt.text_rec([crops[i] for i in miss])
        for i, (txt, sc) in zip(miss, rec2):
            hit = match_piece(txt.strip()) if sc > 0.5 else None
            if hit:
                items[i].update(piece=hit, label=txt.strip(), label_first=items[i]['label'])
    y0 = min(t['y0'] for t in tiles)
    head, _ = ocr(frame[max(0, int(y0 - 0.30 * H)):int(y0 - 0.10 * H), int(0.35 * W):int(0.65 * W)])
    title = ''.join(txt for _, txt, _ in (head or []))
    bottom, _ = ocr(frame[int(0.85 * H):int(0.97 * H), int(0.25 * W):int(0.75 * W)])
    words = ''.join(txt for _, txt, _ in (bottom or []))
    if not any(w in title for w in TITLE_WORDS):
        kind = None                       # 不是獲得列表
    else:
        kind = 'domain' if any(w in words for w in DOMAIN_WORDS) else 'list'
    corner = ''
    if kind == 'list':
        # 幽境危戰（地脈之花）的獲得列表左上角有「階段獎勵進度 100/120」「已累積 1120」（2026-12-26）
        left, _ = ocr(frame[int(0.04 * H):int(0.28 * H), 0:int(0.22 * W)])
        corner = ''.join(txt for _, txt, _ in (left or []))
        if any(w in corner for w in STYGIAN_WORDS):
            kind = 'stygian'
    # 一排被畫面左右切掉（可以捲動）：看不到全部格子。沒有名稱、或最後一格看得到的還是五星，就不知道五星總共幾件
    clipped = tiles[0]['x0'] < 0.05 * W or tiles[-1]['x1'] > 0.95 * W
    named = any(x['piece'] for x in items)
    open_ended = clipped and (not named or tiles[-1]['five'])
    return {'kind': kind, 'items': items, 'buttons': words, 'title': title, 'corner': corner, 'open_ended': open_ended,
            'crops': crops}   # 各格名稱的小圖（判斷介面語言用）


def five_star_artifacts(info, synth=False):
    """列表裡的五星聖遺物。合成台產出的格子沒有名稱，而且全部是聖遺物：算全部五星格子。
    其他列表只算「五星底色＋名稱是聖遺物」的格子（秘境、周本也有五星的非聖遺物，例如原石、周本素材）。"""
    if synth and not any(x['piece'] for x in info['items']):
        return [x for x in info['items'] if x['five']]
    return [x for x in info['items'] if x['five'] and x['piece']]
