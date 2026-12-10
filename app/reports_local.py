"""報錯（計畫書 6.2.1）的本地部分：記錄、撤回、找候選截圖、上傳前塗掉 UID。

- 被報錯的紀錄在本地隱藏、不計入本地統計；可以撤回（只是標記，不刪資料）。
- 紀錄已經上傳的話，報錯會由 uploader 送到伺服器（附圖前塗掉右下角 UID）。
"""
import bisect
import contextlib
import json
import os
import re
import sqlite3
from datetime import datetime, timedelta

SCHEMA = '''CREATE TABLE IF NOT EXISTS record_reports (
  record_id INTEGER PRIMARY KEY, "desc" TEXT, images TEXT, created TEXT, status TEXT,
  sent_at TEXT, withdrawn_at TEXT, withdraw_sent_at TEXT, error TEXT)'''

DIR_RE = re.compile(r'^(\d{4}-\d{2}-\d{2})_(\d{6})$')
FILE_RE = re.compile(r'^(\d{6})_(\d{3})_[\d.]+s_(.+)\.jpg$')
MAX_IMAGES = 4
MAX_BYTES = 300 * 1024


def ensure(db):
    db.execute(SCHEMA)


@contextlib.contextmanager
def _db(path):
    """with _db(...) as db：成功就 commit，最後一定關閉（sqlite3 連線本身的 with 只 commit、不關閉）。"""
    db = sqlite3.connect(path, timeout=30)
    try:
        ensure(db)
        with db:
            yield db
    finally:
        db.close()


def record_time(db, record_id):
    """紀錄的本地時間（datetime）與種類。強化／重塑的 at 是離開畫面、組合事件的時間，事件本身在那之前。"""
    row = db.execute('SELECT kind, at_hour, payload FROM records WHERE id=?', (record_id,)).fetchone()
    if row is None:
        return None, None, False
    kind, at_hour, payload = row
    p = json.loads(payload) if payload else {}
    if p.get('at'):
        try:
            return datetime.fromisoformat(p['at']), kind, True
        except ValueError:
            pass
    return datetime.strptime(at_hour, '%Y-%m-%d %H:%M'), kind, False


# 查看紀錄時的「對應截圖」（2026-12-03）：每種紀錄由哪些截圖讀出來
CARD_KINDS = ('acquire', 'synth_consume', 'enhance_fodder', 'bag_view', 'other')
EVENT_SHOTS = {'enhance': ('強化頁', '強化結果', '確認框', '離開詳情頁'), 'reshape': ('重塑選擇', '確認框', '離開詳情頁')}
CARD_LAG = timedelta(seconds=2)     # 詳情卡：讀字完成後才寫紀錄（at 只到秒），截圖在那之前
CARD_BEFORE = timedelta(seconds=15) # 沒有記下對應截圖的舊紀錄：這段時間內的卡片截圖都列為對應（無法確定是哪一張）


def all_shots(shot_root, lo=None, hi=None):
    """保留的截圖，依時間排序：[(時間, 名稱, 種類)]。lo／hi 只看這段時間附近的資料夾。"""
    out = []
    if not os.path.isdir(shot_root):
        return out
    for d in os.listdir(shot_root):
        m = DIR_RE.match(d)
        if not m:
            continue
        start = datetime.strptime(f'{m.group(1)} {m.group(2)}', '%Y-%m-%d %H%M%S')
        if (hi is not None and start > hi) or (lo is not None and start < lo - timedelta(days=2)):
            continue
        for f in os.listdir(os.path.join(shot_root, d)):
            fm = FILE_RE.match(f)
            if not fm:
                continue
            ft = datetime.strptime(f'{m.group(1)} {fm.group(1)}', '%Y-%m-%d %H%M%S')
            ft = ft.replace(microsecond=int(fm.group(2)) * 1000)
            while ft < start - timedelta(hours=12):           # 跨過午夜（電腦時鐘被校正往回調幾分鐘時不算，2026-12-04）
                ft += timedelta(days=1)
            out.append((ft, f'{d}/{f}', fm.group(3)))
    out.sort()
    return out


def shot_time(name):
    """截圖名稱（資料夾/檔名）裡的拍攝時間；格式不對回傳 None。"""
    parts = (name or '').split('/')
    m = DIR_RE.match(parts[0]) if len(parts) == 2 else None
    fm = FILE_RE.match(parts[1]) if m else None
    if not fm:
        return None
    start = datetime.strptime(f'{m.group(1)} {m.group(2)}', '%Y-%m-%d %H%M%S')
    ft = datetime.strptime(f'{m.group(1)} {fm.group(1)}', '%Y-%m-%d %H%M%S').replace(microsecond=int(fm.group(2)) * 1000)
    while ft < start - timedelta(hours=12):
        ft += timedelta(days=1)
    return ft


def _anchor(t, exact, link):
    """有記下對應截圖的紀錄，以截圖時間為準：OCR 排隊時紀錄會晚幾分鐘才寫（2026-12-10：強化 +0→+14 晚了約 3 分鐘，
    依紀錄時間找到的是之後信件畫面的截圖）。"""
    ts = [x for x in map(shot_time, link) if x is not None]
    return (max(ts), True) if ts else (t, exact)


def _window(t, kind, exact):
    if not exact:                           # 舊紀錄只有到小時
        return t, t + timedelta(hours=1)
    if kind in EVENT_SHOTS:
        return t - timedelta(minutes=5), t + timedelta(seconds=10)
    return t - timedelta(seconds=20), t + timedelta(seconds=20)


def linked(db, record_id):
    """寫紀錄時記下的截圖（0.5.7 起的詳情卡紀錄）。"""
    try:
        return [r[0] for r in db.execute('SELECT name FROM record_shots WHERE record_id=?', (record_id,))]
    except sqlite3.OperationalError:          # 舊資料庫還沒有這張表
        return []


def _matched(shots, t, kind, exact, link=()):
    """這筆紀錄「對應」的截圖名稱（讀出這筆的畫面）：
    詳情卡＝寫紀錄時記下的那張；舊紀錄沒記，改列紀錄時間前 15 秒內的卡片截圖（取得紀錄再加上前一張獲得列表）；
    強化／重塑＝這段時間內強化頁、結果、確認框等畫面。舊紀錄（時間只到小時）沒有。"""
    if not exact:
        return []
    lo, hi = _window(t, kind, exact)
    i = bisect.bisect_left(shots, (lo - timedelta(minutes=2),))     # 只看時間附近的（shots 依時間排序）
    j = bisect.bisect_right(shots, (hi + timedelta(seconds=1),))
    shots = shots[i:j]
    have = {n for _, n, _ in shots}
    out = [n for n in link if n in have]
    if out:                                  # 寫紀錄時記下的截圖（詳情卡 0.5.7 起、強化／重塑也有）
        if kind == 'acquire':
            lst = [n for ft, n, k in shots if t - timedelta(minutes=2) <= ft <= t + CARD_LAG and k == '獲得列表']
            if lst:
                out.append(lst[-1])
        return out
    if kind in EVENT_SHOTS:
        # 只看這次事件：從上一次離開詳情頁（紀錄時間 3 秒前以前）之後開始；連續同一種畫面只留最後一張
        want = EVENT_SHOTS[kind]
        start = max([ft for ft, _, k in shots if k == '離開詳情頁' and lo <= ft < t - timedelta(seconds=3)], default=lo)
        seg = [(ft, n, k) for ft, n, k in shots if start < ft <= hi and k in want]
        return [n for i, (ft, n, k) in enumerate(seg)
                if i + 1 == len(seg) or seg[i + 1][2] != k or seg[i + 1][0] - ft > timedelta(seconds=3)]
    out = [n for ft, n, k in shots if t - CARD_BEFORE <= ft <= t + CARD_LAG and k.startswith('卡片#')]
    if kind == 'acquire':
        lst = [n for ft, n, k in shots if t - timedelta(minutes=2) <= ft <= t + CARD_LAG and k == '獲得列表']
        if lst:
            out.append(lst[-1])
    return out


def candidates(db_path, shot_root, record_id, limit=24):
    """這筆紀錄前後拍到的截圖（保留截圖模式才有）：對應的（main）排最前面，其餘越接近的越前面。"""
    with _db(db_path) as db:
        t, kind, exact = record_time(db, record_id)
        link = linked(db, record_id)
    if t is None:
        return []
    t, exact = _anchor(t, exact, link)
    lo, hi = _window(t, kind, exact)
    shots = all_shots(shot_root, lo, hi)
    main = set(_matched(shots, t, kind, exact, link))
    out = [(n not in main, (ft - t).total_seconds() if n in main else abs((ft - t).total_seconds()), {'name': n, 'time': ft.strftime('%H:%M:%S'), 'kind': k, 'main': n in main})
           for ft, n, k in shots if lo <= ft <= hi]
    out.sort(key=lambda x: x[:2])
    return [x[2] for x in out[:limit]]


def shot_index(db_path, shot_root):
    """{紀錄 id: 對應截圖張數}，只列有對應截圖的紀錄（主畫面決定要不要顯示「截圖」按鈕）。"""
    shots = all_shots(shot_root)
    if not shots or not os.path.exists(db_path):
        return {}
    first = shots[0][0] - timedelta(minutes=1)
    out = {}
    with _db(db_path) as db:
        ids = [r[0] for r in db.execute('SELECT id FROM records WHERE at_hour >= ?', (first.strftime('%Y-%m-%d %H:00'),))]
        for rid in ids:
            t, kind, exact = record_time(db, rid)
            link = linked(db, rid)
            if t is not None:
                t, exact = _anchor(t, exact, link)
            n = len(_matched(shots, t, kind, exact, link)) if t is not None else 0
            if n:
                out[rid] = n
    return out


def shot_path(shot_root, name):
    """只允許 截圖/<資料夾>/<檔名>.jpg，避免讀到其他檔案。"""
    parts = (name or '').split('/')
    if len(parts) != 2 or not DIR_RE.match(parts[0]) or not FILE_RE.match(parts[1]):
        raise ValueError('截圖名稱不合法')
    p = os.path.join(shot_root, parts[0], parts[1])
    if not os.path.isfile(p):
        raise ValueError('找不到截圖')
    return p


def add(db_path, shot_root, record_id, desc, images):
    desc = (desc or '').strip()
    if not 0 < len(desc) <= 1000:
        raise ValueError('請填寫 1～1000 字的錯誤描述')
    images = list(images or [])
    if len(images) > MAX_IMAGES:
        raise ValueError(f'最多附 {MAX_IMAGES} 張截圖')
    for n in images:
        shot_path(shot_root, n)
    with _db(db_path) as db:
        if db.execute('SELECT 1 FROM records WHERE id=?', (record_id,)).fetchone() is None:
            raise ValueError('找不到這筆紀錄')
        db.execute('INSERT OR REPLACE INTO record_reports (record_id, "desc", images, created, status) VALUES (?,?,?,?,?)',
                   (record_id, desc, json.dumps(images, ensure_ascii=False), datetime.now().isoformat(timespec='seconds'), 'active'))


def withdraw(db_path, record_id):
    with _db(db_path) as db:
        db.execute('UPDATE record_reports SET status=?, withdrawn_at=? WHERE record_id=? AND status=?',
                   ('withdrawn', datetime.now().isoformat(timespec='seconds'), record_id, 'active'))


def active(db_path):
    """{record_id: {desc, images, created, sent}}：目前有效的報錯（本地頁面用來隱藏紀錄）。"""
    if not os.path.exists(db_path):
        return {}
    with _db(db_path) as db:
        return {r[0]: {'desc': r[1], 'images': json.loads(r[2] or '[]'), 'created': r[3], 'sent': bool(r[4])}
                for r in db.execute('SELECT record_id, "desc", images, created, sent_at FROM record_reports WHERE status=?', ('active',))}


def upload_image(path):
    """附圖上傳前：塗掉右下角 UID（和讀 UID 的位置相同，再放寬一點），縮小、壓到 300 KB 以下。"""
    import cv2
    import numpy as np
    img = cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError('截圖讀不出來')
    H, W = img.shape[:2]
    img[int(0.93 * H):H, max(0, int(W - 0.55 * H)):W] = 0
    if W > 1600:
        img = cv2.resize(img, (1600, int(H * 1600 / W)), interpolation=cv2.INTER_AREA)
    for q in (80, 70, 60, 50, 40):
        buf = cv2.imencode('.jpg', img, [cv2.IMWRITE_JPEG_QUALITY, q])[1].tobytes()
        if len(buf) <= MAX_BYTES:
            return buf
    img = cv2.resize(img, (img.shape[1] // 2, img.shape[0] // 2), interpolation=cv2.INTER_AREA)
    return cv2.imencode('.jpg', img, [cv2.IMWRITE_JPEG_QUALITY, 60])[1].tobytes()
