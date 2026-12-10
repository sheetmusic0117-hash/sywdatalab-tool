"""保留截圖的上限（2026-12-02）：預設最多保留 14 天、總量 2 GB，超過從最舊的刪起。

- 報錯（還有效的）用到的截圖不刪。
- 讀取不完整紀錄的截圖在上傳時才附上（開著工具時幾分鐘內就送出），所以不另外保留。
- 設定檔可以改：`shots_keep_days`（天）、`shots_max_gb`（GB）。
- 工具啟動時、之後每小時檢查一次。
"""
import json
import os
import sqlite3
import time

import reports_local

KEEP_DAYS = 14
MAX_GB = 2.0


def referenced(db_path):
    """還有效的報錯用到的截圖（「資料夾/檔名」）。"""
    try:
        with sqlite3.connect(db_path, timeout=30) as db:
            reports_local.ensure(db)
            rows = db.execute("SELECT images FROM record_reports WHERE status='active'").fetchall()
    except Exception:
        return set()
    out = set()
    for (imgs,) in rows:
        for n in json.loads(imgs or '[]'):
            out.add(str(n).replace('\\', '/'))
    return out


def usage(shot_root):
    """(張數, 位元組)"""
    n = size = 0
    if os.path.isdir(shot_root):
        for d, _, fs in os.walk(shot_root):
            for f in fs:
                try:
                    size += os.path.getsize(os.path.join(d, f))
                    n += 1
                except OSError:
                    pass
    return n, size


def prune(shot_root, db_path, keep_days=KEEP_DAYS, max_gb=MAX_GB, current=None, log=print):
    """刪掉超過天數、或讓總量超過上限的最舊截圖。回傳 (刪掉的張數, 釋出的位元組)。"""
    if not os.path.isdir(shot_root):
        return 0, 0
    keep = referenced(db_path)
    files = []
    for d in os.listdir(shot_root):
        p = os.path.join(shot_root, d)
        if not os.path.isdir(p):
            continue
        for f in os.listdir(p):
            fp = os.path.join(p, f)
            try:
                st = os.stat(fp)
            except OSError:
                continue
            files.append((st.st_mtime, st.st_size, fp, f'{d}/{f}'))
    files.sort()                                     # 最舊的在前面
    total = sum(f[1] for f in files)
    cutoff = time.time() - keep_days * 86400
    limit = max_gb * 1e9
    n = freed = 0
    for mtime, size, fp, name in files:
        if mtime >= cutoff and total <= limit:
            break                                    # 剩下的都比較新，而且總量已經在上限內
        if name in keep:
            continue
        try:
            os.remove(fp)
        except OSError:
            continue
        total -= size
        n += 1
        freed += size
    for d in os.listdir(shot_root):                  # 清掉空資料夾（目前正在用的不刪）
        p = os.path.join(shot_root, d)
        if os.path.isdir(p) and os.path.abspath(p) != os.path.abspath(current or '') and not os.listdir(p):
            try:
                os.rmdir(p)
            except OSError:
                pass
    if n:
        log(f'── 保留截圖：刪掉 {n} 張舊截圖（{freed / 1e6:.0f} MB），剩 {total / 1e6:.0f} MB'
            f'（超過 {keep_days} 天或總量超過 {max_gb:g} GB 的自動刪除，報錯用到的保留）')
    return n, freed
