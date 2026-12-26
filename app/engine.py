"""即時引擎：逐幀處理畫面，像素檢查在擷取執行緒做，OCR 丟給背景執行緒。

畫面處理（每幀都很便宜）：
- 左上角 W/S 圖示 → 進入強化／重塑頁（分層狀態機，見實作計畫）
- 米白詳情卡 → 讀卡（掉落、合成台、強化素材、背包查看）＋每幀看鎖頭
- 強化頁標題列變橘 → 全速，挑乾淨的幀成組送 OCR，讀到完整結果就停

OCR 一次約 1～3 秒，不能擋住擷取，否則會漏掉快速的畫面（例如 0.3 秒的掉落卡、解鎖後馬上切走）。
所以需要 OCR 的畫面複製一份放進佇列，由單一背景執行緒依序處理（先進先出，結果的時間順序不會亂）。
"""
import collections
import os
import queue
import sys
import threading
import time

import numpy as np

PROTO = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'proto')
sys.path.insert(0, os.path.abspath(PROTO))

from scan_video import find_card, thumb, card_locked, read_card, card_context  # noqa: E402
from parse import parse_card  # noqa: E402
from panel import (read_panel, read_dialog, has_dialog, read_crumb, read_detail,  # noqa: E402
                   header_orange, ws_badge, white_sweep, has_choice, choice_pick, read_choice, reshape_marks)
from scan_upgrade import (panel_thumb, valid, settled, sub_sig, assemble,  # noqa: E402
                          STABLE, TEXT_STABLE, TEXT_CHANGE, HEADER_GAP, MIN_STEP)
from stats_table import slot_id  # noqa: E402
from uid import read_uid_frame  # noqa: E402
from reward import reward_tiles, tiles_sig, read_reward, five_star_artifacts  # noqa: E402
import screen  # noqa: E402
import lang  # noqa: E402

# 各狀態下想要的取樣間隔（秒）
RATE_IDLE = 0.1      # 找詳情卡與 W/S 圖示（掉落卡最短只停 0.3 秒，要 10 Hz）
RATE_CARD = 1 / 30   # 有詳情卡時：每幀看鎖頭（解鎖後馬上切走也要抓到）
RATE_PAGE = 0.1      # 強化／重塑頁
RATE_BURST = 0.0     # 強化結果：全速
CARD_FIND = 0.2      # 有卡片時，每 0.2 秒重新定位一次卡片
CARD_THUMB = 0.05    # 取卡片縮圖判斷穩定的間隔
SAME_CARD = 0.3      # 縮圖差異低於這個值＝同一張卡（不重讀）
BURST_MAX = 3        # 每一步最多送幾張候選幀
BURST_FROM = 0.35    # 觸發後幾秒才開始挑（實測 0.25～0.29 秒副詞條才揭曉完）
DEBUG = bool(os.environ.get('ENGINE_DEBUG'))
RW_EVERY = 0.2       # 沒有詳情卡時，每 0.2 秒找一次獲得列表（約 12 毫秒）
RW_GAP = 2.0         # 列表（或列表上點開的卡）消失超過 2 秒，這一批結束
UID_RECHECK = 20.0   # 已知 UID 時，每隔這麼久（看到詳情卡、進強化頁時）再讀一次：遊戲裡換帳號不用關遊戲
PAUSE_GAP = 1.0      # 兩幀之間隔這麼久＝這段沒有畫面（原神不在前景、最小化、暫停記錄；正常最多 0.2 秒一幀）
SYNTH_WINDOW = 120.0 # 獲得列表前 2 分鐘內有合成台確認框 → 來源是合成台
UI_EVERY = 0.15     # 每 0.15 秒看一次右下角按鈕（外觀沒變就用快取，變了才交給介面讀字執行緒）
PAGE_CONFIRM = 3.0  # 只看到 W/S 圖示時暫時進入強化頁；這麼久還沒從按鈕確認是強化／重塑頁就放棄
ELSEWHERE_LEAVE = 1.0  # 按鈕確定是其他介面（準備、角色、背包…）持續這麼久就離開強化頁
SESSION_END = 15.0   # W/S 圖示消失超過 15 秒才算離開強化頁（打開素材格子時圖示會被蓋住，可能好幾秒）
# 停在強化／重塑頁這麼久沒有動作（強化、確認框、重塑選擇）就先寫入這段紀錄，之後再強化算新的一段
# （2026-12-10：強化完停在強化頁 8 分鐘，紀錄要等離開強化頁才出現）
IDLE_COMMIT = 20.0


def pack(frame):
    """排隊中的畫面先壓成高品質 JPEG（1440p 從約 11MB 降到約 0.5MB），輪到時再解開。
    OCR 跟不上時佇列可能堆幾十件，整張保留會吃掉大量記憶體。"""
    import cv2
    return cv2.imencode('.jpg', frame, [cv2.IMWRITE_JPEG_QUALITY, 95])[1]


def unpack(buf):
    import cv2
    return cv2.imdecode(buf, cv2.IMREAD_COLOR)


def card_thumb(crop):
    """卡片縮圖，但把 +N 那一列右邊的鎖頭與星號遮掉：切換鎖頭不算換卡（否則同一張卡會重複送 OCR）。"""
    c = crop.copy()
    w = c.shape[1]
    c[int(0.72 * w):int(0.86 * w), int(0.70 * w):] = 128
    return thumb(c)


SAME_TEXT = 0.01    # 副詞條文字差異低於這個比例＝同一張卡
SWAP_CARD = 2.0     # 同一次出現中縮圖差異超過這個值＝明顯換了一張卡，不必等文字停住
SETTLE_TEXT = 0.004 # 和上一次取樣的文字差異低於這個比例＝文字已經停住（淡入結束、游標沒在字上移動）


def card_text(crop):
    """卡片副詞條那幾行的深色文字遮罩（原解析度，不縮小）。
    同一部位同名、數值不同的兩件，平均縮圖只差 0.46～1.04，離「同一張卡」的門檻 0.3 太近，
    只差一個數字的兩件更可能低於門檻（2026-12-25：合成台一次 10 件、活動獎勵一次好幾件，
    同名的第二件被當成「同一張／回到上一張」而沒讀，「沒點開」的比例因此異常地高）。
    原解析度下同一張卡的文字像素完全一樣（鎖頭切換也一樣）。"""
    import cv2
    h, w = crop.shape[:2]
    r = crop[int(0.44 * h):int(0.62 * h), int(0.06 * w):int(0.94 * w)]
    if r.size == 0:
        return None
    return cv2.cvtColor(r, cv2.COLOR_BGR2GRAY) < 120


def same_piece(a, b):
    """兩次讀卡的結果是不是同一件（2026-12-26）。
    卡片淡入、游標停在副詞條上時，同一張卡會被再送 OCR 一次，讀到的字偶爾有差：
    多讀一位數（2.7→2.75）、少讀一位數（3.9→9）、少一行。這些不算不同件；
    真正不同的兩件，至少有一條副詞條不一樣，或數值差一個檔位以上（暴擊率 0.3 以上、固定值 2 以上）。"""
    if a.get('slot') != b.get('slot') or a.get('level') != b.get('level'):
        return False
    sa = {x['stat']: x['value'] for x in a.get('subs') or [] if x.get('stat')}
    sb = {x['stat']: x['value'] for x in b.get('subs') or [] if x.get('stat')}
    small, big = (sa, sb) if len(sa) <= len(sb) else (sb, sa)
    if len(small) < 2 or not set(small) <= set(big):
        return False

    def close(x, y):
        if x is None or y is None:
            return True
        if abs(x - y) <= 0.06 or abs(x - y) <= 0.6 and max(x, y) >= 10:
            return True
        fx, fy = f'{x:g}', f'{y:g}'
        lo, hi = sorted((fx, fy), key=len)
        return len(lo) < len(hi) and (hi.endswith(lo) or hi.startswith(lo))

    return all(close(v, big[k]) for k, v in small.items())


def text_diff(a, b):
    """兩個文字遮罩不同的像素 ÷ 文字像素。寧可判成不同：多讀一次同一張卡，writer 會當重複略過；
    判成相同卻是不同件，那件就漏了。"""
    if a is None or b is None or a.shape != b.shape:
        return 1.0
    return (a != b).sum() / max(1, a.sum(), b.sum())


class OcrWorker(threading.Thread):
    """單一背景執行緒依序執行工作（RapidOCR 不保證可多執行緒共用）。"""

    def __init__(self, log, code=lang.DEFAULT):
        super().__init__(daemon=True)
        self.code = code
        self.want = code            # 要換成的語言（換模型在這個執行緒裡、下一件工作之前做）
        self.ocr = lang.make_ocr(code, log=log, intra_op_num_threads=4, inter_op_num_threads=1)
        self.q = queue.Queue()
        self.log = log
        self.busy_s = 0.0
        self.done = 0
        self.kinds = {}

    def submit(self, fn, kind='其他'):
        self.kinds[kind] = self.kinds.get(kind, 0) + 1
        self.q.put(fn)

    def pending(self):
        return self.q.unfinished_tasks

    def run(self):
        while True:
            fn = self.q.get()
            if fn is None:
                self.q.task_done()
                return
            t0 = time.perf_counter()
            if self.want != self.code:
                self._switch()
            try:
                fn(self.ocr)
            except Exception as e:  # 單一工作失敗不影響其他
                self.log(f'背景工作錯誤：{e!r}')
            self.busy_s += time.perf_counter() - t0
            self.done += 1
            self.q.task_done()

    def _switch(self):
        code = self.want
        try:
            if lang.same_model(code, self.code):     # 同一個辨識模型（簡繁都用內建模型）：不用重新載入
                self.ocr.pack = lang.get(code)
            else:
                self.ocr = lang.make_ocr(code, log=self.log, intra_op_num_threads=4, inter_op_num_threads=1)
            self.code = code
        except Exception as e:
            self.log(f'換辨識模型失敗：{e!r}')
            self.want = self.code

    def stop(self):
        self.q.put(None)


class UiReader(threading.Thread):
    """讀右下角按鈕文字判斷介面（proto/screen.py）。用自己的辨識器，不跟詳情卡、強化面板排隊；
    只處理最新的一個請求，結果依按鈕外觀快取。"""

    def __init__(self, log, code=lang.DEFAULT):
        super().__init__(daemon=True, name='ui-reader')
        self.log = log
        self.code = self.want = code
        self.ocr = None
        self.ready = threading.Event()
        self.lock = threading.Lock()
        self.cache = {}
        self.req = None
        self.latest = None          # (請求那一幀的時間, 結果)：外觀一直在變時（半透明按鈕背後的星空）用最新一次的結果
        self.cv = threading.Condition()
        self.stopped = False
        self.reads = 0

    def request(self, sig, cs, t):
        with self.cv:
            self.req = (sig, {k: v.copy() for k, v in cs.items()}, t)
            self.cv.notify()

    def lookup(self, sig):
        return self.cache.get(sig)

    def read_now(self, sig, cs):
        """同步讀（錄屏測試用：錄屏跑得比實際時間快，非同步讀會來不及）。"""
        self.ready.wait()
        self._ensure_model()
        with self.lock:
            res = screen.read_slots(self.ocr, cs)
        self.cache[sig] = res
        return res

    def _ensure_model(self):
        if self.want == self.code:
            return
        try:
            if not lang.same_model(self.want, self.code):
                with self.lock:
                    self.ocr = lang.make_ocr(self.want, intra_op_num_threads=2, inter_op_num_threads=1)
                self.cache.clear()
            self.ocr.pack = lang.get(self.want)
            self.code = self.want
        except Exception as e:
            self.log(f'介面讀字換模型失敗：{e!r}')
            self.want = self.code

    def run(self):
        self.ocr = lang.make_ocr(self.code, intra_op_num_threads=2, inter_op_num_threads=1)
        self.ready.set()
        while not self.stopped:
            with self.cv:
                while self.req is None and not self.stopped:
                    self.cv.wait(0.5)
                req, self.req = self.req, None
            if req is None:
                continue
            sig, cs, t = req
            self._ensure_model()
            try:
                with self.lock:
                    res = screen.read_slots(self.ocr, cs)
            except Exception as e:
                self.log(f'介面讀字錯誤：{e!r}')
                res = (None, {})
            if len(self.cache) > 2000:
                self.cache.clear()
            self.cache[sig] = res
            self.latest = (t, res)
            self.reads += 1

    def stop(self):
        with self.cv:
            self.stopped = True
            self.cv.notify()


class Engine:
    def __init__(self, sink, log=print, snap_dir=None, sync_ui=False, lang_setting='auto', lang_last=None, on_lang=None):
        self.sink = sink
        self.sync_ui = sync_ui      # 錄屏測試：介面按鈕同步讀          # 寫入端：card()、lock()、events()、set_uid()
        self.log = log
        self.snap_dir = snap_dir or os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '本地資料', '快照')
        # 遊戲介面語言（proto/lang/）：lang_setting＝'auto'（依畫面文字判斷）或指定的語言；
        # 自動時先沿用上次判斷的結果（lang_last），判斷出不同的語言就換辨識模型，並呼叫 on_lang(代碼) 讓設定記住
        self.lang_setting = lang_setting if lang_setting in lang.PACKS else 'auto'
        self.lang = self.lang_setting if self.lang_setting != 'auto' else (lang_last if lang_last in lang.PACKS else lang.DEFAULT)
        self.on_lang = on_lang
        self.detector = lang.Detector()
        self.lang_hint = None        # 手動設定時，畫面看起來是別的語言：只提示一次
        self.probe_t = -1e9          # 上次判斷語言的時間（time.monotonic）
        how = '自動判斷，先沿用上次的結果' if self.lang_setting == 'auto' else '手動設定'
        self.log(f'介面語言：{lang.get(self.lang).name}（{how}）'
                 + ('' if lang.has_model(self.lang) else '・找不到這個語言的辨識模型，先用預設模型'))
        self.worker = OcrWorker(log, self.lang)
        self.worker.start()
        self.state = 'idle'
        self.frames = 0
        # 保留截圖（測試用）：設成資料夾路徑後，每張送去讀字的畫面都另存一份，檔名含影片／遊戲內秒數與種類，對得上工作日誌
        self.shot_dir = None
        self.shots = 0
        # 詳情卡
        self.card_box, self.card_find_t = None, -1e9
        self.card_prev = None      # 上一個取樣的卡片縮圖（判斷穩定）
        self.card_last = None      # 上一張送去 OCR 的卡片縮圖（判斷換卡）
        self.card_seq = 0          # 最後一個編號（新卡 +1）
        self.card_cur = 0          # 畫面上這張卡的編號：回到最近讀過的卡時是那張的編號，鎖頭要記在它上面
        self.card_last_text = None # 上一張送去 OCR 的卡片副詞條文字（card_text）
        self.card_recent = collections.deque(maxlen=6)   # 最近讀過的卡片：(縮圖, 副詞條文字, 編號)
        self.card_prev_text = None # 上一次取樣的副詞條文字（判斷文字停住了沒）
        self.card_arts = collections.deque(maxlen=8)     # 最近記下的卡片讀字結果：(編號, 時間, 內容)
        self.card_alias = {}       # 被判成同一件的重讀編號 → 原本的編號（之後的鎖頭記在原本那件）
        self.card_vis = None       # 這次卡片出現：{'t0', 'read', 'stable'}（沒讀到就消失時記一行日誌，查漏記用）
        self.card_lock = None
        self.lock_pending = None
        self.card_retry = None     # (seq, 第幾次, 最早重讀時間)：卡片 OCR 讀不出來（例如提示文字蓋住等級）時，同一張卡再讀
        self.card_thumb_t = -1e9
        self.card_steady = False   # 上一次取縮圖時卡片已經穩定（穩定後才改回每 0.2 秒定位一次）
        # 獲得列表（一批）
        self.rw, self.rw_t, self.last_synth = None, -1e9, -1e9
        self.feed_t = None         # 上一幀的時間（判斷中間有沒有一段沒畫面）
        # 介面（右下角按鈕）
        self.ui = UiReader(log, self.lang)
        self.ui.start()
        self.ui_t, self.ui_sig, self.ui_req_t, self.ui_used_t = -1e9, None, -1e9, -1e9
        self.screen, self.screen_t = None, -1e9      # 最近一次認出的介面標籤（screen.NAMES）
        self.alive_t = -1e9                          # 最近一次看到強化／重塑頁的按鈕
        self.elsewhere_since = None                  # 按鈕確定是其他介面，從何時開始
        self.ws_rejected = False                     # 這次 W/S 已確認不是強化頁：圖示消失前不再暫時進入
        # UID
        self.uid_state = 'unknown'   # unknown／pending／known
        self.uid, self.uid_t = None, -1e9    # 目前的 UID、上次讀 UID 的時間
        # 強化／重塑（與 scan_upgrade 相同的參數與流程）
        self._reset_upgrade()

    def _reset_upgrade(self):
        self.items = []            # 這次進入強化頁期間的快照與確認框（由背景執行緒寫入）
        self.last_badge = -1e9
        self.last_ho, self.last_onset = -1e9, -1e9
        self.prev = None
        self.last_mask = None
        self.retry_at = 0.0
        self.dialog_done = False
        self.session_steps = 0
        self.exit_tries = 0
        # 每場各自一份（跟 burst 一樣由工作帶著走）：讀字排隊時，上一場的詳情頁可能在下一場離開之後才讀完，
        # 共用旗標會讓下一場的詳情頁被當成讀過而跳過（2026-12-20：流離者的晶淚 +20 的命中因此漏掉）
        self.exit = {'done': False}
        self.burst = None
        self.page_seq = 0
        self.choice = None         # 重塑選擇畫面「请选择要保留的结果」
        self.marks = None          # 重塑頁目前選了哪兩列（reshape_marks）
        self.page_ok = False       # 已由按鈕確認是強化／重塑頁（只看到 W/S 時是暫時進入）
        self.entered_t = -1e9
        self.activity_t = -1e9     # 最近一次強化／確認框／重塑選擇（IDLE_COMMIT 從這裡算）

    # ── 對外 ───────────────────────────────────────────────
    def feed(self, t, frame):
        """處理一幀，回傳下一幀想在幾秒後取得。"""
        self.frames += 1
        # 中間有一段沒畫面（切到別的視窗、最小化）：遊戲畫面在這段時間不會變（要回到原神才能操作），
        # 不能算成「列表消失」。以前切回來時同一個獲得列表被當成新的一批，記了一筆都沒點開的掉落、
        # 算進漏記比例（2026-12-05 使用者回報：點開後切到主畫面確認有記到，回來就多一筆）
        gap = t - self.feed_t if self.feed_t is not None else 0.0
        self.feed_t = t
        if gap > PAUSE_GAP and self.rw is not None:
            self.rw['last'] += gap
        badge = ws_badge(frame)
        if badge:
            self.last_badge = t
        elif self.ws_rejected and t - self.last_badge > 1.0:
            self.ws_rejected = False
        self._screen(t, frame)
        if self.state == 'idle':
            confirmed = self.screen in screen.PAGE and t - self.screen_t < 1.0
            if confirmed or (badge and not self.ws_rejected):
                # 按鈕認出強化／重塑頁＝確定進入；只看到 W/S 圖示＝暫時進入，等按鈕確認
                # （角色、探索派遣、信箱等選單也有 W/S 圖示，2026-12-01 誤判的原因）
                self.state = 'page'
                self._reset_upgrade()
                self.last_badge = t if badge else -1e9
                self.entered_t = t
                self.page_ok = confirmed
                self.log(f'{t:8.2f}s ── 進入{screen.NAMES[self.screen] if confirmed else "強化／重塑頁？（W/S 圖示，等按鈕確認）"}')
                self._want_uid(t, frame)
        # 詳情卡與獲得列表在任何狀態都要找：強化頁的「詳情」分頁、背包有詳情卡；
        # 而且一般畫面被誤判成強化頁時（2026-12-01 測試者回報），掉落才不會整段漏掉
        if self.state in ('page', 'burst'):
            w = self._upgrade(t, frame)
            w = min(w, self._cards(t, frame))
        else:
            w = self._cards(t, frame)
        self._reward(t, frame)
        # 列表待讀時要每 0.1 秒有一幀（見 _reward），平常 0.2 秒
        pending = self.rw is not None and self.rw.get('state') == 'new'
        return min(w, RW_EVERY / 2 if pending else RW_EVERY)

    def close(self):
        if self.state in ('page', 'burst'):
            self._end_session(0)
        self._rw_end(0)
        done = threading.Event()
        self.worker.submit(lambda ocr: done.set())
        done.wait()
        self.worker.stop()
        self.ui.stop()

    # ── 介面語言 ───────────────────────────────────────────
    def set_lang_setting(self, setting):
        """主畫面改了介面語言設定：馬上套用（指定語言就換模型；改回自動時沿用目前的，之後依畫面判斷）。"""
        self.lang_setting = setting if setting in lang.PACKS else 'auto'
        self.lang_hint = None
        self.detector.reset()
        if self.lang_setting != 'auto' and self.lang_setting != self.lang:
            self.lang = self.worker.want = self.ui.want = self.lang_setting
            self.log(f'介面語言：{lang.get(self.lang).name}（手動設定）')

    PROBE_FAST = 3       # 還沒確定時：每 3 秒最多判斷一次
    PROBE_SLOW = 600     # 已確定（最近幾次都是目前的語言）：每 10 分鐘再確認一次

    def _probe_due(self):
        v = self.detector.verdict()
        settled = v == self.lang or (v is not None and v == self.lang_hint)   # 手動設定、已提示過：不用一直判斷
        return time.monotonic() - self.probe_t >= (self.PROBE_SLOW if settled else self.PROBE_FAST)

    def _probe(self, ocr, texts=None, crops=None):
        """判斷介面語言（lang.probe：預設模型讀出的字裡，各語言專用字的個數）。在讀字執行緒裡呼叫。
        texts：ocr 讀出的文字；ocr 用的不是預設模型時改用 crops（文字行小圖）以預設模型重讀。
        來源：詳情卡各行、獲得列表格子名稱、強化／重塑面板各行（2026-12-05 實測簡繁畫面都判斷得對）。"""
        if len(lang.PACKS) < 2 or not self._probe_due():
            return
        if texts is None or not lang.is_default_model(ocr):
            if not crops:
                return
            crops = [c for c in crops if c is not None and c.size and min(c.shape[:2]) >= 8]
            if not crops:
                return
            texts = [r[0] for r in lang.default_reader(ocr).text_rec(crops)[0]]
        self.probe_t = time.monotonic()
        self._probe_now(texts)

    def _probe_now(self, texts):
        scores = lang.probe(texts)
        vote = self.detector.feed(scores)
        if DEBUG and scores:
            self.log('語言判斷：' + '、'.join(f'{lang.get(c).name} {v}' for c, v in scores.items()) + f' → {vote}')
        v = self.detector.verdict()
        if v is None or v == self.lang:
            return
        if self.lang_setting != 'auto':
            if self.lang_hint != v:
                self.lang_hint = v
                self.log(f'畫面看起來是{lang.get(v).name}，但介面語言設定為{lang.get(self.lang).name}'
                         '（可以在主畫面「運作」改成自動判斷）')
            return
        old, self.lang = self.lang, v
        self.log(f'介面語言：{lang.get(old).name} → {lang.get(v).name}（依畫面自動判斷）'
                 + ('' if lang.has_model(v) else '・找不到這個語言的辨識模型，先用預設模型'))
        self.worker.want = v
        self.ui.want = v
        if self.on_lang:
            try:
                self.on_lang(v)
            except Exception as e:
                self.log(f'記住介面語言失敗：{e!r}')

    def _shot(self, t, kind, frame=None, buf=None):
        d = self.shot_dir
        if not d:
            return
        try:
            from datetime import datetime
            if buf is None:
                buf = pack(frame)
            os.makedirs(d, exist_ok=True)
            name = f'{datetime.now():%H%M%S_%f}'[:-3] + f'_{t:.2f}s_{kind}.jpg'
            buf.tofile(os.path.join(d, name))    # 路徑含中文，用 numpy 寫檔
            self.shots += 1
            return f'{os.path.basename(os.path.normpath(d))}/{name}'    # 截圖資料夾底下的名稱（紀錄對應截圖用）
        except Exception as e:
            self.log(f'保留截圖失敗：{e!r}')

    # ── UID ────────────────────────────────────────────────
    def _want_uid(self, t, frame):
        # 以前同一次遊戲只讀一次：遊戲裡登出換帳號後，紀錄還是記在前一個 UID（2026-12-05 使用者回報，
        # 換到 639… 後 9 筆記成 834…）。已知 UID 時每 20 秒（有詳情卡、進強化頁時）再讀一次。
        # 讀字在同一個背景執行緒依序執行，這次的卡片紀錄會在 UID 更新之後才寫入。
        # 上一次還沒讀完（背景讀字排隊中）也照樣再送：那一次讀的是舊畫面，這張卡要用這一幀的 UID
        if t - self.uid_t < (UID_RECHECK if self.uid_state == 'known' else 1.0):
            return
        if self.uid_state == 'unknown':
            self.uid_state = 'pending'
        self.uid_t = t
        f = pack(frame)
        if self.uid is None:
            self._shot(t, 'UID', buf=f)

        def job(ocr):
            img = unpack(f)
            uid = read_uid_frame(ocr, img)
            if uid and self.uid and uid != self.uid and read_uid_frame(ocr, img, scale=1.5) != uid:
                uid = None                    # 跟目前的不同、放大再讀又不一致：當成讀錯，維持原本的
            if uid and uid != self.uid:
                if self.uid:
                    self.log(f'{t:8.2f}s UID 改變：{self.uid} → {uid}（遊戲裡換了帳號）')
                    self._shot(t, 'UID', buf=f)
                else:
                    self.log(f'UID {uid}')
                self.uid = uid
                self.sink.set_uid(uid)
            self.uid_state = 'known' if self.uid else 'unknown'
            if not self.uid:
                self.uid_t = -1e9             # 還沒讀到：下一次馬上再試
        self.worker.submit(job, 'UID')

    # ── 詳情卡與鎖頭 ───────────────────────────────────────
    def _cards(self, t, frame):
        if self.card_box is None or t - self.card_find_t >= CARD_FIND:
            self.card_box = find_card(frame)
            self.card_find_t = t
            if self.card_box is None:
                self.card_prev, self.card_steady = None, False
                self._card_gone(t)
                return RATE_IDLE
            if self.card_vis is None:
                self.card_vis = {'t0': t, 'read': False, 'stable': 0, 'stars': self.card_box[4]}
        box = self.card_box
        # 鎖頭：每幀都看（約 0.02 毫秒）
        locked = card_locked(frame, box)
        if self.card_last is not None and locked is not None and locked != self.card_lock:
            # 確認不是卡片淡出／換卡造成的假變化：新狀態要連續兩幀一致，且卡片內容沒變
            x0, y0, x1, y1, _ = box
            same_card = self.card_last.shape == thumb(frame[y0:y1, x0:x1]).shape and \
                np.abs(self.card_last - thumb(frame[y0:y1, x0:x1])).mean() < 3
            if same_card and self.lock_pending == locked:
                seq = self.card_cur
                self.card_lock = locked
                self.lock_pending = None
                self.worker.submit(lambda ocr, seq=seq, locked=locked, t=t: self.sink.lock(self.card_alias.get(seq, seq), locked, t), '鎖頭')
                self.log(f'{t:8.2f}s 鎖頭 → {"上鎖" if locked else "解鎖"}（卡片 #{seq}）')
                self._shot(t, f'鎖頭{"上鎖" if locked else "解鎖"}#{seq}', frame=frame)
            else:
                self.lock_pending = locked if same_card else None
        else:
            self.lock_pending = None
        # 卡片內容：每 0.05 秒取一次縮圖判斷穩定與換卡。
        # 掉落卡彈出時先放大約 0.1 秒、完整顯示可能只有 0.25 秒：還沒穩定時每次取縮圖前都重新定位卡片
        # （約 10 毫秒），兩張縮圖才會是同一個框、比得出穩定。
        if t - self.card_thumb_t < CARD_THUMB:
            return RATE_CARD
        self.card_thumb_t = t
        if not self.card_steady and t - self.card_find_t > 1e-6:
            nb = find_card(frame)
            self.card_find_t = t
            if nb is None:
                self.card_box, self.card_prev = None, None
                self._card_gone(t)
                return RATE_IDLE
            if nb[:4] != box[:4]:
                self.card_prev = None        # 框變了：之前的縮圖不能比
            self.card_box = box = nb
        x0, y0, x1, y1, stars = box
        crop = frame[y0:y1, x0:x1]
        th = card_thumb(crop)
        stable = self.card_prev is not None and self.card_prev.shape == th.shape and np.abs(self.card_prev - th).mean() < 1
        self.card_prev = th
        self.card_steady = stable
        if self.card_vis is not None:
            self.card_vis['stars'] = stars if stars is not None else self.card_vis['stars']
            self.card_vis['stable'] += bool(stable)
        if stable and stars != 5:
            return RATE_CARD           # 只記五星：標題列顏色已知不是五星（素材、四星、道具說明卡）就不送 OCR
        # 同一張卡重看約 0.05；同一部位同名的不同件（圖一樣、只有數值不同）約 0.97，門檻要低於它
        # 縮圖相近之外，副詞條文字也要一樣才算同一張（見 card_text）
        txt = card_text(crop) if stable else None
        # 文字停住了沒：卡片淡入、游標在字上移動時，同一張卡的文字遮罩每次取樣都差 1～5%，跟只差一個數字的兩件分不開
        # （2026-12-26：0.6.15 因此把同一張卡重讀好幾次，讀字的差異變成重複的取得紀錄）
        settled = txt is not None and self.card_prev_text is not None and text_diff(self.card_prev_text, txt) < SETTLE_TEXT
        self.card_prev_text = txt
        near = lambda a: a.shape == th.shape and np.abs(a - th).mean() < SAME_CARD
        same = lambda a, at: near(a) and text_diff(at, txt) < SAME_TEXT
        rt = self.card_retry
        if stable and rt and rt[0] == self.card_cur and t >= rt[2] and self.card_last is not None and same(self.card_last, self.card_last_text):
            # 同一張卡上次沒讀出來（2026-12-10：強化選素材點到上鎖的聖遺物，「此裝備已鎖定」提示蓋住 +20）：隔一下再讀，最多 3 次
            self.card_retry = None
            self._card_seen()
            self._card_job(rt[0], crop.copy(), stars, locked, t, frame, tries=rt[1] + 1)
            return RATE_CARD
        back = None
        if stable and self.card_last is not None and not same(self.card_last, self.card_last_text):
            back = next((s for a, at, s in reversed(self.card_recent) if same(a, at)), None)
        if back is not None:
            # 回到最近讀過的卡（滑鼠來回、懸停效果）：不重讀，但之後的鎖頭記在這張上
            # （2026-12-10：看了下一件又點回上一件按上鎖，鎖頭記到下一件，之後又被當成「解鎖」）
            if back != self.card_cur:
                self.log(f'{t:8.2f}s 回到卡片 #{back}（不重讀）')
            self.card_last, self.card_last_text = th, txt
            self.card_cur = back
            self.card_lock = locked
            self.lock_pending = None
            self._card_seen()
            return RATE_CARD
        if stable and self.card_last is not None:
            self._card_seen()            # 還是同一張（已讀過）
        # 這次出現已經讀過，縮圖只有小變化（淡入時可到 0.5，同名的另一件約 0.5～1）：等文字停住才當成換卡
        # （背包裡點同名的另一件）；完全不同的卡（縮圖差 3 以上）馬上讀
        if stable and self.card_last is not None and np.abs(self.card_last - th).mean() < SWAP_CARD and not settled \
                and self.card_vis is not None and self.card_vis['read']:
            return RATE_CARD
        if stable and (self.card_last is None or not same(self.card_last, self.card_last_text)):
            self.card_last, self.card_last_text = th, txt
            self.card_seq += 1
            self.card_cur = self.card_seq
            self.card_recent.append((th, txt, self.card_seq))
            self.card_lock = locked
            self.card_retry = None
            self._want_uid(t, frame)
            self._card_seen()
            self._card_job(self.card_seq, crop.copy(), stars, locked, t, frame)
        return RATE_CARD

    def _card_seen(self):
        if self.card_vis is not None:
            self.card_vis['read'] = True

    def _card_gone(self, t):
        """卡片消失。五星卡出現過卻沒有讀（一直沒穩定）時記一行，之後查「沒點開」比例異常可以對照。"""
        v, self.card_vis = self.card_vis, None
        if v and not v['read'] and v['stars'] == 5 and t - v['t0'] >= 0.15:
            self.log(f"{v['t0']:8.2f}s 五星卡片顯示 {t - v['t0']:.2f} 秒，沒穩定到可以讀（穩定 {v['stable']} 次）")

    def _card_job(self, seq, crop, stars, locked, t, frame, tries=0):
        x0, y0, x1, y1, _ = self.card_box
        shot = self._shot(t, f'卡片#{seq}', frame=frame)
        ctx, off = card_context(x0, x1, frame.shape[1], frame.shape[0])
        if ctx == 'synth_consume':
            self.last_synth = t

        def job(ocr):
            line_imgs = []
            lines = read_card(ocr, crop, crops_out=line_imgs)
            art = parse_card(lines)
            self._probe(ocr, texts=[x[2] for x in lines], crops=line_imgs)
            if art is None or art.get('level') is None:
                if tries < 3 and self.card_cur == seq:
                    self.card_retry = (seq, tries, t + 0.3)
                return
            art['raw'] = [x[2] for x in lines]    # 辨識出的原始文字（防止本地紀錄被改，伺服器比對數值）
            art.update(stars=stars, locked=locked, context=ctx, center_offset=off, t=t, seq=seq, shot=shot)
            if stars == 5:
                dup = next((s for s, t0, b in reversed(self.card_arts) if t - t0 < 60 and b.get('context') == ctx and same_piece(art, b)), None)
                if dup is not None:
                    # 同一件重讀、讀字有差（見 same_piece）：不再記一次，之後的鎖頭記在原本那件
                    self.card_alias[seq] = self.card_alias.get(dup, dup)
                    self.log(f'{t:8.2f}s 卡片 #{seq} 和 #{dup} 是同一件（重讀），不重複記錄')
                    return
                self.card_arts.append((seq, t, art))
                self.sink.card(art)
                subs = ' '.join(f"{x['stat']}={x['value']:g}{'?' if x['pending'] else ''}" for x in art['subs'])
                self.log(f"{t:8.2f}s 卡片 #{seq} {ctx} {art['slot']} +{art['level']} {art.get('name')} | {subs}"
                         + (f'（第 {tries + 1} 次讀）' if tries else ''))
        self.worker.submit(job, '詳情卡')

    # ── 介面（右下角按鈕）──────────────────────────────────
    def screen_text(self):
        """狀態顯示用：最近 3 秒內認出的介面。"""
        if self.screen is None or self.frames == 0:
            return None
        return screen.NAMES.get(self.screen, self.screen)

    def _screen(self, t, frame):
        if t - self.ui_t < UI_EVERY:
            return
        self.ui_t = t
        cs = screen.crops(frame)
        sig = screen.slot_signature(cs)
        hit = self.ui.lookup(sig)
        at = t                             # 這個結果是哪一幀的
        if hit is None:
            # 連續兩次一樣（不是動畫中）才讀；但強化頁還沒放素材時按鈕是半透明的，背後的星空一直在動，
            # 外觀不會連續兩次一樣，所以最多 0.6 秒也要讀一次
            if sig == self.ui_sig or t - self.ui_req_t >= 0.6:
                self.ui_req_t = t
                if self.sync_ui:
                    hit = self.ui.read_now(sig, cs)
                else:
                    self.ui.request(sig, cs, t)
            if hit is None:
                # 讀字要零點幾秒，讀完時外觀可能已經變了（快取對不上）：用最新一次的結果，時間算請求那一幀的
                lt = self.ui.latest
                if lt is not None and lt[0] > self.ui_used_t:
                    at, hit = lt
            if hit is None:
                self.ui_sig = sig
                return
        self.ui_used_t = max(self.ui_used_t, at)
        self.ui_sig = sig
        label, texts = hit
        t = at
        if label in screen.PAGE or (self.state != 'idle' and screen.page_alive(texts)):
            self.alive_t = t
        if label is not None and label != self.screen:
            self.log(f'{t:8.2f}s 介面：{screen.NAMES.get(label, label)}')
        if label is not None:
            self.screen, self.screen_t = label, t
        if label == 'synth':
            self.last_synth = t
        if label in screen.ELSEWHERE:
            if self.elsewhere_since is None:
                self.elsewhere_since = t
        else:
            self.elsewhere_since = None

    # ── 獲得列表（計畫書 3.1）───────────────────────────────
    def _reward(self, t, frame):
        # 列表待讀時（兩張卡之間列表只露出 0.2～0.3 秒）每 0.1 秒看一次，平常 0.2 秒
        every = RW_EVERY / 2 if self.rw is not None and self.rw.get('state') == 'new' else RW_EVERY
        if t - self.rw_t < every:
            return
        self.rw_t = t
        rw = self.rw
        tiles = reward_tiles(frame)        # 卡片蓋住時找不到格子（數量列被遮暗）
        if not tiles:
            if rw and self.card_box is not None:
                # 列表上點開的卡（畫面正中間）：列表還在，只是被蓋住
                x0, _, x1, _, _ = self.card_box
                if card_context(x0, x1, frame.shape[1], frame.shape[0])[0] == 'acquire':
                    rw['last'] = t
            if rw and t - rw['last'] > RW_GAP:
                self._rw_end(t)
            return
        sig = tiles_sig(tiles)
        if rw is None or t - rw['last'] > RW_GAP:
            self._rw_end(t)
            self.rw = rw = {'sig': None, 'first': t, 'last': t, 'state': 'new'}
        rw['last'] = t
        # 同一排格子出現過兩次才讀（不一定連續：快速連點時，兩張卡之間列表只露出約 0.2 秒）；
        # 淡入淡出、被淡出的卡蓋住時格子數與顏色會變，同樣的組合很少出現兩次
        # 用格子位置判斷「同一排」（五星的判斷在卡片淡入淡出時會跳動，不放進來）；五星數另外比，更完整就重讀
        # 位置比對要有容許誤差（相鄰兩幀可能差 1～2 像素，四捨五入後會被當成不同排）
        W = frame.shape[1]
        geo = (len(tiles), tiles[0]['x0'], tiles[-1]['x1'])
        pg = rw.get('geo')
        if pg and pg[0] == geo[0] and abs(pg[1] - geo[1]) <= 0.01 * W and abs(pg[2] - geo[2]) <= 0.01 * W:
            rw['hits'] = rw.get('hits', 1) + 1
        else:
            rw['geo'], rw['hits'] = geo, 1
        if rw['hits'] < 2:
            return
        # 進場動畫時格子一個個出現，第一次讀到的可能不完整：之後看到更完整的（格子或五星更多）就重讀
        obs = (len(tiles), sum(x['five'] for x in tiles))
        best = rw.get('best')
        if best and not (obs[0] >= best[0] and obs[1] >= best[1] and obs != best):
            return
        update = best is not None
        rw['best'], rw['state'] = obs, 'read'
        f, first, synth = pack(frame), rw['first'], t - self.last_synth < SYNTH_WINDOW
        self._shot(t, '獲得列表', buf=f)

        def job(ocr, rw=rw):
            info = read_reward(ocr, unpack(f), tiles)
            self._probe(ocr, texts=[x.get('label_first', x['label']) for x in info['items']], crops=info.get('crops'))
            if info['kind'] is None:
                # 沒讀到「获得」標題：可能是淡入淡出、被卡片蓋住的畫面，也可能真的不是獲得列表。
                # 不要就此放棄：下一次穩定看到時再讀（真的不是的話，讀幾次也一樣是 None）
                if rw.get('best') == obs and not update and rw.get('tries', 0) < 3:
                    rw.update(state='new', best=None, geo=None, hits=0, tries=rw.get('tries', 0) + 1)
                return
            source = info['kind'] if info['kind'] in ('domain', 'stygian') else 'synth' if synth else 'other'
            items = five_star_artifacts(info, synth=source == 'synth')
            self.log(f'{t:8.2f}s 獲得列表（{source}）：' + '、'.join(x['label'] or '五星' for x in items))
            if hasattr(self.sink, 'batch_start'):
                self.sink.batch_start(items, source, first, update=update, open_ended=info['open_ended'])
        self.worker.submit(job, '獲得列表')

    def _rw_end(self, t):
        rw, self.rw = self.rw, None
        if rw and rw['state'] == 'read' and hasattr(self.sink, 'batch_end'):
            last = rw['last']
            self.worker.submit(lambda ocr: self.sink.batch_end(last), '獲得列表')

    # ── 強化／重塑頁 ───────────────────────────────────────
    def _snapshot(self, ocr, frame, t, items, checkpoint=False, panel_only=False, shot=None):
        line_imgs, line_texts = [], []
        s = read_panel(ocr, frame, crops_out=line_imgs, texts_out=line_texts)
        hidden = s and any(x['stat'] is None for x in s['subs'])
        if checkpoint and hidden and s['main'] and s['main']['level'] is not None and len(s['subs']) == 4:
            pass
        elif not s or not s['main'] or len(s['subs']) < 3 or hidden or not valid(s):
            s = None if (checkpoint or panel_only) else read_detail(ocr, frame)
            if not s or len(s['subs']) < 3:
                return None
        if s.get('tab') in ('enhance', 'reshape') and line_imgs and not checkpoint:
            # 讀得出面板的快照才拿來判斷語言（面板以外的畫面切出來的是雜訊）；強化結果（檢查點）要搶時間，不判斷
            self._probe(ocr, texts=line_texts, crops=line_imgs)
        # 路徑（部位／名稱）只在非結果畫面讀：結果畫面的同一件，名稱在強化前的快照已經有了
        crumb = None if checkpoint else read_crumb(ocr, frame)
        s.update(kind='snap', t=t, crumb=crumb if crumb and slot_id(crumb) else None, checkpoint=checkpoint, shot=shot)
        last = next((i for i in reversed(items) if i['kind'] == 'snap'), None)
        # 保底也要比：重塑「維持原狀」後副詞條不變，但保底會變（高階重塑 3 → 一般 2）。以前當成同一張丟掉，
        # 下一次重塑沿用舊的保底（2026-12-08 使用者回報：深罪之羽第二次重塑保底記成 3）
        key = lambda x: (x['tab'], x['banner'], x.get('guarantee'), sub_sig(x))
        if not (last and key(last) == key(s)):
            items.append(s)
            tag = (f"結果+{s['banner']}" if checkpoint else f"標題+{s['banner']}") if s['banner'] is not None else s['tab']
            self.log(f"{t:8.2f}s {tag} Lv{s['main']['level']} " + ' '.join(f"{x['stat']}={x['value']:g}({x['count']})" for x in s['subs']))
        return s

    def _upgrade(self, t, frame):
        ho = header_orange(frame)
        th, mask = panel_thumb(frame)

        if self.state == 'burst':
            b = self.burst
            if (t - self.last_ho > 0.3) or (t - b['start'] > 2.0):
                self.state = 'page'
                self.prev = (th, mask)
                return RATE_PAGE
            if ho:
                if t - self.last_ho > HEADER_GAP and t - b['start'] > MIN_STEP:
                    self._start_burst(t)      # 上一步還在顯示就接著下一步
                    b = self.burst
                self.last_ho = t
            clean = b['prev_mask'] is not None and (b['prev_mask'] != mask).mean() < 0.006 and not white_sweep(frame)
            b['prev_mask'] = mask
            cand = ho and t - b['start'] >= BURST_FROM and not b['done'] and b['sent'] < BURST_MAX and (
                (clean and t - b['last'] >= 0.15) or (t - b['start'] >= 0.8 and t - b['last'] >= 0.15))
            if cand:
                b['sent'] += 1
                b['last'] = t
                f = pack(frame)
                shot = self._shot(t, '強化結果', buf=f)

                def job(ocr, b=b, f=f, t=t, items=self.items, shot=shot):
                    if b['done']:
                        return                 # 同一步已經讀到完整結果
                    s = self._snapshot(ocr, unpack(f), t, items, checkpoint=True, shot=shot)
                    hidden = s and any(x['stat'] is None or x['count'] is None for x in s['subs'])
                    if s and (hidden or settled(s)):
                        b['done'] = True
                self.worker.submit(job, '強化結果')
            return RATE_BURST

        # page
        # 先判斷是否還在強化／重塑頁（以前標題列一直是橘色時會跳過這一段，一般畫面被誤判後就一直出不去）
        if not self.page_ok:
            if self.screen in screen.PAGE and self.screen_t >= self.entered_t:
                self.page_ok = True
                self.log(f'{t:8.2f}s 按鈕確認：{screen.NAMES[self.screen]}')
            elif (self.elsewhere_since is not None and self.elsewhere_since >= self.entered_t) or t - self.entered_t > PAGE_CONFIRM:
                where = screen.NAMES.get(self.screen, '看不出來') if self.screen_t >= self.entered_t else '看不出來'
                self.log(f'{t:8.2f}s ── 不是強化／重塑頁（介面：{where}），略過')
                self.ws_rejected = True
                # 已經讀到強化／重塑面板的話其實是在強化頁（2026-12-10：剛選完素材回到強化頁、馬上按強化，
                # 結果動畫蓋住右下角按鈕一直沒確認，+0→+14 整段被丟掉）：照常組事件；沒有才丟掉
                self._end_session(t, need_panel=True)
                return RATE_IDLE
            # 還沒確認：照常送快照、觸發強化結果（快速強化才不會漏），被放棄時一起丟掉
        elif self.elsewhere_since is not None and t - self.elsewhere_since >= ELSEWHERE_LEAVE:
            self.log(f'{t:8.2f}s 介面：{screen.NAMES.get(self.screen, self.screen)}（已離開強化／重塑頁）')
            self._end_session(t)
            return RATE_IDLE
        if t - max(self.last_badge, self.alive_t) > SESSION_END:
            self._end_session(t)
            return RATE_IDLE
        if self._idle_commit_due(t):
            self.log(f'{t:8.2f}s ── 強化／重塑頁 {IDLE_COMMIT:g} 秒沒有動作：先寫入這段紀錄')
            self._end_session(t, keep_page=True)
            return RATE_PAGE
        # 「詳情」分頁與背包有米白詳情卡：卡片頂端的橘色稀有度色帶會落在標題列區域，不是強化結果；
        # 強化頁本身沒有這種卡片，所以有卡片時不觸發、也不讀強化面板
        card_now = self.card_box is not None and t - self.card_find_t < 0.25
        if ho and not card_now:
            if t - self.last_ho > HEADER_GAP and t - self.last_onset > MIN_STEP:
                if find_card(frame) is None:      # 觸發那一刻再確認一次
                    self._start_burst(t)
                    self.state = 'burst'
            self.last_ho = t
            self.prev = (th, mask)
            return RATE_BURST if self.state == 'burst' else RATE_PAGE
        if card_now:
            self.prev = (th, mask)
            return RATE_PAGE
        if has_choice(frame):
            return self._choice(t, frame)
        if self.choice is not None:
            c, self.choice = self.choice, None
            self.log(f"{t:8.2f}s 重塑選擇：{ {'left': '維持原狀', 'right': '採用重塑結果'}.get(c['pick'], '未看到選了哪邊')}")
            self.last_mask = None      # 之後的重塑頁一定再讀一次，佐證選了哪邊
        # 重塑頁的選取圖示：每次換成新的兩條就記下來。確認框可能一閃而過（按兩下 F），組事件時以這個補「選了哪兩條」
        if self.screen == 'reshape' and t - self.last_badge <= 0.3:
            m = reshape_marks(frame)
            if m and m != self.marks:
                self.marks = m
                self.activity_t = t
                self.items.append({'kind': 'reshape_marks', 't': t, 'rows': list(m)})
                self.log(f'{t:8.2f}s 重塑頁選取：第 {m[0] + 1}、{m[1] + 1} 條')
        if t - self.last_badge > 0.3:
            # W/S 圖示消失：可能離開（+20 後跳回詳情頁），也可能只是打開素材格子
            stable = self.prev is not None and (self.prev[1] != mask).mean() < TEXT_STABLE and mask.mean() > 0.002
            self.prev = (th, mask)
            if stable and self.session_steps and not self.exit['done'] and self.exit_tries < 4 and t >= self.retry_at:
                self.exit_tries += 1
                self.retry_at = t + 0.3
                f = pack(frame)
                shot = self._shot(t, '離開詳情頁', buf=f)

                def job(ocr, f=f, t=t, items=self.items, shot=shot, ex=self.exit):
                    if ex['done']:
                        return
                    d = read_detail(ocr, unpack(f))
                    if d and len(d['subs']) >= 3:
                        d.update(kind='snap', t=t, crumb=None, checkpoint=False, shot=shot)
                        items.append(d)
                        ex['done'] = True
                        self.log(f"{t:8.2f}s 詳情頁 Lv{d['main']['level']} {d.get('name')}")
                self.worker.submit(job, '離開詳情頁')
            return RATE_PAGE
        stable = (self.prev is not None and np.abs(self.prev[0] - th).mean() < STABLE
                  and (self.prev[1] != mask).mean() < TEXT_STABLE and mask.mean() > 0.002)
        self.prev = (th, mask)
        if not stable:
            self.dialog_done = False
            return RATE_PAGE
        if has_dialog(frame):
            if not self.dialog_done:
                self.dialog_done = True
                self.activity_t = t
                f = pack(frame)
                shot = self._shot(t, '確認框', buf=f)

                def job(ocr, f=f, t=t, items=self.items, shot=shot):
                    d = read_dialog(ocr, unpack(f))
                    d['t'], d['shot'] = t, shot
                    items.append(d)
                    if d['kind'] == 'reshape_confirm':
                        self.log(f"{t:8.2f}s 重塑確認 選 {d['pair']} 消耗 {d['dust']}")
                self.worker.submit(job, '確認框')
            return RATE_PAGE
        lm = self.last_mask
        if DEBUG and lm is not None and int(t * 10) % 5 == 0:
            self.log(f'{t:8.2f}s [除錯] 穩定，變動 {(lm != mask).sum()} / 門檻 {TEXT_CHANGE * max(1, lm.sum(), mask.sum()):.0f}')
        if lm is not None and (lm != mask).sum() < TEXT_CHANGE * max(1, lm.sum(), mask.sum()):
            return RATE_PAGE
        if t < self.retry_at:
            return RATE_PAGE
        if th.mean() < 45:
            return RATE_PAGE           # 畫面整體變暗（重塑動畫、過場）：不讀，OCR 又慢又讀不到
        self.last_mask = mask          # 先當作讀過；讀失敗由背景清掉，下一張穩定畫面會再送
        self.page_seq += 1
        if DEBUG:
            self.log(f'{t:8.2f}s [除錯] 送出強化頁快照 #{self.page_seq}')
        f = pack(frame)
        shot = self._shot(t, '強化頁', buf=f)

        def job(ocr, f=f, t=t, mask=mask, items=self.items, seq=self.page_seq, shot=shot):
            ok = self._snapshot(ocr, unpack(f), t, items, panel_only=True, shot=shot)
            if DEBUG:
                self.log(f'{t:8.2f}s [除錯] 快照 #{seq} {"成功" if ok else "失敗"}')
            if not ok and self.last_mask is mask:
                self.last_mask = None
                self.retry_at = t + 0.5
        self.worker.submit(job, '強化頁')
        return RATE_PAGE

    def _choice(self, t, frame):
        """重塑選擇畫面：背景變暗、左＝維持原狀、右＝重塑結果。兩邊面板讀一次；選鈕每幀看（點選後到按確認可能只有零點幾秒）。
        不論最後選哪邊都要記，只記採用的會造成選擇偏差（計畫書 3.3）。"""
        self.activity_t = t
        c = self.choice
        if c is None:
            c = self.choice = {'kind': 'reshape_choice', 't': t, 'left': None, 'right': None, 'pick': None, 'tries': 0}
            self.items.append(c)
            self.log(f'{t:8.2f}s 重塑選擇畫面')
        elif c['right'] is None and c['tries'] < 3 and t - c['t'] >= 0.15 and t >= c.get('retry_at', 0):   # 等淡入完
            c['tries'] += 1
            c['retry_at'] = t + 0.3
            f = pack(frame)
            shot = self._shot(t, '重塑選擇', buf=f)

            def job(ocr, f=f, t=t, c=c, shot=shot):
                if c['right'] is not None:
                    return
                r = read_choice(ocr, unpack(f))
                if r['right'] is None:
                    return
                c.update(r, shot=shot)
                for k in ('left', 'right'):
                    v = c[k]
                    self.log(f"{t:8.2f}s 選擇畫面{'左' if k == 'left' else '右'} " +
                             (' '.join(f"{x['stat']}={x['value']:g}({x['count']})" for x in v['subs']) if v else '讀不到'))
            self.worker.submit(job, '重塑選擇')
        p = choice_pick(frame)
        if p:
            c['pick'] = p
        self.prev = None
        return RATE_BURST

    def _save_items(self, items):
        """把這段強化頁期間讀到的快照存起來（本地資料/快照/），之後出問題可以重組檢查。"""
        if not items:
            return
        import json
        from datetime import datetime
        d = self.snap_dir
        os.makedirs(d, exist_ok=True)
        path = os.path.join(d, f'{datetime.now():%Y-%m-%d_%H%M%S}.jsonl')
        with open(path, 'w', encoding='utf-8') as f:
            for it in sorted(items, key=lambda i: i['t']):
                f.write(json.dumps({k: v for k, v in it.items() if k != 'raw'}, ensure_ascii=False, default=str) + '\n')

    def _start_burst(self, t):
        self.burst = {'start': t, 'sent': 0, 'last': -1e9, 'prev_mask': None, 'done': False}
        self.last_onset = self.activity_t = t
        self.session_steps += 1
        self.log(f'{t:8.2f}s 觸發（標題列變橘）→ 全速')

    def _idle_commit_due(self, t):
        """還在強化／重塑頁（看得到 W/S 圖示、不在素材格子或確認框裡），這段有強化過，且 IDLE_COMMIT 秒沒有動作。"""
        return (self.state == 'page' and self.page_ok and self.session_steps > 0 and self.choice is None
                and not self.dialog_done and t - self.last_badge <= 0.3 and t - self.activity_t >= IDLE_COMMIT)

    def _end_session(self, t, need_panel=False, keep_page=False):
        """離開強化頁：等這段期間的 OCR 都做完，再組事件寫入（佇列先進先出，排在最後就保證前面都完成）。
        need_panel：還沒確認是強化／重塑頁就結束，有讀到面板才組事件，否則整段丟掉。
        keep_page：人還在強化頁（停太久沒動作）：先寫入這段，接著在同一頁開始新的一段（下一張穩定畫面當新的起點）。"""
        items = self.items
        self.state = 'idle'
        if not need_panel and not keep_page:
            self.log(f'{t:8.2f}s ── 離開強化／重塑頁')

        def job(ocr):
            if need_panel:
                if not any(i.get('kind') == 'snap' and i.get('tab') in ('enhance', 'reshape') for i in items):
                    return
                self.log(f'{t:8.2f}s ── 雖然沒確認到按鈕，但讀到強化／重塑面板：照常組事件')
            self._save_items(items)
            events = assemble(sorted(items, key=lambda i: i['t']))
            if events:
                self.sink.events(events)
                for e in events:
                    if e['type'] == 'enhance':
                        self.log(f"事件：強化 {e['artifact']} +{e['from_level']}→+{e['to_level']}（{len(e['steps'])} 門檻）")
                    else:
                        self.log(f"事件：重塑 {e['artifact']} 選 {e['pair']} 保底 {e['guarantee']} 命中 {e['pair_hits']}")
        self.worker.submit(job, '組事件')
        entered, badge = self.entered_t, self.last_badge
        self._reset_upgrade()
        if keep_page:
            self.state, self.page_ok, self.entered_t, self.last_badge = 'page', True, entered, badge
