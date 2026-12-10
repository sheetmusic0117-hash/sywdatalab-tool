"""擷取診斷（2026-12-03）：比較「統計工具的擷取方式」和「Windows 傳統截圖」看到的畫面是否一樣。

背景：有測試者的工具截圖整體偏暗（白字還是 255，中間調被壓暗，像多套了一次 gamma），
但他自己用 Win+PrtSc 截的圖、錄的影片都正常。最可能是 Windows 開了 HDR：
工具用的 DXGI 畫面複製（dxcam）在 HDR 時拿到的是沒有正確轉換的畫面。

這個腳本：
  1. 讀出每個螢幕的 HDR（進階色彩）是否開啟、SDR 內容亮度、色彩位元數
  2. 倒數後，在同一瞬間用兩種方式截原神視窗：dxcam（工具用的）、GDI BitBlt（傳統截圖）
  3. 比較兩張的亮度，算出「傳統截圖的值 → 工具截到的值」的對應曲線
  4. 結果（文字報告＋兩張縮小的截圖，右下角 UID 已塗掉）存到桌面的資料夾並壓成 zip

打包版（0.5.6 起）：雙擊「擷取診斷.bat」。舊版：把「擷取診斷.bat」和 tool\capture_diag.py 解壓到工具資料夾。
也可以直接：python capture_diag.py [--delay 秒數]
"""
import argparse
import ctypes
import os
import platform
import sys
import time
import zipfile
from ctypes import wintypes
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
for p in (os.path.join(HERE, 'app'), os.path.join(HERE, 'tool', 'app'), os.path.join(HERE, '..', 'app')):   # 打包版／原始碼
    if os.path.isdir(p):
        sys.path.insert(0, p)

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    pass

import cv2  # noqa: E402
import numpy as np  # noqa: E402


# ── 螢幕的 HDR 設定（DisplayConfig API）──────────────────
class LUID(ctypes.Structure):
    _fields_ = [('LowPart', wintypes.DWORD), ('HighPart', wintypes.LONG)]


class PATH_SOURCE(ctypes.Structure):
    _fields_ = [('adapterId', LUID), ('id', ctypes.c_uint32), ('modeInfoIdx', ctypes.c_uint32), ('statusFlags', ctypes.c_uint32)]


class PATH_TARGET(ctypes.Structure):
    _fields_ = [('adapterId', LUID), ('id', ctypes.c_uint32), ('modeInfoIdx', ctypes.c_uint32),
                ('outputTechnology', ctypes.c_uint32), ('rotation', ctypes.c_uint32), ('scaling', ctypes.c_uint32),
                ('refreshRate_num', ctypes.c_uint32), ('refreshRate_den', ctypes.c_uint32),
                ('scanLineOrdering', ctypes.c_uint32), ('targetAvailable', wintypes.BOOL), ('statusFlags', ctypes.c_uint32)]


class PATH_INFO(ctypes.Structure):
    _fields_ = [('sourceInfo', PATH_SOURCE), ('targetInfo', PATH_TARGET), ('flags', ctypes.c_uint32)]


class MODE_INFO(ctypes.Structure):
    _fields_ = [('infoType', ctypes.c_uint32), ('id', ctypes.c_uint32), ('adapterId', LUID), ('data', ctypes.c_byte * 48)]


class HEADER(ctypes.Structure):
    _fields_ = [('type', ctypes.c_uint32), ('size', ctypes.c_uint32), ('adapterId', LUID), ('id', ctypes.c_uint32)]


class ADV_COLOR(ctypes.Structure):
    _fields_ = [('header', HEADER), ('value', ctypes.c_uint32), ('colorEncoding', ctypes.c_uint32),
                ('bitsPerColorChannel', ctypes.c_uint32)]


class SDR_WHITE(ctypes.Structure):
    _fields_ = [('header', HEADER), ('SDRWhiteLevel', ctypes.c_uint32)]


class TARGET_NAME(ctypes.Structure):
    _fields_ = [('header', HEADER), ('flags', ctypes.c_uint32), ('outputTechnology', ctypes.c_uint32),
                ('edidManufactureId', ctypes.c_uint16), ('edidProductCodeId', ctypes.c_uint16),
                ('connectorInstance', ctypes.c_uint32), ('monitorFriendlyDeviceName', ctypes.c_wchar * 64),
                ('monitorDevicePath', ctypes.c_wchar * 128)]


class SOURCE_NAME(ctypes.Structure):
    _fields_ = [('header', HEADER), ('viewGdiDeviceName', ctypes.c_wchar * 32)]


ENCODING = {0: 'RGB', 1: 'YCbCr444', 2: 'YCbCr422', 3: 'YCbCr420', 4: 'Intensity'}


def display_info():
    u = ctypes.windll.user32
    n_path, n_mode = ctypes.c_uint32(), ctypes.c_uint32()
    QDC_ONLY_ACTIVE_PATHS = 2
    if u.GetDisplayConfigBufferSizes(QDC_ONLY_ACTIVE_PATHS, ctypes.byref(n_path), ctypes.byref(n_mode)):
        return ['（讀不到螢幕設定）']
    paths = (PATH_INFO * n_path.value)()
    modes = (MODE_INFO * n_mode.value)()
    if u.QueryDisplayConfig(QDC_ONLY_ACTIVE_PATHS, ctypes.byref(n_path), paths, ctypes.byref(n_mode), modes, None):
        return ['（讀不到螢幕設定）']
    out = []
    for i in range(n_path.value):
        t = paths[i].targetInfo
        s = paths[i].sourceInfo
        name = TARGET_NAME()
        name.header = HEADER(2, ctypes.sizeof(TARGET_NAME), t.adapterId, t.id)
        u.DisplayConfigGetDeviceInfo(ctypes.byref(name))
        src = SOURCE_NAME()
        src.header = HEADER(1, ctypes.sizeof(SOURCE_NAME), s.adapterId, s.id)
        u.DisplayConfigGetDeviceInfo(ctypes.byref(src))
        adv = ADV_COLOR()
        adv.header = HEADER(9, ctypes.sizeof(ADV_COLOR), t.adapterId, t.id)
        r_adv = u.DisplayConfigGetDeviceInfo(ctypes.byref(adv))
        white = SDR_WHITE()
        white.header = HEADER(11, ctypes.sizeof(SDR_WHITE), t.adapterId, t.id)
        r_white = u.DisplayConfigGetDeviceInfo(ctypes.byref(white))
        line = f'{src.viewGdiDeviceName}（{name.monitorFriendlyDeviceName or "螢幕名稱不明"}）'
        if r_adv == 0:
            v = adv.value
            line += (f'：HDR 支援 {"是" if v & 1 else "否"}、HDR 開啟 {"是" if v & 2 else "否"}'
                     f'、色彩編碼 {ENCODING.get(adv.colorEncoding, adv.colorEncoding)}、每色 {adv.bitsPerColorChannel} 位元')
        else:
            line += f'：讀不到 HDR 資訊（錯誤 {r_adv}）'
        if r_white == 0:
            line += f'、SDR 內容亮度 {white.SDRWhiteLevel / 1000 * 80:.0f} nits（預設 80）'
        out.append(line)
    return out


# ── 截圖 ─────────────────────────────────────────────
def grab_gdi(region):
    """GDI BitBlt：傳統截圖方式（跟大部分截圖軟體一樣）。回傳 BGR。"""
    import win32con
    import win32gui
    import win32ui
    l, t, r, b = region
    w, h = r - l, b - t
    hdc = win32gui.GetDC(0)
    src = win32ui.CreateDCFromHandle(hdc)
    mem = src.CreateCompatibleDC()
    bmp = win32ui.CreateBitmap()
    bmp.CreateCompatibleBitmap(src, w, h)
    mem.SelectObject(bmp)
    mem.BitBlt((0, 0), (w, h), src, (l, t), win32con.SRCCOPY)
    raw = bmp.GetBitmapBits(True)
    img = np.frombuffer(raw, np.uint8).reshape(h, w, 4)[:, :, :3].copy()
    win32gui.DeleteObject(bmp.GetHandle())
    mem.DeleteDC()
    src.DeleteDC()
    win32gui.ReleaseDC(0, hdc)
    return img


def grab_dxcam(region, tries=40):
    """dxcam（DXGI 畫面複製）：統計工具用的方式。畫面沒變化時會回傳 None，多試幾次。"""
    import dxcam
    cam = dxcam.create(output_color='BGR')
    try:
        sw, sh = cam.width, cam.height
        l, t, r, b = region
        reg = (max(0, l), max(0, t), min(sw, r), min(sh, b))
        for _ in range(tries):
            f = cam.grab(region=reg)
            if f is not None:
                return f, reg
            time.sleep(0.03)
        return None, reg
    finally:
        try:
            cam.release()
        except Exception:
            pass


def mask_uid(img):
    img = img.copy()
    H, W = img.shape[:2]
    img[int(0.93 * H):H, max(0, int(W - 0.55 * H)):W] = 0
    return img


def small(img, w=1280):
    H, W = img.shape[:2]
    return img if W <= w else cv2.resize(img, (w, int(H * w / W)), interpolation=cv2.INTER_AREA)


def curve(ref, got):
    """傳統截圖的亮度 → 工具截到的亮度（同一個像素，取中位數）。只用兩張都沒在動的像素。"""
    a = cv2.cvtColor(ref, cv2.COLOR_BGR2GRAY).astype(np.int32)
    b = cv2.cvtColor(got, cv2.COLOR_BGR2GRAY).astype(np.int32)
    rows = []
    for lo in range(0, 256, 16):
        m = (a >= lo) & (a < lo + 16)
        if m.sum() > 200:
            rows.append((lo + 8, int(np.median(b[m])), int(m.sum())))
    return rows


def main():
    for st in (sys.stdout, sys.stderr):
        try:
            st.reconfigure(errors='replace')      # 主控台字碼頁（GBK、Big5）印不出的字用 ? 代替，不要中斷
        except Exception:
            pass
    ap = argparse.ArgumentParser()
    ap.add_argument('--delay', type=int, default=8)
    a = ap.parse_args()
    lines = [f'擷取診斷　{datetime.now():%Y-%m-%d %H:%M:%S}',
             f'Windows {platform.version()}　Python {platform.python_version()}', '', '【螢幕】']
    try:
        lines += display_info()
    except Exception as e:
        lines.append(f'（讀取失敗：{e!r}）')
    print('\n'.join(lines))
    print(f'\n請在 {a.delay} 秒內切到原神，最好打開一件聖遺物的詳情（米白色的卡片），然後不要動…')
    for i in range(a.delay, 0, -1):
        print(f'  {i}…', flush=True)
        time.sleep(1)

    from capture import find_game_window
    info = find_game_window()
    if info is None:
        lines += ['', '找不到原神視窗：改截整個主螢幕。']
        u = ctypes.windll.user32
        region = (0, 0, u.GetSystemMetrics(0), u.GetSystemMetrics(1))
    else:
        region = info[1]
        lines += ['', f'原神視窗：{region[2] - region[0]}×{region[3] - region[1]}，位置 {region[:2]}']

    dx, reg = grab_dxcam(region)
    gdi = grab_gdi(reg)
    dx2, _ = grab_dxcam(region)          # 前後各一張：確認兩張 dxcam 之間畫面沒在動
    lines += ['', '【比較】（數值是 0～255 的平均亮度）']
    if dx is None:
        lines.append('dxcam 拿不到畫面（畫面完全沒有變化時會這樣，請重試一次並稍微移動一下滑鼠）')
    else:
        moving = float(np.abs(dx.astype(np.int16) - dx2.astype(np.int16)).mean()) if dx2 is not None else None
        g_mean = gdi.reshape(-1, 3).mean(0)[::-1]
        d_mean = dx.reshape(-1, 3).mean(0)[::-1]
        lines.append(f'傳統截圖（GDI）平均 RGB：{np.round(g_mean, 1).tolist()}')
        lines.append(f'工具擷取（dxcam）平均 RGB：{np.round(d_mean, 1).tolist()}')
        lines.append(f'兩次 dxcam 之間的變化：{moving:.1f}（大於 3 表示畫面在動，比較不準）' if moving is not None else '')
        black = gdi.max() < 10
        if black:
            lines.append('GDI 截到全黑（遊戲可能是獨占全螢幕），沒辦法比較；請把原神改成無邊框或視窗模式再試一次。')
        else:
            lines += ['', '亮度對應（傳統截圖 → 工具擷取，像素數）：']
            for x, y, n in curve(gdi, dx):
                lines.append(f'  {x:3d} → {y:3d}　（{n}）')
            mid = [(x, y) for x, y, _ in curve(gdi, dx) if 60 <= x <= 230 and y > 0]
            if mid:
                ks = [np.log(y / 255) / np.log(x / 255) for x, y in mid]
                k = float(np.median(ks))
                lines.append(f'\n估計：工具擷取 約等於 傳統截圖 ^ {k:.2f}（1.00＝一樣；2 左右＝多套了一次 gamma，通常是 HDR 開啟）')
        out = os.path.join(os.path.expanduser('~'), 'Desktop', f'sywdatalab擷取診斷-{datetime.now():%Y%m%d-%H%M%S}')
        os.makedirs(out, exist_ok=True)
        cv2.imencode('.png', small(mask_uid(gdi)))[1].tofile(os.path.join(out, '傳統截圖_GDI.png'))
        cv2.imencode('.png', small(mask_uid(dx)))[1].tofile(os.path.join(out, '工具擷取_dxcam.png'))
        with open(os.path.join(out, '報告.txt'), 'w', encoding='utf-8') as f:
            f.write('\n'.join(lines) + '\n')
        zpath = out + '.zip'
        with zipfile.ZipFile(zpath, 'w', zipfile.ZIP_DEFLATED) as z:
            for fn in os.listdir(out):
                z.write(os.path.join(out, fn), fn)
        lines += ['', f'結果已存到：{zpath}', '（兩張截圖右下角的 UID 已塗掉）請把這個 zip 傳回來。']
    print('\n'.join(lines[lines.index('【比較】（數值是 0～255 的平均亮度）') - 1:]))


if __name__ == '__main__':
    try:
        main()
    except Exception:
        import traceback
        traceback.print_exc()
    input('\n按 Enter 關閉…')
