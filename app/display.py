"""螢幕的 HDR 狀態，以及 GDI（傳統截圖）擷取。

2026-12-03：有測試者的工具截圖中間調被壓暗（約等於正確畫面的 2.1 次方），診斷確定是 Windows 開了 HDR：
DXGI 畫面複製（dxcam）在 HDR 時拿到的畫面沒有正確轉換；GDI BitBlt 會由 Windows 轉回 SDR，顏色正確。
開發機開 HDR（SDR 內容亮度 240 nits）時則相反：dxcam 過曝，米白卡片變 255、灰色字（待激活詞條）OCR 讀不到；
GDI 兩台都正確（卡片 238,232,221，跟錄屏一致），OCR 四條詞條都讀得到。
所以原神所在的螢幕開了 HDR 時改用 GDI（較慢，但工具平常本來就低頻擷取）。
HDR 狀態用 DisplayConfig API 讀（跟 tools/capture_diag.py 相同）。
"""
import ctypes
from ctypes import wintypes

import numpy as np


class _LUID(ctypes.Structure):
    _fields_ = [('LowPart', wintypes.DWORD), ('HighPart', wintypes.LONG)]


class _PATH_SOURCE(ctypes.Structure):
    _fields_ = [('adapterId', _LUID), ('id', ctypes.c_uint32), ('modeInfoIdx', ctypes.c_uint32), ('statusFlags', ctypes.c_uint32)]


class _PATH_TARGET(ctypes.Structure):
    _fields_ = [('adapterId', _LUID), ('id', ctypes.c_uint32), ('modeInfoIdx', ctypes.c_uint32),
                ('outputTechnology', ctypes.c_uint32), ('rotation', ctypes.c_uint32), ('scaling', ctypes.c_uint32),
                ('refreshRate_num', ctypes.c_uint32), ('refreshRate_den', ctypes.c_uint32),
                ('scanLineOrdering', ctypes.c_uint32), ('targetAvailable', wintypes.BOOL), ('statusFlags', ctypes.c_uint32)]


class _PATH_INFO(ctypes.Structure):
    _fields_ = [('sourceInfo', _PATH_SOURCE), ('targetInfo', _PATH_TARGET), ('flags', ctypes.c_uint32)]


class _MODE_INFO(ctypes.Structure):
    _fields_ = [('infoType', ctypes.c_uint32), ('id', ctypes.c_uint32), ('adapterId', _LUID), ('data', ctypes.c_byte * 48)]


class _HEADER(ctypes.Structure):
    _fields_ = [('type', ctypes.c_uint32), ('size', ctypes.c_uint32), ('adapterId', _LUID), ('id', ctypes.c_uint32)]


class _ADV_COLOR(ctypes.Structure):
    _fields_ = [('header', _HEADER), ('value', ctypes.c_uint32), ('colorEncoding', ctypes.c_uint32),
                ('bitsPerColorChannel', ctypes.c_uint32)]


class _SOURCE_NAME(ctypes.Structure):
    _fields_ = [('header', _HEADER), ('viewGdiDeviceName', ctypes.c_wchar * 32)]


def hdr_displays():
    """{GDI 裝置名稱（如 \\\\.\\DISPLAY1）: HDR 是否開啟}。讀不到回傳 {}。"""
    u = ctypes.windll.user32
    n_path, n_mode = ctypes.c_uint32(), ctypes.c_uint32()
    if u.GetDisplayConfigBufferSizes(2, ctypes.byref(n_path), ctypes.byref(n_mode)):    # 2＝只看使用中的
        return {}
    paths = (_PATH_INFO * n_path.value)()
    modes = (_MODE_INFO * n_mode.value)()
    if u.QueryDisplayConfig(2, ctypes.byref(n_path), paths, ctypes.byref(n_mode), modes, None):
        return {}
    out = {}
    for i in range(n_path.value):
        t, s = paths[i].targetInfo, paths[i].sourceInfo
        src = _SOURCE_NAME()
        src.header = _HEADER(1, ctypes.sizeof(_SOURCE_NAME), s.adapterId, s.id)
        adv = _ADV_COLOR()
        adv.header = _HEADER(9, ctypes.sizeof(_ADV_COLOR), t.adapterId, t.id)
        if u.DisplayConfigGetDeviceInfo(ctypes.byref(src)) or u.DisplayConfigGetDeviceInfo(ctypes.byref(adv)):
            continue
        out[src.viewGdiDeviceName] = bool(adv.value & 2)
    return out


def window_monitor(hwnd):
    """視窗主要所在的螢幕：(GDI 裝置名稱, (left, top, right, bottom))。"""
    import win32api, win32con
    info = win32api.GetMonitorInfo(win32api.MonitorFromWindow(hwnd, win32con.MONITOR_DEFAULTTONEAREST))
    return info['Device'], tuple(info['Monitor'])


def window_hdr(hwnd):
    """原神所在的螢幕是否開了 HDR；讀不到當作沒開（維持原本的擷取方式）。"""
    try:
        dev, _ = window_monitor(hwnd)
        return hdr_displays().get(dev, False)
    except Exception:
        return False


def grab_gdi(region):
    """GDI BitBlt 擷取螢幕座標區域，回傳 BGR（numpy, uint8）。"""
    import win32con, win32gui, win32ui
    l, t, r, b = region
    w, h = r - l, b - t
    hdc = win32gui.GetDC(0)
    src = mem = bmp = None
    try:
        src = win32ui.CreateDCFromHandle(hdc)
        mem = src.CreateCompatibleDC()
        bmp = win32ui.CreateBitmap()
        bmp.CreateCompatibleBitmap(src, w, h)
        mem.SelectObject(bmp)
        mem.BitBlt((0, 0), (w, h), src, (l, t), win32con.SRCCOPY)
        return np.frombuffer(bmp.GetBitmapBits(True), np.uint8).reshape(h, w, 4)[:, :, :3].copy()
    finally:
        if bmp is not None:
            win32gui.DeleteObject(bmp.GetHandle())
        if mem is not None:
            mem.DeleteDC()
        if src is not None:
            src.DeleteDC()
        win32gui.ReleaseDC(0, hdc)
