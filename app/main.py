"""聖遺物統計工具（即時版）。

用法：
  python main.py                     常駐：在背景執行，打開主畫面（本地網頁 http://127.0.0.1:8770/），偵測到原神啟動就開始記錄
         [--no-browser]              啟動時不打開主畫面
  python main.py --video 錄屏.mp4 --ui  測試常駐介面：用錄屏代替原神（即時速度）
  python main.py --video 錄屏.mp4     測試：用錄屏當畫面來源，跑完整條即時流程
         [--realtime] [--start 秒] [--end 秒] [--db 路徑] [--lang zh-Hant]（遊戲介面語言，預設自動判斷）
"""
import argparse
import os
import sys
import threading
import time
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from capture import LiveSource, VideoSource, find_game_window  # noqa: E402
from engine import Engine  # noqa: E402
from writer import Writer, DEFAULT_DB  # noqa: E402

# 本地資料夾；測試時可用環境變數 STATS_DATA_DIR 指到別處，不動到使用者的資料
DATA_DIR = os.environ.get('STATS_DATA_DIR') or os.path.join(HERE, '..', '本地資料')
LOG_DIR = os.path.join(DATA_DIR, '日誌')


class Logger:
    def __init__(self, name, status=None):
        os.makedirs(LOG_DIR, exist_ok=True)
        self.f = open(os.path.join(LOG_DIR, f'{name}.log'), 'a', encoding='utf-8')
        self.lock = threading.Lock()
        self.status = status

    def __call__(self, msg):
        line = f'{datetime.now():%H:%M:%S} {msg}'
        with self.lock:
            try:
                print(line, flush=True)
            except Exception:
                pass          # 沒有主控台（例如用 pythonw 啟動）時略過
            self.f.write(line + '\n')
            self.f.flush()
        if self.status is not None:
            self.status.add_line(line)


def thread_dump():
    """每個執行緒目前停在哪一行（診斷用，寫進日誌）。"""
    import traceback
    names = {t.ident: t.name for t in threading.enumerate()}
    out = []
    for ident, frame in sys._current_frames().items():
        out.append(f'[{names.get(ident, ident)}]\n' + ''.join(traceback.format_stack(frame, limit=12)).rstrip())
    return '\n'.join(out)


def _pid_path(port):
    return os.path.join(DATA_DIR, f'執行中-{port}.pid')


def write_pid(port):
    try:
        with open(_pid_path(port), 'w', encoding='utf-8') as f:
            f.write(str(os.getpid()))
    except OSError:
        pass


def read_pid(port):
    """執行中的工具的程序編號；確認那個程序真的是 Python（pid 可能已經被別的程式重用）才回傳。"""
    try:
        with open(_pid_path(port), encoding='utf-8') as f:
            pid = int(f.read().strip())
        import win32api, win32con, win32process
        h = win32api.OpenProcess(win32con.PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        try:
            exe = os.path.basename(win32process.GetModuleFileNameEx(h, 0)).lower()
        finally:
            win32api.CloseHandle(h)
        return pid if exe in ('pythonw.exe', 'python.exe') and pid != os.getpid() else None
    except Exception:
        return None


def kill_tool(pid):
    import win32api, win32con
    try:
        h = win32api.OpenProcess(win32con.PROCESS_TERMINATE, False, pid)
        try:
            win32api.TerminateProcess(h, 1)
        finally:
            win32api.CloseHandle(h)
    except Exception:
        pass


def install_crash_log(log):
    """用 pythonw 執行時沒有 stderr：沒接住的錯誤、Python 本身當掉的訊息都會消失。改寫進日誌資料夾。"""
    import faulthandler
    import traceback
    try:
        f = open(os.path.join(LOG_DIR, '錯誤輸出.log'), 'a', encoding='utf-8', buffering=1)
        f.write(f'==== {datetime.now():%Y-%m-%d %H:%M:%S} 啟動 pid {os.getpid()}\n')
        if sys.stderr is None:
            sys.stderr = f
        faulthandler.enable(file=f, all_threads=True)
    except Exception:
        pass

    def on_thread_error(args):
        if args.exc_type is SystemExit:
            return
        log(f'執行緒錯誤（{getattr(args.thread, "name", "?")}）：' +
            ''.join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback)).strip())
    threading.excepthook = on_thread_error


def run(source, engine, should_stop=lambda: False, paused=lambda: False):
    """把畫面來源接到引擎。回傳處理的幀數與經過秒數。"""
    gen = source.frames()
    try:
        t, frame = next(gen)
    except StopIteration:
        return 0, 0.0
    t0 = time.perf_counter()
    while t is not None and not should_stop():
        wait = 0.5 if paused() else engine.feed(t, frame)
        try:
            t, frame = gen.send(wait)
        except StopIteration:
            break
    return engine.frames, time.perf_counter() - t0


def test_video(a):
    name = os.path.splitext(os.path.basename(a.video))[0]
    log = Logger(f'測試 {name}')
    writer = Writer(a.db, source_name=f'測試 {name}', log=log)
    engine = Engine(writer, log, snap_dir=os.path.join(HERE, '..', 'out', '快照'), sync_ui=not a.realtime,
                    lang_setting=a.lang or 'auto')
    n, secs = run(VideoSource(a.video, realtime=a.realtime, start=a.start, end=a.end), engine)
    log(f'畫面處理完：{n} 幀，{secs:.0f} 秒；等待背景 OCR（剩 {engine.worker.pending()} 件）…')
    engine.close()
    writer.close()
    log(f'完成：背景 OCR {engine.worker.done} 件，共 {engine.worker.busy_s:.0f} 秒；各類：{engine.worker.kinds}')


SHOT_DIR = os.path.join(DATA_DIR, '截圖')
SETTINGS = os.path.join(DATA_DIR, '設定.json')


def load_settings():
    import json
    try:
        with open(SETTINGS, encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return {}


def save_settings(s):
    import json
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(SETTINGS, 'w', encoding='utf-8') as f:
        json.dump(s, f, ensure_ascii=False, indent=2)


def live(a):
    """常駐模式。主畫面是本地網頁（倉庫等紀錄＋「運作」分頁）；讀字在背景執行，狀態視窗預設隱藏。"""
    import json
    import traceback
    import webbrowser
    import pystray
    from PIL import Image, ImageDraw
    from status_ui import Status, StatusWindow
    import webui

    port = int(os.environ.get('STATS_PORT') or webui.PORT)   # 測試時可另開一個埠，不影響正在用的工具
    # 同一時間只能有一個工具在執行（Windows 具名 mutex；只靠「連得上主畫面」判斷不可靠：
    # 舊的那個一時沒回應，就會再開一個，兩個搶同一個埠，頁面就打不開）
    import ctypes
    k32 = ctypes.windll.kernel32
    k32.CreateMutexW.restype = ctypes.c_void_p
    k32.CloseHandle.argtypes = [ctypes.c_void_p]
    mutex_name = f'Local\\sywdatalab-tool-{port}'
    mutex = k32.CreateMutexW(None, False, mutex_name)          # 程式結束時系統自動釋放
    if k32.GetLastError() == 183:                              # ERROR_ALREADY_EXISTS：已經有一個在跑
        url = None
        for _ in range(3):
            url = webui.already_running(port, timeout=3)
            if url:
                break
        from uploader import TOOL_VERSION as mine
        other = webui.running_version(port) if url else None
        if url and other == mine:  # 同一版已經開著：只打開主畫面
            if not a.no_browser:
                webbrowser.open(url)
            return
        if not url:
            # 2026-12-03：舊的還在跑、主畫面卻沒有回應時，使用者只能開工作管理員。改成直接問要不要結束它
            old_pid = read_pid(port)
            if old_pid is None or ctypes.windll.user32.MessageBoxW(
                    None, '聖遺物統計工具已經在執行，但主畫面沒有回應。\n\n'
                          '要結束執行中的工具並重新啟動嗎？\n'
                          '（已寫進紀錄的資料不受影響；正在背景讀字、還沒寫入的幾筆可能會遺失）',
                    '聖遺物統計工具', 0x4 | 0x30) != 6:         # MB_YESNO；6＝IDYES
                if old_pid is None:
                    ctypes.windll.user32.MessageBoxW(
                        None, '聖遺物統計工具已經在執行，但主畫面沒有回應。\n\n'
                              '請在右下角系統匣的工具圖示按右鍵選「結束」；如果圖示不見了，'
                              '在工作管理員結束「pythonw.exe」後再重新開啟。', '聖遺物統計工具', 0x30)
                return
            kill_tool(old_pid)
            other = '不明'
        else:
            # 開著的是別的版本（例如解壓了新版、舊版還在背景）：請它存檔結束，等它真的結束再啟動這一版
            webui.request_quit(port)
        k32.CloseHandle(mutex)         # 自己也拿著同一個 mutex，要先放掉才看得出舊的結束了沒
        deadline = time.time() + 180   # 舊版結束前會先把背景讀字做完、存檔
        while True:
            mutex = k32.CreateMutexW(None, False, mutex_name)
            if k32.GetLastError() != 183:
                break                  # 舊版已經結束
            k32.CloseHandle(mutex)
            if time.time() > deadline:
                ctypes.windll.user32.MessageBoxW(
                    None, f'正在執行的統計工具（版本 {other or "不明"}）還沒結束，無法啟動 {mine}。\n\n'
                          '請在右下角系統匣的工具圖示按右鍵選「結束」，等它關閉後再開啟一次。', '聖遺物統計工具', 0x30)
                return
            time.sleep(1)
    _keep = mutex                 # 保留 mutex 直到程式結束
    write_pid(port)

    sys.path.insert(0, os.path.join(HERE, '..', 'proto'))
    import report
    import lang as langpacks
    lang_codes, lang_default = langpacks.codes(), langpacks.DEFAULT
    lang_names = {c: langpacks.get(c).name for c in lang_codes}

    new_install = not (os.path.exists(SETTINGS) or os.path.exists(a.db))   # 要在建資料庫之前看
    settings = load_settings()
    mark_existing_install(settings, new_install)
    # 工具介面語言（2026-12-09）：zh-Hans／zh-Hant／en。沒設定過就依 Windows 顯示語言
    import i18n
    import status_ui
    ui = {'lang': i18n.norm(settings.get('ui_lang') or i18n.system_lang())}
    T = lambda s: i18n.tr(s, ui['lang'])
    status_ui.T, status_ui.SV = T, (lambda s: i18n.sv(s, ui['lang']))
    status = Status()
    log = Logger(f'{datetime.now():%Y-%m-%d}', status)
    install_crash_log(log)
    flags = {'quit': False}
    video_done = {'v': False}
    status.recording = True       # 「停止記錄」已移除：工具開著就記錄，不想記錄就結束工具
    if settings.pop('recording', None) is not None:
        save_settings(settings)
    report_path = os.path.join(DATA_DIR, '本地紀錄.html')
    shot = {'on': bool(settings.get('shots')), 'dir': None, 'done': 0}   # done：已結束的記錄段存了幾張

    # 開機自動啟動（2026-12-19）：預設開啟；每次啟動依設定重寫登錄檔（安裝資料夾換了也跟著更新）
    import autostart
    boot = {'available': autostart.available(DATA_DIR), 'error': None}

    def set_autostart(on, startup=False):
        settings['autostart'] = bool(on)
        if not startup:
            save_settings(settings)
        if boot['available']:
            boot['error'] = autostart.apply(bool(on))
            if boot['error']:
                log(f'── 開機自動啟動設定失敗：{boot["error"]}')
            elif not startup:
                log('── 開機自動啟動：' + ('開' if on else '關'))

    set_autostart(settings.get('autostart', True), startup=True)

    def new_shot_dir():
        shot['dir'] = os.path.join(SHOT_DIR, f'{datetime.now():%Y-%m-%d_%H%M%S}')
        shot['done'] = 0
        if status.engine is not None:
            status.engine.shots = 0
        return shot['dir']

    if shot['on']:
        new_shot_dir()

    from writer import ensure_db
    ensure_db(a.db)               # 新安裝時就建好資料表（還沒偵測到原神，主畫面與上傳也要能用）

    # 上傳（計畫書 6.2、6.6）。少了套件也不影響記錄，只是不能上傳。
    try:
        from uploader import Uploader
        up = Uploader(a.db, DATA_DIR, settings, save_settings, log)
        up_problem = None
    except Exception as e:
        up, up_problem = None, f'上傳功能無法使用：{e!r}'
        log('── ' + up_problem)

    from updater import Updater
    from uploader import TOOL_VERSION as _VER
    upd = Updater(DATA_DIR, log, user_agent=f'sywdatalab-tool/{_VER}')

    def make_icon(color):
        img = Image.new('RGBA', (64, 64), (0, 0, 0, 0))
        ImageDraw.Draw(img).ellipse((6, 6, 58, 58), fill=color)
        return img

    def set_icon():
        color = {'記錄中': '#2f7d4f', '已停止': '#b07a1e', '錯誤': '#b4531c'}.get(status.mode, '#8f8b83')
        icon.icon = make_icon(color)
        icon.title = f'聖遺物統計工具：{status.mode}'

    def set_shots(on):
        shot['on'] = bool(on)
        settings['shots'] = shot['on']
        save_settings(settings)
        d = new_shot_dir() if on else None
        if status.engine is not None:
            status.engine.shot_dir = d
        log('── 保留截圖：' + (f'開（存到 {os.path.abspath(d)}）' if on else '關'))

    def rebuild_report():
        """另存一份單檔頁面（本地資料/本地紀錄.html），工具沒開時也能直接看紀錄。"""
        try:
            if os.path.exists(a.db):
                return report.build_report(a.db, report_path, lang=ui['lang'])
        except Exception as e:
            log(f'產生本地紀錄頁面失敗：{e!r}')
        return None

    # ── 給網頁用的控制介面 ─────────────────────────────────
    cache = {'rev': None, 'data': None}
    lock = threading.Lock()

    def rev():
        w = status.writer
        return f"{status.gen}-{sum(w.counts.values()) if w else 0}"

    def data_json():
        with lock:
            r = rev()
            if cache['rev'] != r or cache['data'] is None:
                if os.path.exists(a.db):
                    d = report.build_data(a.db)
                else:
                    d = {'generated': f'{datetime.now():%Y-%m-%d %H:%M:%S}', 'sources': [], 'uids': [], 'artifacts': [], 'records': [], 'icons': {}}
                cache['data'], cache['rev'] = d, r
            return cache['data']

    import reports_local

    class Ctl:
        def upload_preview(self, uid):
            if up is None:
                return {'error': up_problem}
            return up.preview(uid)

        def report_shots(self, record_id):
            return reports_local.candidates(a.db, SHOT_DIR, record_id)

        def shot_index(self):
            return {str(k): v for k, v in reports_local.shot_index(a.db, SHOT_DIR).items()}

        def shot_bytes(self, name):
            with open(reports_local.shot_path(SHOT_DIR, name), 'rb') as f:
                return f.read()

        def page(self):
            return report.render_page(data_json(), ui['lang'])

        def data(self):
            return json.dumps(data_json(), ensure_ascii=False)

        def status(self, since):
            with status.lock:
                lines, total = list(status.lines), status.total
            first = total - len(lines)
            reset = since < first or since > total
            new = lines if reset else lines[len(lines) - (total - since):] if total > since else []
            e, w = status.engine, status.writer
            eng = None
            if e is not None and status.mode in ('記錄中', '已停止'):
                now = time.time()
                fps = (e.frames - status.fps_frames) / max(1e-6, now - status.fps_t) if now - status.fps_t < 5 else 0
                if now - status.fps_t >= 1:
                    status.fps_frames, status.fps_t = e.frames, now
                    status.fps = fps
                eng = {'state': e.state, 'fps': status.fps, 'queue': e.worker.pending(), 'done': e.worker.done, 'busy': e.worker.busy_s,
                       'why': getattr(getattr(status, 'src', None), 'why', None),
                       'screen': e.screen_text() if hasattr(e, 'screen_text') else None}
            return {'mode': status.mode, 'error': status.error, 'game': status.game, 'recording': status.recording,
                    'autostart': {'on': settings.get('autostart', True), 'available': boot['available'], 'error': boot['error']},
                    'shots': shot['on'], 'shot_dir': os.path.abspath(shot['dir']) if shot['dir'] else None,
                    'shot_count': shot['done'] + (e.shots if e is not None else 0), 'window': status.window,
                    'engine': eng, 'uid': w.uid if w else None, 'counts': w.counts if w else None,
                    'upload': up.status() if up else {'unavailable': up_problem}, 'updater': upd.status(),
                    'first_run': first_run_due(up, settings),
                    'lang': {'setting': settings.get('game_lang_setting', 'auto'),
                             'current': e.lang if e is not None else settings.get('game_lang', lang_default),
                             'choices': [{'code': c, 'name': lang_names[c]} for c in lang_codes]},
                    'rev': rev(), 'total': total, 'reset': reset, 'lines': new}

        def post(self, path, body):
            if path == '/api/firstrun':
                return first_run_apply(body, up, settings, set_shots, log, set_autostart)
            if path == '/api/autostart':
                set_autostart(bool(body.get('on')))
                return {'ok': boot['error'] is None, 'error': boot['error']}
            if path == '/api/shots':
                set_shots(body.get('on'))
            elif path == '/api/lang':
                code = body.get('lang')
                if code != 'auto' and code not in lang_codes:
                    return {'ok': False, 'error': f'不認得的語言：{code}'}
                settings['game_lang_setting'] = code
                if code != 'auto':
                    settings['game_lang'] = code
                save_settings(settings)
                log(f'── 介面語言設定：{"自動判斷" if code == "auto" else lang_names[code]}')
                if status.engine is not None:
                    status.engine.set_lang_setting(code)
            elif path == '/api/uid/remove':
                # 本地移除 UID（2026-12-10）：連同紀錄一起刪除，無法復原；伺服器上已上傳的資料不受影響
                import sqlite3
                import store
                uid = str(body.get('uid') or '')
                w = status.writer
                if w is not None and w.uid == uid and status.mode == '記錄中':
                    return {'ok': False, 'error': '原神正在記錄這個 UID，請先關閉原神再移除。'}
                if up is not None:
                    why = up.removal_block(uid)
                    if why:
                        return {'ok': False, 'error': why}
                with (up.lock if up is not None else threading.Lock()):
                    db = sqlite3.connect(a.db, timeout=30)
                    try:
                        if not db.execute('SELECT 1 FROM uids WHERE uid=?', (uid,)).fetchone():
                            return {'ok': False, 'error': '找不到這個 UID。'}
                        counts, shots = store.remove_uid(db, uid)
                        db.commit()
                    finally:
                        db.close()
                gone = 0
                for n in shots:
                    try:
                        os.remove(reports_local.shot_path(SHOT_DIR, n))
                        gone += 1
                    except (OSError, ValueError):
                        pass
                if (settings.get('send_uid') or {}).pop(uid, None) is not None:
                    save_settings(settings)
                status.gen += 1                  # 讓網頁重新抓資料
                log(f'── 移除 UID {uid}：紀錄 {counts["records"]} 筆、聖遺物 {counts["artifacts"]} 件、截圖 {gone} 張')
                threading.Thread(target=rebuild_report, daemon=True).start()
                return {'ok': True, **counts, 'shots': gone}
            elif path == '/api/ui_lang':
                code = body.get('lang')
                if code not in i18n.LANGS:
                    return {'ok': False, 'error': f'不認得的語言：{code}'}
                ui['lang'] = settings['ui_lang'] = code
                save_settings(settings)
                log(f'── 工具介面語言：{code}')
                threading.Thread(target=rebuild_report, daemon=True).start()
            elif path == '/api/window':
                win.show() if body.get('show') else win.hide()
            elif path == '/api/open':
                d = SHOT_DIR if body.get('what') == 'shots' else LOG_DIR
                d = shot['dir'] if body.get('what') == 'shots' and shot['dir'] and os.path.isdir(shot['dir']) else d
                os.makedirs(d, exist_ok=True)
                os.startfile(os.path.abspath(d))
            elif path == '/api/quit':
                quit_app()
            elif path == '/api/update/apply':
                if not upd.available:
                    return {'ok': False, 'error': '這個版本不能自動更新，請到測試頁下載新版'}
                if up is None or not up.update:
                    return {'ok': False, 'error': '目前沒有新版本'}
                upd.apply_when_ready = True
                if upd.state == 'ready':
                    upd.apply(quit_app)
                else:
                    upd.prepare(up.update)
            elif path in ('/api/report', '/api/report/withdraw'):
                try:
                    rid = int(body.get('record'))
                    if path == '/api/report':
                        reports_local.add(a.db, SHOT_DIR, rid, body.get('desc'), body.get('images'))
                        log(f'── 報錯：紀錄 #{rid}（{len(body.get("images") or [])} 張截圖）')
                    else:
                        reports_local.withdraw(a.db, rid)
                        log(f'── 撤回報錯：紀錄 #{rid}')
                except (TypeError, ValueError) as e:
                    return {'ok': False, 'error': str(e)}
                status.gen += 1                  # 讓頁面重新抓資料（被報錯的紀錄要隱藏／顯示）
                if up is not None:
                    up.wake()
            elif path.startswith('/api/upload/'):
                if up is None:
                    return {'ok': False, 'error': up_problem}
                try:
                    act = path.rsplit('/', 1)[1]
                    if act == 'register':
                        up.register()
                    elif act == 'toggle':
                        up.set_upload(str(body.get('uid')), bool(body.get('on')))
                    elif act == 'senduid':
                        up.set_send_uid(str(body.get('uid')), bool(body.get('send')))
                    elif act == 'login':
                        up.approve_login(str(body.get('code', '')))
                    elif act == 'rotate':
                        up.rotate_recovery()
                    elif act == 'ack':
                        up.ack_recovery()
                    elif act == 'sync':
                        up.sync_now()
                    else:
                        raise KeyError(path)
                except (RuntimeError, OSError) as e:
                    return {'ok': False, 'error': str(e)}
            else:
                raise KeyError(path)
            return {'ok': True}

    ctl = Ctl()
    srv, url = webui.start(ctl, port, on_error=log)
    web = {'srv': srv}

    def web_watchdog():
        # 2026-12-03：工具還在跑、讀字也正常，主畫面卻一連線就被斷開（頁面顯示「工具未執行」），日誌沒有任何錯誤。
        # 每 30 秒自己連一次主畫面；連續兩次失敗就把各執行緒在做什麼寫進日誌，並重新開一個伺服器
        fails = 0
        while not flags['quit']:
            for _ in range(30):
                if flags['quit']:
                    return
                time.sleep(1)
            if webui.already_running(web['srv'].server_address[1], timeout=10):
                fails = 0
                continue
            fails += 1
            if fails < 2 or flags['quit']:
                continue
            log('── 主畫面沒有回應，重新啟動主畫面伺服器；當下各執行緒：\n' + thread_dump())
            try:
                web['srv'].socket.close()
            except Exception:
                pass
            try:
                web['srv'], new_url = webui.start(ctl, web['srv'].server_address[1], on_error=log)
                log(f'── 主畫面已重新啟動（{new_url}）')
            except Exception as e:
                log(f'── 主畫面重新啟動失敗：{e!r}')
            fails = 0

    threading.Thread(target=web_watchdog, daemon=True, name='web-watchdog').start()

    def open_page(*_):
        webbrowser.open(url)

    def quit_app(*_):
        # 先讓擷取停下、等背景讀字做完並把強化／重塑事件寫進資料庫，再關閉。
        # （強化事件在離開強化頁時才組合；直接關掉會把還沒組合的資料丟掉）
        if flags['quit']:
            return
        flags['quit'] = True
        status.mode, status.error = '正在儲存…', None
        log('── 結束：等待背景讀字與存檔完成…')

        def finish():
            watcher_thread.join(timeout=600)
            rebuild_report()
            log('── 結束')
            icon.stop()
            web['srv'].shutdown()
            status.exit_now = True       # 由視窗的更新迴圈在主執行緒關閉（tkinter 不能從其他執行緒操作）
        threading.Thread(target=finish, daemon=True).start()

    win = StatusWindow(status, open_page,
                       lambda: os.startfile(os.path.abspath(LOG_DIR)), quit_app)
    icon = pystray.Icon('artifact-stats', make_icon('#8f8b83'), T('聖遺物統計工具'), menu=pystray.Menu(
        pystray.MenuItem(lambda item: T('開啟主畫面'), open_page, default=True),
        pystray.MenuItem(lambda item: T('隱藏狀態視窗') if status.window else T('顯示狀態視窗'),
                         lambda *_: win.hide() if status.window else win.show()),
        pystray.MenuItem(lambda item: T('結束'), quit_app)))

    def remember_lang(code):
        # 判斷出的介面語言記在設定裡：下次啟動直接用、上傳時的 client.lang 也用這個
        settings['game_lang'] = code
        save_settings(settings)

    def notify(msg):
        # 工具啟動時原神已經開著：一啟動就會找到原神，這時系統匣圖示還沒出現，通知會被 Windows 丟掉（2026-12-09）。
        # 等圖示出現（最多 10 秒）再通知
        for _ in range(100):
            if getattr(icon, 'visible', False):
                break
            time.sleep(0.1)
        try:
            icon.notify(T(msg), T('聖遺物統計工具'))
        except Exception as e:
            log(f'── 通知失敗：{e!r}')

    def watcher():
        log(f'── 工具啟動（主畫面 {url}），等待原神')
        # 啟動通知（2026-12-10）：原神全螢幕或「玩遊戲時勿擾」會吞掉「偵測到原神」的通知，
        # 所以在桌面上啟動工具時先通知一次，確定工具在背景執行。原神已經開著時直接用偵測到的通知，不連發兩則
        if a.video or find_game_window() is None:
            notify('統計工具已在背景執行，開啟原神後會自動記錄。點系統匣圖示可開啟主畫面。')
        while not flags['quit']:
            try:
                if a.video:   # 測試：用錄屏代替原神（只跑一次）
                    info = None if video_done['v'] else (0, (0, 0, 2560, 1440))
                else:
                    info = find_game_window()
                if info is None:
                    status.mode, status.game = '等待原神', '未找到（請開啟原神）'
                    set_icon()
                    for _ in range(20):
                        if flags['quit']:
                            break
                        time.sleep(0.1)
                    continue
                hwnd, (l, t, r, b) = info
                if r - l < 320 or b - t < 240:
                    # 原神最小化時視窗大小是 0×0：先等它還原，不然解析度會記成 0x0（2026-12-09）
                    status.mode, status.game = '等待原神', '已找到，但視窗已最小化'
                    set_icon()
                    for _ in range(10):
                        if flags['quit']:
                            break
                        time.sleep(0.1)
                    continue
                status.game = f'已找到（{r - l}×{b - t}）'
                if settings.get('res') != f'{r - l}x{b - t}':
                    settings['res'] = f'{r - l}x{b - t}'
                    save_settings(settings)
                status.mode = '記錄中'
                status.error = None
                set_icon()
                notify('偵測到原神，開始記錄聖遺物。點系統匣圖示可開啟主畫面。')
                log(f'── 原神啟動（{r - l}×{b - t}），開始記錄')
                writer = Writer(a.db, log=log, res=f'{r - l}x{b - t}')
                writer.signer = up.sign_record if up is not None else None
                writer.drop_signer = up.sign_drop if up is not None else None
                # 讀到 UID 馬上叫醒上傳執行緒：新 UID 立刻自動開啟上傳（之前要等下一輪，最久 10 分鐘，期間的掉落不算在上傳期間內）
                writer.on_uid = (lambda uid: up.wake()) if up is not None else None
                engine = Engine(writer, log, snap_dir=os.path.join(DATA_DIR, '快照'),
                                lang_setting=a.lang or settings.get('game_lang_setting', 'auto'),
                                lang_last=settings.get('game_lang'), on_lang=remember_lang)
                engine.shot_dir = shot['dir'] if shot['on'] else None
                writer.tool, writer.lang_of = _VER, (lambda e=engine: e.lang)
                status.gen += 1
                status.writer, status.engine = writer, engine
                src = VideoSource(a.video, realtime=True, start=a.start, end=a.end) if a.video else LiveSource(log=log, should_stop=lambda: flags['quit'])
                status.src = src
                run(src, engine, should_stop=lambda: flags['quit'])
                video_done['v'] = True
                log('── 原神關閉，等待背景讀字完成…')
                engine.close()
                writer.close()
                rebuild_report()
                log('── 停止（資料已存檔）')
                shot['done'] += engine.shots
                status.engine = None
            except Exception as e:
                status.mode, status.error = '錯誤', type(e).__name__
                set_icon()
                log('發生錯誤：' + ''.join(traceback.format_exception(e)).strip())
                time.sleep(5)

    icon.run_detached()
    if up is not None:
        up.start(should_stop=lambda: flags['quit'])   # 沒註冊、沒開啟上傳時不會連線
    def update_loop():
        # 有新版本就在背景下載；原神沒在執行（等待原神）時自動套用，或使用者按「立即更新」後馬上套用
        while not flags['quit']:
            try:
                if up is not None and up.update and upd.available:
                    upd.prepare(up.update)
                    if upd.state == 'ready' and (upd.apply_when_ready or
                                                 (settings.get('auto_update', True) and status.mode == '等待原神')):
                        upd.apply(quit_app)
            except Exception as e:
                log(f'── 更新檢查錯誤：{e!r}')
            for _ in range(30):
                if flags['quit']:
                    return
                time.sleep(1)

    threading.Thread(target=update_loop, daemon=True, name='update').start()

    def shots_loop():
        # 保留截圖的上限：預設 14 天、2 GB（設定檔 shots_keep_days、shots_max_gb），啟動時與之後每小時檢查
        import shots_prune
        while not flags['quit']:
            try:
                shots_prune.prune(SHOT_DIR, a.db, keep_days=float(settings.get('shots_keep_days', shots_prune.KEEP_DAYS)),
                                  max_gb=float(settings.get('shots_max_gb', shots_prune.MAX_GB)), current=shot['dir'], log=log)
            except Exception as e:
                log(f'── 清理舊截圖錯誤：{e!r}')
            for _ in range(3600):
                if flags['quit']:
                    return
                time.sleep(1)

    threading.Thread(target=shots_loop, daemon=True, name='shots-prune').start()
    watcher_thread = threading.Thread(target=watcher)
    watcher_thread.start()
    if not a.no_browser:
        open_page()          # 新安裝：主畫面會先跳出「第一次設定」（first_run）
    win.mainloop()          # 狀態視窗是主迴圈（預設隱藏）；關掉視窗只是隱藏
    flags['quit'] = True
    watcher_thread.join(timeout=600)   # 萬一視窗被其他方式關掉，也要等存檔完成


def mark_existing_install(settings, new_install):
    """「第一次設定」只給新安裝的人（沒有設定檔、也沒有資料庫）。已經在用但沒註冊的人更新後不問：直接記成問過了。"""
    if not new_install and 'register_asked' not in settings:
        settings['register_asked'] = False      # False＝舊使用者，沒問過也不問
        save_settings(settings)


def first_run_due(up, settings):
    """第一次開啟（新安裝、還沒註冊、也還沒設定過）：主畫面跳出「第一次設定」（2026-12-10）。"""
    return up is not None and not up.account and 'register_asked' not in settings


def first_run_apply(body, up, settings, set_shots, log, set_autostart=None):
    """主畫面的「第一次設定」（2026-12-10，原本是 Windows 彈窗）：註冊、自動上傳、上傳 UID、保留截圖、開機自動啟動。
    註冊失敗時回傳錯誤、不記成已設定（使用者可以重試，或取消勾選註冊先完成其他設定）。"""
    reg = bool(body.get('register'))
    settings['send_uid_default'] = bool(body.get('send_uid', True))   # 之後開啟上傳的 UID 預設要不要上傳 UID
    settings['auto_upload'] = bool(body.get('auto_upload')) if reg else True   # 沒註冊：之後在「運作」註冊時照預設全部開啟
    save_settings(settings)
    set_shots(bool(body.get('shots')))
    if set_autostart is not None:
        set_autostart(bool(body.get('autostart', True)))
    if reg and up is not None and not up.account:
        try:
            up.register()
        except Exception as e:
            log(f'── 第一次設定：註冊失敗：{e}')
            return {'ok': False, 'error': str(e)}
    settings['register_asked'] = True
    save_settings(settings)
    log('── 第一次設定：' + '、'.join([
        '註冊' if reg else '不註冊', *(['自動上傳' if settings['auto_upload'] else '不自動上傳'] if reg else []),
        '上傳 UID' if settings['send_uid_default'] else '不上傳 UID', '保留截圖' if body.get('shots') else '不保留截圖',
        '開機自動啟動' if body.get('autostart', True) else '開機不自動啟動']))
    return {'ok': True}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--video')
    ap.add_argument('--realtime', action='store_true')
    ap.add_argument('--start', type=float, default=0.0)
    ap.add_argument('--end', type=float, default=None)
    ap.add_argument('--db', default=os.path.join(DATA_DIR, '紀錄.db'))   # 跟著資料夾走（打包版放在使用者資料夾）
    ap.add_argument('--no-browser', action='store_true', help='啟動時不自動打開主畫面')
    ap.add_argument('--ui', action='store_true', help='搭配 --video：用錄屏跑完整的常駐介面（主畫面、運作分頁）')
    ap.add_argument('--lang', help='遊戲介面語言（zh-Hans、zh-Hant…；預設依設定，錄屏測試預設自動判斷）')
    a = ap.parse_args()
    if a.video and not a.ui:
        test_video(a)
    else:
        live(a)


if __name__ == '__main__':
    try:
        main()
    except Exception:
        # 用 pythonw 在背景執行時沒有主控台，錯誤寫進日誌並跳出提示
        import traceback
        os.makedirs(LOG_DIR, exist_ok=True)
        with open(os.path.join(LOG_DIR, '啟動錯誤.log'), 'a', encoding='utf-8') as f:
            f.write(f'{datetime.now():%Y-%m-%d %H:%M:%S}\n{traceback.format_exc()}\n')
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, f'聖遺物統計工具發生錯誤，詳細內容在\n{os.path.abspath(LOG_DIR)}\\啟動錯誤.log',
                                             '聖遺物統計工具', 0x10)
        except Exception:
            pass
        raise
