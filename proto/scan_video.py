"""階段 0 原型：從錄屏找出聖遺物詳情卡（米白底浮窗），OCR 並解析。

用法：python scan_video.py <影片> [--fps 10] [--out ../out]
輸出：out/<影片名>.jsonl（每件不重複的聖遺物一行）與 out/<影片名>/ 卡片截圖。
"""
import argparse, json, os, sys, time
import cv2
import numpy as np
import lang
from parse import parse_card, key

BEIGE = np.array([216, 229, 236])  # BGR，詳情卡本體底色 #ECE5D8


def beige_mask(img, min_r=150, tol=0.035):
    """詳情卡米白底色的遮罩：看顏色比例（G/R、B/R）加最低亮度，不看絕對數值。
    有些電腦擷取到的畫面整體偏暗（HDR、SDR 亮度、顯示卡色彩設定；2026-12-02 測試者暗了約 8～10%），
    用絕對顏色（±16）時暗 5% 就認不出詳情卡。"""
    f = img.astype(np.float32)
    b, g, r = f[..., 0], f[..., 1], f[..., 2]
    rr = np.maximum(r, 1.0)
    return (r >= min_r) & (np.abs(g / rr - 229 / 236) < tol) & (np.abs(b / rr - 216 / 236) < tol)


def _split_wide(m, x, y, w, h):
    """米色區塊太寬：詳情卡跟旁邊的米色格子黏在一起（2026-12-10 合成台選素材時，卡片右邊緊貼已選素材那一排）。
    卡片的欄幾乎整欄都是米色，格子只佔一小段高度：取「整欄米色」連續的欄，再算那幾欄米色的上下範圍。
    回傳 [(x, y, w, h, area)]（縮小後的座標）。"""
    box = m[y:y + h, x:x + w] > 0
    full = box.mean(0) > 0.5         # 卡片的欄約 0.7～1（文字多時較低），旁邊的格子約 0.2～0.3
    out, i = [], 0
    while i < w:
        if not full[i]:
            i += 1
            continue
        j = i
        while j < w and full[j]:
            j += 1
        rows = np.where(box[:, i:j].mean(1) > 0.5)[0]
        if len(rows):
            y0, y1 = rows[0], rows[-1] + 1
            out.append((x + i, y + y0, j - i, y1 - y0, int(box[y0:y1, i:j].sum())))
        i = j
    return out


def find_card(frame):
    """回傳詳情卡的 (x0, y0, x1, y1, 星數) 或 None。"""
    H, W = frame.shape[:2]
    small = cv2.resize(frame, (W // 4, H // 4), interpolation=cv2.INTER_AREA)
    m = beige_mask(small).astype(np.uint8) * 255
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    n, _, st, _ = cv2.connectedComponentsWithStats(m)
    best = None
    for x, y, w, h, area in st[1:]:
        cand = [(x, y, w, h, area)]
        if w * 4 > 0.48 * H and h * 4 >= 0.15 * H:
            cand = _split_wide(m, x, y, w, h)
        for x, y, w, h, area in cand:
            x, y, w, h = x * 4, y * 4, w * 4, h * 4
            # 以畫面高度為單位：介面跟著高度縮放，超寬螢幕時寬度比例會變（16:9 時約 0.17～0.27 W）
            if 0.30 * H <= w <= 0.48 * H and h >= 0.15 * H and area * 16 > 0.8 * w * h:
                if best is None or w * h > best[2] * best[3]:
                    best = (x, y, w, h)
    if best is None:
        return None
    x, y, w, h = best
    top = max(0, int(y - 0.72 * w))
    # 標題列顏色：橘色 = 5 星，紫色 = 4 星
    band = frame[top + int(0.17 * w): top + int(0.23 * w), x + int(0.1 * w): x + int(0.9 * w)]
    b, g, r = band.reshape(-1, 3).mean(0) if band.size else (0, 0, 0)
    stars = 5 if r > b + 30 else (4 if b > g + 15 else None)
    return x, top, x + w, y + h, stars


def read_card(ocr, crop, max_lines=14, crops_out=None):
    """先偵測文字框，只辨識由上往下前幾行（名稱～套裝名），略過套裝效果說明。
    crops_out：給一個 list 時，把切好的各行小圖放進去（判斷介面語言用，見 lang.probe）。"""
    boxes, _ = ocr(crop, use_rec=False, use_cls=False)
    if not boxes:
        return []
    boxes = [np.array(b) for b in boxes]
    boxes.sort(key=lambda b: (round(b[:, 1].min() / 12), b[:, 0].min()))
    boxes = boxes[:max_lines]
    imgs = []
    for b in boxes:
        x0, y0 = np.maximum(b.min(0).astype(int) - 2, 0)
        x1, y1 = b.max(0).astype(int) + 2
        imgs.append(crop[y0:y1, x0:x1])
    rec, _ = ocr.text_rec(imgs)
    if crops_out is not None:
        crops_out.extend(imgs)
    return [(int(b[:, 1].min()), int(b[:, 0].min()), txt, sc) for b, (txt, sc) in zip(boxes, rec)]


# 卡片中心離畫面中心的水平距離（以畫面高度為單位）→ 情境。數值由 16:9 錄屏量得：
#   0.00          秘境掉落、合成台產出、祝聖之霜產出（正中間）
#   約 0.26～0.30  合成台確認框（被消耗的素材）
#   約 0.43        強化頁選素材（被當狗糧）
#   約 0.55        背包詳情（查看）
# 超寬螢幕、16:10、視窗模式尚未驗證，見實作計畫。
CONTEXTS = [(0.08, 'acquire'), (0.36, 'synth_consume'), (0.49, 'enhance_fodder'), (0.62, 'bag_view')]


def card_context(x0, x1, W, H):
    d = abs((x0 + x1) / 2 - W / 2) / H
    for limit, name in CONTEXTS:
        if d < limit:
            return name, round(d, 3)
    return 'other', round(d, 3)


def card_locked(frame, card):
    """詳情卡 +N 那一列右邊的鎖頭：上鎖＝深色方塊配紅色鎖，未鎖＝淺灰。
    位置相對卡片固定（寬 0.73～0.83、從卡片頂端往下 0.74～0.83 卡寬），各種排版（背包、合成台、掉落、強化頁詳情）共用。
    只看一小塊像素，每幀約 0.02 毫秒，可以每一幀都檢查，抓得到快速上鎖／解鎖。"""
    x0, top, x1, _, _ = card
    w = x1 - x0
    box = frame[int(top + 0.74 * w):int(top + 0.83 * w), int(x0 + 0.73 * w):int(x0 + 0.83 * w)]
    if box.size == 0:
        return None
    hsv = cv2.cvtColor(box, cv2.COLOR_BGR2HSV)
    red = (((hsv[..., 0] <= 10) | (hsv[..., 0] >= 170)) & (hsv[..., 1] > 100) & (hsv[..., 2] > 100)).mean()
    return bool(red > 0.08)


def thumb(img):
    return cv2.resize(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), (64, 96), interpolation=cv2.INTER_AREA).astype(np.int16)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('video')
    ap.add_argument('--fps', type=float, default=10)
    ap.add_argument('--out', default=os.path.join(os.path.dirname(__file__), '..', 'out'))
    ap.add_argument('--lang', default=lang.DEFAULT, choices=lang.codes(), help='遊戲介面語言（辨識模型）')
    a = ap.parse_args()

    base = os.path.splitext(os.path.basename(a.video))[0]
    crop_dir = os.path.join(a.out, base)
    os.makedirs(crop_dir, exist_ok=True)
    # 大小核 CPU 上執行緒全開反而慢，2～4 條最快
    ocr = lang.make_ocr(a.lang, intra_op_num_threads=4, inter_op_num_threads=1)

    cap = cv2.VideoCapture(a.video)
    vfps = cap.get(cv2.CAP_PROP_FPS) or 60
    step = max(1, round(vfps / a.fps))
    idx, prev, last_ocr = -1, None, None
    seen, records, n_ocr = {}, [], 0
    t0 = time.time()
    while True:
        ok = cap.grab()
        if not ok:
            break
        idx += 1
        if idx % step:
            continue
        ok, frame = cap.retrieve()
        if not ok:
            break
        t = idx / vfps
        card = find_card(frame)
        if card is None:
            prev = None
            continue
        x0, y0, x1, y1, stars = card
        crop = frame[y0:y1, x0:x1]
        th = thumb(crop)
        # 畫面穩定：和上一個取樣幾乎相同才處理（避開淡入動畫）
        stable = prev is not None and prev.shape == th.shape and np.abs(prev - th).mean() < 1
        prev = th
        if not stable:
            continue
        if last_ocr is not None and np.abs(last_ocr - th).mean() < 1:
            continue  # 同一張卡已經讀過
        last_ocr = th
        n_ocr += 1
        lines = read_card(ocr, crop)
        art = parse_card(lines)
        if art is None:
            continue
        art['stars'] = stars
        art['locked'] = card_locked(frame, card)
        art['context'], art['center_offset'] = card_context(x0, x1, frame.shape[1], frame.shape[0])
        k = (art['context'],) + key(art)  # 同一件在不同情境出現是不同事件
        if k in seen:
            seen[k]['t_last'] = round(t, 2)
            continue
        rec = {'t': round(t, 2), 't_last': round(t, 2), **art}
        seen[k] = rec
        records.append(rec)
        cv2.imencode('.png', crop)[1].tofile(os.path.join(crop_dir, f'{len(records):03d}_{t:07.2f}.png'))
        subs = ' '.join(f"{s['stat']}={s['value']}{'?' if s['pending'] else ''}" for s in art['subs'])
        print(f"{t:7.2f}s  {art['context']:<14} {stars}★ {art['slot']:<7} +{art['level']:<2} {art['main']} {art['main_value']} | {subs} {'⚠'+';'.join(art['warnings']) if art['warnings'] else ''}")

    with open(os.path.join(a.out, base + '.jsonl'), 'w', encoding='utf-8') as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + '\n')
    ctx = {}
    for r in records:
        ctx[r['context']] = ctx.get(r['context'], 0) + 1
    print(f'\n情境：{ctx}', file=sys.stderr)
    print(f'{len(records)} 件，OCR {n_ocr} 次，耗時 {time.time() - t0:.0f} 秒', file=sys.stderr)


if __name__ == '__main__':
    main()
