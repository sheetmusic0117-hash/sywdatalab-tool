"""強化頁／重塑頁右側面板的讀取。

畫面座標一律以「離右邊緣多遠／畫面高度」表示（面板靠右對齊、跟著高度縮放）。
數值由 16:9 錄屏量得，其他比例待驗證（見實作計畫「畫面比例測試」）。
"""
import re
import cv2
import numpy as np

import lang
from stats_table import SUB_NAMES, MAIN_NAMES, fuzzy, decompose

# 語言包裡的固定文字與句型（所有語言的聯集，見 proto/lang/）
DIALOG_SELECTED = tuple(lang.words('dialog_selected'))   # 重塑確認框「已選擇…屬性」
DIALOG_PAIR = lang.regexes('dialog_pair_re')             # 選的兩條：「屬性：A、B將消耗」
DIALOG_DUST = lang.regexes('dialog_dust_re')             # 「消耗 N 枚」
PERCENT = tuple(lang.words('percent'))                   # 「百分比生命值」
GUARANTEE = lang.regexes('guarantee_re')                 # 重塑頁「至少 N 次」
RESHAPE_AFTER = tuple(lang.words('reshape_after'))       # 重塑頁「重塑後」
PENDING = tuple(lang.words('pending'))                   # 「待激活／待啟動」


def _search(pats, text):
    for p in pats:
        m = p.search(text)
        if m:
            return m
    return None

# 面板範圍：x 從右邊緣往左 0.72H～0.02H，y 0.04H～0.56H
PANEL = (0.72, 0.02, 0.04, 0.56)
# 圓圈數字那一欄：離右邊緣 0.715H～0.672H
CIRCLE_X = (0.715, 0.672)
# 左上角麵包屑「生之花 / 勋绩之花」
CRUMB = (0.0, 0.50, 0.0, 0.06)   # x0, x1（以 H 為單位，從左邊緣）, y0, y1
# 畫面正中央的確認框
DIALOG = (0.42, 0.30, 0.62)      # 半寬（H）, y0, y1

# 五星主詞條各等級數值（0～20）。生命／攻擊固定值逐級列出，百分比類由頭尾線性內插再取最近。
MAIN_LEVELS = {
    'hp': [717, 920, 1123, 1326, 1530, 1733, 1936, 2139, 2342, 2545, 2749, 2952, 3155, 3358, 3561,
           3764, 3967, 4171, 4374, 4577, 4780],
    'atk': [47, 60, 73, 86, 100, 113, 126, 139, 152, 166, 179, 192, 205, 219, 232, 245, 258, 272,
            285, 298, 311],
}
MAIN_RANGE = {'hpp': (7.0, 46.6), 'atkp': (7.0, 46.6), 'defp': (8.7, 58.3), 'em': (28, 187),
              'er': (7.8, 51.8), 'cr': (4.7, 31.1), 'cd': (9.3, 62.2), 'heal': (5.4, 35.9),
              'phys': (8.7, 58.3), 'elem': (7.0, 46.6)}


def num(text):
    m = re.search(r'(\d[\d,]*(?:\.\d+)?)\s*(%?)', text)
    if not m:
        return None, False
    return float(m.group(1).replace(',', '')), bool(m.group(2))


def main_level(value, pct, hint=None):
    """由主詞條數值反推等級。回傳 (等級, 主詞條候選 id) 或 (None, None)。
    hint：讀到的主詞條名稱 id。百分比數值可能同時符合兩種主詞條（23.2% 是暴擊率 +14，也是元素充能 +7，2026-12-10），
    有名稱時優先用名稱那一種。"""
    if value is None:
        return None, None
    if not pct:
        for mid, table in MAIN_LEVELS.items():
            if value in table:
                return table.index(value), mid
        for lo, hi, mid in ((28, 187, 'em'),):
            lv = round((value - lo) / (hi - lo) * 20)
            if 0 <= lv <= 20 and abs(lo + (hi - lo) * lv / 20 - value) < 2:
                return lv, mid
        return None, None
    best = None
    for mid, (lo, hi) in MAIN_RANGE.items():
        if mid == 'em':
            continue
        step = (hi - lo) / 20
        lv = round((value - lo) / step)
        if 0 <= lv <= 20:
            err = abs(lo + step * lv - value)
            if err < step * 0.3 and hint and mid in (hint, hint + 'p'):
                return lv, mid
            if err < step * 0.3 and (best is None or err < best[2]):
                best = (lv, mid, err)
    return (best[0], best[1]) if best else (None, None)


def circle_digit(crop, ocr):
    """詞條前的圓圈數字＝該詞條累計命中次數；小灰點＝0 次；都找不到回傳 None（未知，不可當成 0）。

    不靠顏色（畫面淡出、背景變藍時圓圈會變成淡米色），而是看「固定中心點」那團比背景亮的區塊有多大：
    圓圈與灰點都在這一欄的同一個中心（寬 0.71、高 0.5 處），附近飄過的星點粒子位置不對，不會被誤認。
    """
    if crop.size == 0:
        return None
    h, w = crop.shape[:2]
    g = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY).astype(np.int16)
    bright = (g > np.median(g) + 25).astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(bright)
    cx, cy = int(0.71 * w), int(0.5 * h)
    win = lab[max(0, cy - 4):cy + 5, max(0, cx - 4):cx + 5]
    ids = [i for i in np.unique(win) if i]
    if not ids:
        return None
    i = max(ids, key=lambda k: st[k, 4])
    x, y, bw, bh, area = st[i]
    d = bw / h          # 只看寬度：上下飄過的粒子常和圓圈連成一塊，把高度拉長
    if 0.06 <= d <= 0.2 and bh <= 2 * bw:
        return 0                      # 小灰點
    if not (0.28 <= d <= 0.55):
        return None
    # 圓圈：以固定中心點切出正方形，圓內比圓本身暗的筆畫就是數字
    y0 = max(0, cy - bw // 2)
    blob = g[y0:y0 + bw, x:x + bw]
    inside = lab[y0:y0 + bw, x:x + bw]
    bh = blob.shape[0]
    yy, xx = np.mgrid[0:bh, 0:bw]
    disk = ((xx - (bw - 1) / 2) ** 2 + (yy - (bh - 1) / 2) ** 2) <= (0.40 * min(bw, bh)) ** 2
    ring = blob[(inside == i) & disk]
    if ring.size < 0.3 * disk.sum():
        return None
    img = np.where(disk & (blob < np.median(ring) - 35), 0, 255).astype(np.uint8)
    img = cv2.copyMakeBorder(img, 8, 8, 8, 8, cv2.BORDER_CONSTANT, value=255)
    img = cv2.resize(img, None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC)
    (txt, sc), = ocr.text_rec([cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)])[0]
    return int(txt) if txt.isdigit() and 1 <= int(txt) <= 6 else None


def ocr_lines(ocr, img, crops_out=None, texts_out=None):
    """crops_out／texts_out：給 list 時，把各行的小圖／讀到的文字放進去（判斷介面語言用，見 lang.probe）。"""
    res, _ = ocr(img, use_cls=False)
    out = []
    for b, t, s in res or []:
        b = np.array(b)
        out.append({'x0': b[:, 0].min(), 'x1': b[:, 0].max(), 'y0': b[:, 1].min(), 'y1': b[:, 1].max(), 't': t})
        if texts_out is not None:
            texts_out.append(t)
        if crops_out is not None:
            x0, y0 = np.maximum(b.min(0).astype(int) - 2, 0)
            x1, y1 = b.max(0).astype(int) + 2
            crops_out.append(img[y0:y1, x0:x1])
    return out


def has_dialog(frame):
    """正中央是否有米白確認框。"""
    H, W = frame.shape[:2]
    r = frame[int(0.42 * H):int(0.50 * H), int(W / 2 - 0.15 * H):int(W / 2 + 0.15 * H)]
    from scan_video import beige_mask
    beige = beige_mask(r).mean()            # 看顏色比例，畫面整體偏暗也認得（見 scan_video.beige_mask）
    return beige > 0.6


def read_dialog(ocr, frame):
    """重塑確認框：已選擇的兩條、消耗啟聖之塵數量。"""
    H, W = frame.shape[:2]
    hw, y0, y1 = DIALOG
    crop = frame[int(y0 * H):int(y1 * H), int(W / 2 - hw * H):int(W / 2 + hw * H)]
    text = ''.join(l['t'] for l in sorted(ocr_lines(ocr, crop), key=lambda l: (l['y0'], l['x0'])))
    if not any(w in text for w in DIALOG_SELECTED):
        return {'kind': 'dialog_other', 'text': text}
    m = _search(DIALOG_PAIR, text)
    pair = []
    if m:
        for part in re.split(r'[、,，]', m.group(1)):
            pct = any(w in part for w in PERCENT)
            for w in PERCENT:
                part = part.replace(w, '')
            sid = fuzzy(part, SUB_NAMES)
            if sid in ('hp', 'atk', 'def') and pct:
                sid += 'p'
            pair.append(sid)
    d = _search(DIALOG_DUST, text)
    return {'kind': 'reshape_confirm', 'pair': pair, 'dust': int(d.group(1)) if d else None, 'text': text}


def read_panel(ocr, frame, box=None, circle=None, crops_out=None, texts_out=None):
    """讀右側面板，回傳快照 dict 或 None。
    box＝(x0, x1, y0, y1) 像素、circle＝圓圈數字欄 (x0, x1) 像素；預設是強化／重塑頁右側面板（重塑選擇畫面的兩個面板另外指定）。
    crops_out：見 ocr_lines。"""
    H, W = frame.shape[:2]
    if box is None:
        rx0, rx1, ry0, ry1 = PANEL
        box = (int(W - rx0 * H), int(W - rx1 * H), int(ry0 * H), int(ry1 * H))
    X0, X1, Y0, Y1 = box
    crop = frame[Y0:Y1, X0:X1]
    lines = ocr_lines(ocr, crop, crops_out, texts_out)
    if not lines:
        return None
    for l in lines:  # 換回整張畫面座標
        l['x0'] += X0; l['x1'] += X0; l['y0'] += Y0; l['y1'] += Y0
    alltext = ''.join(l['t'] for l in lines)

    snap = {'tab': None, 'banner': None, 'guarantee': None, 'main': None, 'subs': [], 'raw': alltext}
    g = _search(GUARANTEE, alltext)
    if g or any(w in alltext for w in RESHAPE_AFTER):
        snap['tab'] = 'reshape'
        snap['guarantee'] = int(g.group(1)) if g else None
    else:
        snap['tab'] = 'enhance'
    for l in lines:
        m = re.fullmatch(r'[+＋](\d{1,2})', l['t'].strip())
        if m and l['x0'] > W - 0.5 * H:   # 橘色橫幅中央的「+4」
            snap['banner'] = int(m.group(1))

    # 依 y 分列；每列取左邊的名稱、右邊的數值
    rows = []
    for l in sorted(lines, key=lambda l: l['y0']):
        yc = (l['y0'] + l['y1']) / 2
        if rows and abs(rows[-1]['yc'] - yc) < 0.015 * H:
            rows[-1]['items'].append(l)
        else:
            rows.append({'yc': yc, 'items': [l]})
    stat_rows = []
    for r in rows:
        items = sorted(r['items'], key=lambda l: l['x0'])
        name = re.sub(r'^[^一-鿿A-Za-z]+', '', items[0]['t'])
        if '+' in name or '＋' in name:
            continue  # 背包詳情的「·生命值+5.3%」格式，不是強化／重塑面板
        name = re.sub(r'\s*[（(][^)）]*[)）]?\s*$', '', name)   # 「攻击力（待激活）」→「攻击力」
        nums = [num(i['t']) for i in items[1:]]
        nums = [n for n in nums if n[0] is not None]
        m = re.match(r'^(\D+?)\s*([\d,]+(?:\.\d+)?%?)\s*$', name)
        if m and len(items) > 1:   # 名稱與現值被 OCR 併成一格（「生命值 14.9%」），右邊才是預覽值
            name, nums = m.group(1), [num(m.group(2))] + nums
        if not nums and len(items) == 1:   # 名稱與數值被 OCR 接在一起
            m = re.match(r'^(.*?)([\d,.]+%?)\s*$', name)
            if m:
                name, nums = m.group(1), [num(m.group(2))]
        if not name:   # 名稱被蓋住（例如「请选择升级材料」提示框），只剩數值
            nums = [n for n in (num(i['t']) for i in items) if n[0] is not None]
        sid = fuzzy(name, MAIN_NAMES) if name else None  # 主詞條名稱包含副詞條名稱
        if not nums:
            continue
        if sid is None:
            if stat_rows and len(nums) == 1:
                stat_rows.append((r, items, None, nums))   # 主詞條之下、名稱讀不到的副詞條列：名稱之後依位置補
            continue
        stat_rows.append((r, items, sid, nums))
    if not stat_rows:
        return None

    # 第一列是主詞條（有 ✦ 圖示、沒有圓圈）
    r, items, sid, nums = stat_rows[0]
    after, pct = nums[-1]
    before = nums[0][0] if len(nums) > 1 else None
    # 主詞條有箭頭時：左邊＝現值，右邊＝放入素材後的下一階預覽（強化頁、結果標題列都一樣）
    snap['preview'] = bool(re.search(r'EXP|/\s*\d{3,}', alltext))
    if snap['preview']:
        snap['banner'] = None   # 有經驗條＝強化前頁面，沒有橘色標題列
    if before is not None:
        snap['preview_value'] = after
        after = before
    lv, mid = main_level(after, pct, sid)
    # 標題列「+N」＝目前等級；與主詞條現值不一致時以主詞條為準（標題 OCR 偶爾讀錯，如 +8 讀成 +10）
    if snap['banner'] is not None:
        if lv is None or lv == snap['banner'] or (before is None and lv == snap['banner'] + 4):
            lv = snap['banner']   # 揭曉後一瞬間主詞條只顯示下一階預覽值（還沒出現箭頭）
        else:
            snap['banner_misread'] = snap['banner']
            snap['banner'] = lv
    snap['main'] = {'value': after, 'pct': pct, 'preview': snap.get('preview_value'), 'level': lv, 'id_guess': mid,
                    'name_id': sid}   # 主詞條名稱讀到的 id（攻擊力／生命值／防禦力不分是不是百分比）

    cx0, cx1 = circle or (int(W - CIRCLE_X[0] * H), int(W - CIRCLE_X[1] * H))
    for r, items, sid, nums in stat_rows[1:5]:
        if sid is None:
            snap['subs'].append({'stat': None, 'value': nums[-1][0], 'pct': nums[-1][1], 'prev': None,
                                 'gain': None, 'count': None, 'k': [], 'warn': '名稱被遮住', 'pending': False})
            continue
        if sid not in SUB_NAMES:
            continue
        val, pct = nums[-1]
        prev_val = nums[0][0] if len(nums) > 1 else None   # 結果橫幅：舊值 → 新值
        if sid in ('hp', 'atk', 'def') and pct:
            sid += 'p'
        y0 = int(min(i['y0'] for i in items) - 0.012 * H)
        y1 = int(max(i['y1'] for i in items) + 0.012 * H)
        cnt = circle_digit(frame[max(0, y0):y1, cx0:cx1], ocr)
        ks = decompose(sid, val)
        warn = None
        if cnt is not None and ks and (cnt + 1) not in ks and cnt not in ks:  # 3 詞條解鎖的第 4 條可能少算 1
            warn = f'圓圈 {cnt} 次與數值 {val} 不符（可能 k={ks}）'
            if len(ks) == 1:
                cnt = ks[0] - 1   # 數值只有一種拆法，以數值為準
        gain = None
        if prev_val is not None:
            # 這次命中幾次：新值與舊值各自可拆成幾個檔位，相減唯一時才採用
            kb = decompose(sid, prev_val)
            diffs = {a - b for a in ks for b in kb if a > b}
            gain = diffs.pop() if len(diffs) == 1 else None
        if cnt is None and prev_val is None and len(ks) == 1:
            cnt = ks[0] - 1   # 圓圈讀不到時，數值只有一種拆法就用它（初始那次不算命中）
        pending = any(w in i['t'] for i in items for w in PENDING)   # 初始 3 詞條的第 4 條在 +0 時標「待激活」
        if pending:
            cnt = 0
        snap['subs'].append({'stat': sid, 'value': val, 'prev': prev_val, 'gain': gain,
                             'count': cnt, 'k': ks, 'warn': warn, 'pending': pending})
    return snap


# ── 重塑選擇畫面「请选择要保留的结果」 ───────────────────────
# 重塑動畫後畫面變暗，置中兩個深藍面板：左＝維持原狀（原本），右＝採用重塑結果；中間一個白色箭頭。
# 點選一邊後，那邊的圓形選鈕變成實心橘色、外框變金色，再按「确认」。
# 座標以「離畫面中線多遠／畫面高度」表示（2560×1440 錄屏量得）。
CHOICE_PANELS = {'left': (-0.604, -0.036), 'right': (0.031, 0.607)}   # 面板左右邊
CHOICE_Y = (0.309, 0.605)                       # 主詞條列～最後一條副詞條（不含選鈕列）
CHOICE_NAVY = [(-0.55, 0.66), (-0.30, 0.66), (0.10, 0.66), (0.40, 0.66)]   # 面板底色取樣點（避開文字）


def _patch(frame, x, y, r):
    H, W = frame.shape[:2]
    cx = W / 2
    return frame[int((y - r) * H):int((y + r) * H), int(cx + (x - r) * H):int(cx + (x + r) * H)]


def has_choice(frame):
    """是否為重塑選擇畫面：中央白色箭頭＋兩邊面板的深藍底色＋左上角 W/S 圖示。純像素，約 1 毫秒。
    只看顏色時，大世界夜景（藍灰石板＋畫面中央角色的白衣服）會誤判；那些畫面藍紅差 32～45、沒有 W/S 圖示，
    選擇畫面藍紅差 16～25、W/S 圖示仍在（變暗但比對得到）。"""
    arrow = _patch(frame, 0.0, 0.5, 0.004)
    if arrow.size == 0 or arrow.mean() < 190:
        return False
    for x, y in CHOICE_NAVY:
        b, g, r = _patch(frame, x, y, 0.006).reshape(-1, 3).mean(0)
        if not (30 <= b <= 90 and b >= g + 4 and g >= r and 10 <= b - r <= 30):
            return False
    return ws_badge(frame)


def choice_pick(frame):
    """目前選了哪一邊：選鈕變成實心橘色、文字變金色的那邊；都沒選回傳 None。
    選鈕跟著文字置中，位置隨語言變（簡中 -0.368、韓文 -0.394），所以看整條選鈕列的橘色比例。"""
    H, W = frame.shape[:2]
    on = []
    for side, (x0, x1) in CHOICE_PANELS.items():
        band = frame[int(0.632 * H):int(0.656 * H), int(W / 2 + (x0 + 0.03) * H):int(W / 2 + (x1 - 0.03) * H)]
        hsv = cv2.cvtColor(band, cv2.COLOR_BGR2HSV)
        if ((hsv[..., 0] >= 8) & (hsv[..., 0] <= 30) & (hsv[..., 1] > 60) & (hsv[..., 2] > 120)).mean() > 0.03:   # 選中約 0.085，沒選 0
            on.append(side)
    return on[0] if len(on) == 1 else None


def read_choice(ocr, frame):
    """讀選擇畫面的兩個面板（主詞條、四條副詞條與圓圈命中數）。回傳 {'left': 快照, 'right': 快照}，讀不到的一邊為 None。"""
    H, W = frame.shape[:2]
    cx = W / 2
    out = {}
    for side, (x0, x1) in CHOICE_PANELS.items():
        X0, X1 = int(cx + x0 * H), int(cx + x1 * H)
        c0 = int(X0 + (0.0326 - 0.71 * 0.043) * H)     # 圓圈中心在面板左邊往右 0.0326H，與強化頁同一套圓圈判讀
        s = read_panel(ocr, frame, box=(X0, X1, int(CHOICE_Y[0] * H), int(CHOICE_Y[1] * H)),
                       circle=(c0, c0 + int(0.043 * H)))
        if s:
            s['tab'] = 'choice'
            s['banner'] = None
        out[side] = s
    return out


def read_crumb(ocr, frame):
    H, W = frame.shape[:2]
    x0, x1, y0, y1 = CRUMB
    crop = frame[int(y0 * H):int(y1 * H), int(x0 * H):int(x1 * H)]
    return ''.join(l['t'] for l in ocr_lines(ocr, crop))


# 右側詳情頁（背包／角色聖遺物頁）：「·暴击伤害+19.4%」格式，跟掉落卡片相同
DETAIL = (0.62, 0.02, 0.06, 0.62)


def read_detail(ocr, frame):
    """強化到 +20 後遊戲會自動跳回詳情頁；最後一個橫幅常被金光蓋住，這頁是強化後狀態的備援。"""
    from parse import parse_card
    H, W = frame.shape[:2]
    rx0, rx1, ry0, ry1 = DETAIL
    crop = frame[int(ry0 * H):int(ry1 * H), int(W - rx0 * H):int(W - rx1 * H)]
    lines = sorted(((l['y0'], l['x0'], l['t'], 1.0) for l in ocr_lines(ocr, crop)),
                   key=lambda r: (round(r[0] / 12), r[1]))
    art = parse_card(lines)
    if not art or art['level'] is None or art.get('main_id') is None:
        return None
    subs = []
    for x in art['subs']:
        ks = x['k']
        subs.append({'stat': x['stat'], 'value': x['value'], 'count': (ks[0] - 1) if len(ks) == 1 else None,
                     'k': ks, 'pending': x['pending']})
    return {'tab': 'detail', 'banner': None, 'guarantee': None, 'preview': False,
            'main': {'value': art['main_value'], 'level': art['level'], 'id_guess': art['main_id']},
            'subs': subs, 'name': art['name'], 'slot': art.get('slot')}


# 強化結果的橘色標題列（「+N」那條）：離右邊緣 0.675H～0.053H、y 0.11H～0.165H
HEADER = (0.675, 0.053, 0.11, 0.165)


def header_orange(frame):
    """標題列是否為橘色。強化按下後約 0.1 秒變橘，0.25～0.3 秒內副詞條揭曉完，之後停約 1 秒。"""
    H, W = frame.shape[:2]
    rx0, rx1, y0, y1 = HEADER
    hsv = cv2.cvtColor(frame[int(y0 * H):int(y1 * H), int(W - rx0 * H):int(W - rx1 * H)], cv2.COLOR_BGR2HSV)
    return ((hsv[..., 0] <= 22) & (hsv[..., 1] > 120) & (hsv[..., 2] > 170)).mean() > 0.45


_WS = None


def ws_badge(frame):
    """左上角 W/S 按鍵圖示：只出現在聖遺物「详情／强化／重塑」分頁。以高度 720 為基準做模板比對，約 1 毫秒。"""
    global _WS
    if _WS is None:
        import os
        _WS = cv2.imdecode(np.fromfile(os.path.join(os.path.dirname(__file__), 'templates', 'ws_badge.png'), np.uint8), 0)  # 路徑含中文，不能用 imread
    H, W = frame.shape[:2]
    roi = frame[:int(0.25 * H), :int(0.2 * H)]
    small = cv2.resize(roi, None, fx=720 / H, fy=720 / H, interpolation=cv2.INTER_AREA)
    return cv2.matchTemplate(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), _WS, cv2.TM_CCOEFF_NORMED).max() > 0.75


# 重塑頁選了哪兩條追加屬性：副詞條數值右邊的圓形圖示，選中是實心橘色（✦），沒選是深色空心圓。
# 位置以畫面右緣與高度表示（1920×1080 與 2560×1440 量得一樣）：x＝W−0.0556H，四列 y＝0.211H 起每列 0.062H。
# 2026-12-06 使用者回報：按兩下 F 時確認框只出現不到 0.1 秒，讀不到「已選擇追加屬性」，重塑紀錄因此全被標成可疑
RS_MARK_X, RS_MARK_Y0, RS_MARK_DY, RS_MARK_R = 0.0556, 0.211, 0.062, 0.011


def reshape_marks(frame):
    """重塑頁四條副詞條的選取圖示：剛好兩條是實心橘色、另外兩條幾乎沒有橘色時回傳 (i, j)（由上往下 0～3），否則 None。純像素。"""
    H, W = frame.shape[:2]
    x, r = int(W - RS_MARK_X * H), max(2, int(RS_MARK_R * H))
    fr = []
    for k in range(4):
        y = int((RS_MARK_Y0 + RS_MARK_DY * k) * H)
        hsv = cv2.cvtColor(frame[y - r:y + r, x - r:x + r], cv2.COLOR_BGR2HSV)
        fr.append(((hsv[..., 0] >= 10) & (hsv[..., 0] <= 30) & (hsv[..., 1] > 120) & (hsv[..., 2] > 150)).mean())
    on = [k for k, v in enumerate(fr) if v > 0.5]      # 選中 0.6～0.9
    if len(on) != 2 or any(v > 0.2 for k, v in enumerate(fr) if k not in on):
        return None
    return tuple(on)


def white_sweep(frame):
    """強化揭曉時的白色橫條是否正掃過面板任一列（掃過時數值還在變，不讀）。"""
    H, W = frame.shape[:2]
    x0, x1 = int(W - 0.675 * H), int(W - 0.053 * H)
    hsv = cv2.cvtColor(frame[int(0.215 * H):int(0.53 * H), x0:x1], cv2.COLOR_BGR2HSV)
    white = (hsv[..., 1] < 50) & (hsv[..., 2] > 225)
    rows = white.reshape(-1, white.shape[1])
    band = max(1, int(0.025 * H))
    for y in range(0, rows.shape[0] - band, band):
        if rows[y:y + band].mean() > 0.35:
            return True
    return False
