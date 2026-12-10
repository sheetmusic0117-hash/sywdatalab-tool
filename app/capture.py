"""畫面來源：即時擷取原神視窗，或讀錄屏（測試用）。

兩者都提供 frames()：產生 (t, frame)，t 是秒數（即時版是開始後經過的秒數）。
引擎每處理完一幀會告訴來源「下一幀想在幾秒後拿」，平常低頻、需要時全速。
"""
import ctypes
import time

import cv2

import display

GAME_EXES = ('yuanshen.exe', 'genshinimpact.exe')
GAME_TITLES = ('原神', 'Genshin Impact')

try:   # 座標用實際像素（高 DPI 縮放時，視窗座標才會跟擷取畫面一致）
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    pass


def find_game_window():
    """回傳原神視窗的 (hwnd, (left, top, right, bottom) 客戶區螢幕座標)，找不到回傳 None。"""
    import win32gui, win32process, win32api, win32con
    found = []

    def cb(hwnd, _):
        if not win32gui.IsWindowVisible(hwnd):
            return
        title = win32gui.GetWindowText(hwnd)
        if not any(t in title for t in GAME_TITLES):
            return
        try:
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            h = win32api.OpenProcess(win32con.PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
            exe = win32process.GetModuleFileNameEx(h, 0).lower()
        except Exception:
            exe = ''
        if exe.endswith(GAME_EXES):
            found.append(hwnd)
    win32gui.EnumWindows(cb, None)
    if not found:
        return None
    hwnd = found[0]
    l, t, r, b = win32gui.GetClientRect(hwnd)
    (sl, st) = win32gui.ClientToScreen(hwnd, (l, t))
    (sr, sb) = win32gui.ClientToScreen(hwnd, (r, b))
    return hwnd, (sl, st, sr, sb)


def game_in_front(hwnd):
    import win32gui
    return win32gui.GetForegroundWindow() == hwnd


STALL_S = 1.0      # 原神在前景、卻這麼久拿不到新畫面 → 重建擷取（遊戲畫面一直在動，正常不會超過）
HDR_CHECK_S = 5.0  # 每隔幾秒重新確認原神所在的螢幕有沒有開 HDR（使用者可能中途切換）


class LiveSource:
    """DXGI 擷取原神視窗的客戶區。原神不在前景時暫停（避免把其他視窗當成遊戲畫面）。

    擷取停住的情況（2026-12-01 測試者回報：切到瀏覽器再切回來之後完全沒有畫面，狀態卻顯示正常、每秒 0 幀）：
    全螢幕切換、解析度改變、UAC、鎖定畫面都可能讓 Windows 的畫面複製失效，之後一直拿不到新畫面。
    最常發生在切換視窗的時候，所以原神從背景回到前景時就直接重建（約 0.1 秒）；
    沒有切換也可能失效（UAC、解析度改變），所以原神在前景超過 1 秒拿不到新畫面也重建。
    暫停原因寫進日誌與狀態（self.why）。

    HDR（2026-12-03）：原神所在的螢幕開了 HDR 時，DXGI 畫面複製拿到的畫面中間調被壓暗（約正確值的 2.1 次方），
    改用 GDI 傳統截圖（Windows 會轉回正確的顏色）。self.method 是目前用的方式：'dxgi' 或 'gdi'。"""

    def __init__(self, fps=60, log=print, should_stop=lambda: False):
        self.fps = fps
        self.log = log
        self.stopped = False
        # 原神最小化或不在前景時 frames() 在裡面等、不會交出畫面，外面的 run() 就檢查不到「結束」：
        # 這裡自己檢查，否則結束工具要等到原神回到前景（2026-12-09）
        self.should_stop = should_stop
        self.why = None              # 目前沒有在處理畫面的原因（狀態顯示用）；None＝正常
        self.cam = None
        self.method = 'dxgi'
        self._make_cam()

    def _make_cam(self):
        import dxcam
        if self.cam is not None:
            try:
                self.cam.release()
            except Exception:
                pass
            self.cam = None
        try:
            self.cam = dxcam.create(output_color='BGR')
        except Exception as e:
            self.log(f'── 擷取：建立失敗（{e!r}），稍後重試')

    def _set_why(self, why):
        """狀態列一律顯示；日誌只記真的有問題的（擷取卡住、失敗、視窗超出螢幕），切到別的視窗是正常操作不記。"""
        if why == self.why:
            return
        quiet = lambda w: w is None or w.startswith('暫停（原神不在前景）')
        if not quiet(why):
            self.log('── 擷取：' + why)
        elif why is None and not quiet(self.why):
            self.log('── 擷取：恢復正常')
        self.why = why

    def frames(self):
        t0 = time.perf_counter()
        wait = 0.0
        last_frame = time.perf_counter()
        rebuilds = 0
        was_front = True
        hdr_checked = -HDR_CHECK_S
        while not self.stopped:
            if self.should_stop():
                return
            if wait > 0:
                time.sleep(wait)
            info = find_game_window()
            if info is None:
                yield None, None          # 遊戲已關閉
                return
            hwnd, region = info
            if not game_in_front(hwnd):
                self._set_why('暫停（原神不在前景）')
                wait, last_frame, was_front = 0.2, time.perf_counter(), False
                continue
            if not was_front:
                was_front = True
                self._make_cam()             # 剛切回原神：擷取最可能在切換時失效，直接重建
                last_frame = time.perf_counter()
                hdr_checked = -HDR_CHECK_S
            if time.perf_counter() - hdr_checked >= HDR_CHECK_S:
                hdr_checked = time.perf_counter()
                method = 'gdi' if display.window_hdr(hwnd) else 'dxgi'
                if method != self.method:
                    self.method = method
                    self.log('── 擷取：原神所在的螢幕開了 HDR，改用傳統截圖（GDI）' if method == 'gdi'
                             else '── 擷取：螢幕沒有開 HDR，改回 DXGI 畫面複製')
                    if method == 'dxgi':
                        self._make_cam()
                        last_frame = time.perf_counter()
            if region[2] - region[0] < 320:
                self._set_why('暫停（原神視窗太小或已最小化）')
                wait, last_frame = 0.5, time.perf_counter()
                continue
            frame = None
            clipped = None
            try:
                if self.method == 'gdi':
                    _, (ml, mt, mr, mb) = display.window_monitor(hwnd)
                    l, t, r, b = region
                    cl = (max(ml, l), max(mt, t), min(mr, r), min(mb, b))
                    if cl != tuple(region):
                        clipped = cl
                    region = cl
                    if region[2] - region[0] < 320 or region[3] - region[1] < 240:
                        self._set_why('暫停（原神視窗大部分在螢幕外）')
                        wait, last_frame = 0.5, time.perf_counter()
                        continue
                    frame = display.grab_gdi(region)
                elif self.cam is not None:
                    # 視窗模式時標題列會把遊戲畫面往下推、或視窗有一部分移到螢幕外：區域超出螢幕時 dxcam 直接報錯
                    # （2026-12-01 使用者把畫面比例改成 1440×1080 時一直重試）。只擷取螢幕上看得到的部分
                    sw, sh = getattr(self.cam, 'width', None), getattr(self.cam, 'height', None)
                    if sw and sh:
                        l, t, r, b = region
                        cl = (max(0, l), max(0, t), min(sw, r), min(sh, b))
                        if cl != tuple(region):
                            clipped = cl
                        region = cl
                    if region[2] - region[0] < 320 or region[3] - region[1] < 240:
                        self._set_why('暫停（原神視窗大部分在螢幕外，或不在主螢幕上）')
                        wait, last_frame = 0.5, time.perf_counter()
                        continue
                    frame = self.cam.grab(region=region)
            except Exception as e:      # 例如視窗在主螢幕以外的螢幕（目前只支援主螢幕）
                self._set_why(f'擷取失敗（{type(e).__name__}：{e}；原神要在主螢幕上）')
            if frame is None:            # 畫面沒有變化時 dxcam 會回傳 None
                if time.perf_counter() - last_frame > STALL_S:
                    rebuilds += 1
                    self._set_why(f'{STALL_S:g} 秒沒有新畫面，重新建立擷取（第 {rebuilds} 次）')
                    self._make_cam()
                    last_frame = time.perf_counter()
                wait = 1 / self.fps
                continue
            last_frame = time.perf_counter()
            self._set_why('原神視窗有一部分在螢幕外，只擷取看得到的部分（建議全螢幕或把視窗移回螢幕內）' if clipped else None)
            wait = yield time.perf_counter() - t0, frame
            wait = wait or 0.0

    def stop(self):
        self.stopped = True


class VideoSource:
    """讀錄屏當作即時畫面（測試引擎用）。realtime=True 會照影片時間播放；否則盡快處理。
    引擎要求的間隔會換算成跳過的幀數，行為與即時版相同。"""

    def __init__(self, path, realtime=False, start=0.0, end=None):
        self.cap = cv2.VideoCapture(path)
        self.fps = self.cap.get(cv2.CAP_PROP_FPS) or 60
        self.realtime = realtime
        self.start, self.end = start, end
        self.stopped = False

    def frames(self):
        cap, fps = self.cap, self.fps
        idx = int(self.start * fps)
        cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
        next_t = self.start
        wall0 = time.perf_counter()
        while not self.stopped:
            # 跳到引擎想要的時間點（grab 只解碼不轉換，比 read 快）
            while idx / fps < next_t - 1e-6:
                if not cap.grab():
                    return
                idx += 1
            ok, frame = cap.read()
            if not ok:
                return
            t = idx / fps
            idx += 1
            if self.end is not None and t > self.end:
                return
            if self.realtime:
                lag = (t - self.start) - (time.perf_counter() - wall0)
                if lag > 0:
                    time.sleep(lag)
            wait = yield t, frame
            next_t = t + max(wait or 0.0, 1 / fps)

    def stop(self):
        self.stopped = True
