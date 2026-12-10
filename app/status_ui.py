"""狀態視窗：讓使用者知道工具有沒有在運作、讀到了什麼、背景 OCR 有沒有落後。

用 Python 內建的 tkinter，不需要另外安裝。每 0.5 秒更新一次。
主畫面是本地網頁（倉庫＋「運作」分頁）；這個視窗預設隱藏，可從網頁或系統匣圖示叫出。
按右上角 ✕ 或「隱藏到背景」只會隱藏，讀字照常在背景執行。
"""
import collections
import threading
import time
import tkinter as tk
from tkinter import ttk

ENGINE_STATE = {'idle': '平常（找詳情卡、W/S 圖示）', 'page': '強化／重塑頁', 'burst': '強化結果（全速）'}
# 介面語言（2026-12-09）：main 設定。T＝固定文字，SV＝工具產生的狀態文字
T = lambda s: s
SV = lambda s: s
MODE_COLOR = {'等待原神': '#8f8b83', '記錄中': '#2f7d4f', '已停止': '#b07a1e', '錯誤': '#b4531c', '已停止': '#8f8b83', '正在儲存…': '#3a6ea5'}


class Status:
    """背景執行緒寫、視窗讀的共用狀態。"""

    def __init__(self):
        self.mode = '等待原神'
        self.game = '未找到'
        self.engine = None
        self.writer = None
        self.lines = collections.deque(maxlen=300)
        self.error = None
        self.exit_now = False        # 存檔完成、可以關閉視窗
        self.total = 0               # 累計行數（清單只留最後 300 行，用累計數判斷有沒有新行）
        self.recording = True        # 一律記錄（「停止記錄」按鈕 2026-12-02 移除：不想記錄就結束工具）
        self.window = False          # 狀態視窗是否顯示
        self.gen = 0                 # 第幾次開始記錄（網頁用來判斷資料有沒有變）
        self.fps_frames, self.fps_t, self.fps = 0, 0.0, 0.0
        self.lock = threading.Lock()

    def add_line(self, line):
        with self.lock:
            self.lines.append(line)
            self.total += 1


class StatusWindow:
    def __init__(self, status, on_report, on_logs, on_quit):
        self.s = status
        self.root = tk.Tk()
        self.root.title(T('聖遺物統計工具'))
        self.root.geometry('560x520')
        self.root.minsize(420, 360)
        self.root.protocol('WM_DELETE_WINDOW', self.hide)
        self.root.withdraw()         # 預設隱藏，在背景執行
        try:
            ttk.Style().theme_use('vista')
        except tk.TclError:
            pass
        font = ('Microsoft JhengHei UI', 10)
        big = ('Microsoft JhengHei UI', 14, 'bold')

        top = tk.Frame(self.root, padx=14, pady=10)
        top.pack(fill='x')
        self.dot = tk.Canvas(top, width=18, height=18, highlightthickness=0)
        self.dot.pack(side='left')
        self.dot_id = self.dot.create_oval(2, 2, 16, 16, fill='#8f8b83', outline='')
        self.mode_lbl = tk.Label(top, text=SV('等待原神'), font=big)
        self.mode_lbl.pack(side='left', padx=8)

        grid = tk.Frame(self.root, padx=14)
        grid.pack(fill='x')
        self.vals = {}
        for i, key in enumerate(['原神視窗', '引擎狀態', '檢查速度', '背景讀字', 'UID', '本次紀錄']):
            tk.Label(grid, text=T(key), font=font, fg='#77736a', anchor='w').grid(row=i, column=0, sticky='w', pady=1)
            v = tk.Label(grid, text='—', font=font, anchor='w', justify='left')
            v.grid(row=i, column=1, sticky='w', pady=1)
            self.vals[key] = v

        btns = tk.Frame(self.root, padx=14, pady=8)
        btns.pack(fill='x')
        ttk.Button(btns, text=T('開啟主畫面'), command=on_report).pack(side='left')
        ttk.Button(btns, text=T('開啟日誌資料夾'), command=on_logs).pack(side='left', padx=6)
        ttk.Button(btns, text=T('結束'), command=on_quit).pack(side='right')
        ttk.Button(btns, text=T('隱藏到背景'), command=self.hide).pack(side='right', padx=6)

        tk.Label(self.root, text=T('最近的紀錄'), font=font, fg='#77736a', anchor='w', padx=14).pack(fill='x')
        box = tk.Frame(self.root, padx=14)
        box.pack(fill='both', expand=True, pady=(0, 12))
        self.text = tk.Text(box, font=('Consolas', 9), height=12, wrap='none', state='disabled')
        sb = ttk.Scrollbar(box, command=self.text.yview)
        self.text.configure(yscrollcommand=sb.set)
        sb.pack(side='right', fill='y')
        self.text.pack(side='left', fill='both', expand=True)

        self.shown_lines = 0
        self.last_frames, self.last_t = 0, time.time()
        self.root.after(300, self.refresh)

    # ── 顯示／隱藏 ─────────────────────────────────────────
    def show(self):
        self.s.window = True
        self.root.after(0, lambda: (self.root.deiconify(), self.root.lift(), self.root.focus_force()))

    def hide(self):
        self.s.window = False
        self.root.after(0, self.root.withdraw)   # 可能從網頁的執行緒呼叫，交給主執行緒做

    def close(self):
        self.root.after(0, self.root.destroy)

    def mainloop(self):
        self.root.mainloop()

    # ── 更新 ───────────────────────────────────────────────
    def refresh(self):
        s = self.s
        if s.exit_now:
            self.root.destroy()
            return
        mode = s.mode
        self.mode_lbl.config(text=SV(mode) if not s.error else f'{SV(mode)}: {SV(s.error)}')
        self.dot.itemconfig(self.dot_id, fill=MODE_COLOR.get(mode, '#8f8b83'))
        self.vals['原神視窗'].config(text=SV(s.game))

        e, w = s.engine, s.writer
        now = time.time()
        if e is not None and mode in ('記錄中', '已停止'):
            self.vals['引擎狀態'].config(text=T(ENGINE_STATE.get(e.state, e.state)))
            fps = (e.frames - self.last_frames) / max(1e-6, now - self.last_t)
            why = getattr(getattr(s, 'src', None), 'why', None)
            self.vals['檢查速度'].config(text=T('每秒 {fps} 幀').format(fps=f'{fps:.0f}') + (f' ({SV(why)})' if why else ''))
            q = e.worker.pending()
            busy = e.worker.busy_s
            warn = T('（落後中）') if q >= 10 else ''
            self.vals['背景讀字'].config(text=T('排隊 {q} 件{warn}・已完成 {done} 件・累計 {busy} 秒').format(q=q, warn=warn, done=e.worker.done, busy=f'{busy:.0f}'),
                                       fg='#b4531c' if q >= 10 else 'black')
            self.last_frames = e.frames
        else:
            for k in ('引擎狀態', '檢查速度', '背景讀字'):
                self.vals[k].config(text='—', fg='black')
            self.last_frames = 0
        self.last_t = now
        if w is not None:
            self.vals['UID'].config(text=w.uid or T('尚未讀到'))
            c = w.counts
            self.vals['本次紀錄'].config(text=T('詳情卡 {card}・鎖頭變化 {lock}・強化 {enhance}・重塑 {reshape}').format(**c))
        with s.lock:
            lines, total = list(s.lines), s.total
        if total != self.shown_lines:
            self.text.config(state='normal')
            self.text.delete('1.0', 'end')
            self.text.insert('end', '\n'.join(lines))
            self.text.config(state='disabled')
            self.text.see('end')
            self.shown_lines = total
        self.root.after(500, self.refresh)
