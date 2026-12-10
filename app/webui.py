"""本地網頁：倉庫等紀錄頁面就是主畫面，另外提供「運作」分頁要的狀態與控制。

只聽 127.0.0.1（外部連不進來）。為了不讓其他網站透過瀏覽器偷偷呼叫控制功能：
- 只接受 Host 是 127.0.0.1／localhost 的請求（擋 DNS rebinding）；
- 控制用的 POST 必須帶自訂標頭 X-Tool: 1（跨網站的請求帶不了，瀏覽器會先問，而這裡不回應預檢）。
"""
import json
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

PORT = 8770
APP_ID = 'artifact-stats'


def already_running(port=PORT, timeout=1):
    """同一台電腦已經開著工具：回傳它的網址，否則 None。"""
    try:
        with urllib.request.urlopen(f'http://127.0.0.1:{port}/api/ping', timeout=timeout) as r:
            if json.loads(r.read()).get('app') == APP_ID:
                return f'http://127.0.0.1:{port}/'
    except Exception:
        pass
    return None


def running_version(port=PORT, timeout=3):
    """正在執行的那個工具的版本；問不到回傳 None（0.5.0 起的狀態都有 upload.version）。"""
    try:
        with urllib.request.urlopen(f'http://127.0.0.1:{port}/api/status?since=0', timeout=timeout) as r:
            return (json.loads(r.read()).get('upload') or {}).get('version')
    except Exception:
        return None


def request_quit(port=PORT, timeout=5):
    """請正在執行的工具存檔後結束（跟按「結束工具」一樣）。"""
    try:
        req = urllib.request.Request(f'http://127.0.0.1:{port}/api/quit', data=b'{}', method='POST',
                                     headers={'Content-Type': 'application/json', 'X-Tool': '1'})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status == 200
    except Exception:
        return False


class _Handler(BaseHTTPRequestHandler):
    ctl = None            # 由 start() 指定：提供 page()、data()、status()、post()

    def log_message(self, *a):
        pass              # 不印每個請求

    def _host_ok(self):
        host = (self.headers.get('Host') or '').split(':')[0]
        return host in ('127.0.0.1', 'localhost')

    def _send(self, code, body, ctype='application/json; charset=utf-8'):
        if isinstance(body, str):
            body = body.encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False))

    def do_GET(self):
        if not self._host_ok():
            return self._send(403, 'forbidden', 'text/plain')
        u = urlparse(self.path)
        try:
            if u.path in ('/', '/index.html'):
                return self._send(200, self.ctl.page(), 'text/html; charset=utf-8')
            if u.path == '/api/ping':
                return self._json({'app': APP_ID})
            if u.path == '/api/status':
                since = int((parse_qs(u.query).get('since') or ['0'])[0])
                return self._json(self.ctl.status(since))
            if u.path == '/api/data':
                return self._send(200, self.ctl.data())
            q = parse_qs(u.query)
            if u.path == '/api/report/shots':          # 報錯：這筆紀錄前後的截圖
                return self._json({'shots': self.ctl.report_shots(int((q.get('record') or ['0'])[0]))})
            if u.path == '/api/shots/index':           # 有對應截圖的紀錄（查看紀錄時顯示「截圖」按鈕）
                return self._json({'index': self.ctl.shot_index()})
            if u.path == '/api/upload/preview':        # 這個 UID 會上傳的資料
                return self._send(200, json.dumps(self.ctl.upload_preview((q.get('uid') or [''])[0]), ensure_ascii=False))
            if u.path == '/shot':                      # 顯示一張保留的截圖（只限截圖資料夾）
                try:
                    return self._send(200, self.ctl.shot_bytes((q.get('name') or [''])[0]), 'image/jpeg')
                except ValueError:
                    return self._send(404, 'not found', 'text/plain')
        except Exception as e:
            return self._json({'error': repr(e)}, 500)
        self._send(404, 'not found', 'text/plain')

    def do_POST(self):
        if not self._host_ok() or self.headers.get('X-Tool') != '1':
            return self._send(403, 'forbidden', 'text/plain')
        try:
            n = int(self.headers.get('Content-Length') or 0)
            body = json.loads(self.rfile.read(n) or b'{}') if n else {}
            return self._json(self.ctl.post(urlparse(self.path).path, body))
        except KeyError:
            return self._send(404, 'not found', 'text/plain')
        except Exception as e:
            return self._json({'error': repr(e)}, 500)


class _ExclusiveServer(ThreadingHTTPServer):
    """獨占埠。Python 的 HTTPServer 預設開 SO_REUSEADDR，在 Windows 上這會讓好幾個程式同時綁同一個埠，
    連線被隨機分給它們、互相重設（2026-11-30 發生過：三個工具同時開在 8770，頁面打不開）。"""
    allow_reuse_address = False
    on_error = None       # 由主程式指定：處理請求時的錯誤寫進日誌（用 pythonw 執行時沒有 stderr，預設的輸出會消失）

    def process_request(self, request, client_address):
        # 2026-12-03：工具執行一陣子後，主畫面每個連線都被立刻斷開；當時伺服器迴圈還活著、沒有任何處理中的請求，
        # 最可能是開新執行緒失敗。開不了執行緒就在伺服器自己的執行緒裡直接處理（主畫面的請求都很快）
        try:
            super().process_request(request, client_address)
        except RuntimeError:
            if not getattr(self, '_thread_fail_logged', False):
                self._thread_fail_logged = True
                self.handle_error(request, client_address)
            try:
                self.finish_request(request, client_address)
            except Exception:
                self.handle_error(request, client_address)
            self.shutdown_request(request)

    def handle_error(self, request, client_address):
        import traceback
        if self.on_error is not None:
            try:
                self.on_error('主畫面伺服器錯誤：' + traceback.format_exc().strip())
            except Exception:
                pass

    def server_bind(self):
        import socket
        if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def start(ctl, port=PORT, on_error=None):
    """在背景執行緒開網頁伺服器，回傳 (伺服器, 網址)。指定的埠被別的程式占用時往後找。"""
    _Handler.ctl = ctl
    last = None
    for p in range(port, port + 10):
        try:
            srv = _ExclusiveServer(('127.0.0.1', p), _Handler)
            break
        except OSError as e:
            last = e
    else:
        raise last
    srv.daemon_threads = True
    srv.on_error = on_error
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f'http://127.0.0.1:{srv.server_address[1]}/'
