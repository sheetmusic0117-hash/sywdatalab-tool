"""讀錄屏右下角的 UID（抽幾幀取多數）。即時版改為每次進入聖遺物畫面時讀一次。"""
import re
from collections import Counter
import cv2
import numpy as np

UID_RE = re.compile(r'UID[:：]?\s*(\d{9,10})')


def read_uid_frame(ocr, frame, scale=1.0):
    """scale：把右下角放大再讀（換帳號時用另一種大小再讀一次確認，避免讀錯一個數字就換到別的 UID）。"""
    H, W = frame.shape[:2]
    crop = frame[int(0.95 * H):H, int(W - 0.45 * H):W]   # 右下角，靠右對齊、以高度為單位
    if scale != 1.0:
        crop = cv2.resize(crop, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    res, _ = ocr(crop, use_cls=False)
    for _, txt, _ in res or []:
        m = UID_RE.search(txt.replace(' ', ''))
        if m:
            return m.group(1)
    return None


def read_uid_video(ocr, path, samples=6):
    cap = cv2.VideoCapture(path)
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 1
    votes = Counter()
    for k in range(samples):
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(n * (k + 0.5) / samples))
        ok, f = cap.read()
        if ok:
            u = read_uid_frame(ocr, f)
            if u:
                votes[u] += 1
    return votes.most_common(1)[0][0] if votes else None
