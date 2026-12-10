"""自動更新（封閉測試的可攜版）。

流程：
1. 已註冊的工具每小時查（0.5.2 以前每 6 小時） /api/v1/config（uploader.check_update），伺服器給最新版本、zip 網址與 SHA-256。
2. 有新版本就在背景下載 zip（只接受 https://sywdatalab.com/download/ 底下的檔案），比對 SHA-256、檢查內容結構，
   解壓到安裝資料夾旁邊的「<資料夾名>.new」。
   小工具包（2026-12-03 加入）：伺服器另給小的工具包（lite_zip／lite_sha256，只有 tool\\ 與啟動檔，幾 MB）和新版執行環境的指紋（runtime）。
   目前 python\\ 的指紋（runtime_hash）一樣時，把 python\\ 複製到「.new」、只下載小的工具包解壓進去；不一樣就下載完整版。
3. 套用：寫一個 PowerShell 腳本（UTF-8 BOM，路徑可以有中文），等工具結束後把舊資料夾改名成「.old」、新資料夾改成原本的名字
   （資料夾位置不變，捷徑與「啟動統計工具.bat」照常能用），啟動新版（有「聖遺物統計工具.exe」就用它，否則用 bat），再刪掉舊資料夾。改名失敗就直接從新資料夾啟動。
   紀錄與設定在 %LOCALAPPDATA%\\sywdatalab，不受影響。
4. 什麼時候套用：原神沒有在執行時自動套用；也可以在主畫面按「立即更新」。

只有可攜版能自動更新（從原始碼執行的開發版只顯示新版本連結）。
"""
import hashlib
import os
import shutil
import subprocess
import sys
import threading
import urllib.request
import zipfile

ALLOWED_PREFIXES = ('https://sywdatalab.com/download/',)
if os.environ.get('STATS_UPDATE_ALLOW'):       # 只給本機測試用（例如 http://127.0.0.1:8791/download/）
    ALLOWED_PREFIXES += (os.environ['STATS_UPDATE_ALLOW'],)
LAUNCHER = '啟動統計工具.bat'      # 每個版本都要有（0.5.15 以前的工具更新完會啟動它）
LAUNCHER_EXE = '聖遺物統計工具.exe'  # 0.5.16 起的啟動器（tools/launcher.cs）：重新啟動時用它，不閃主控台視窗


def install_root():
    """可攜版的安裝資料夾（含 python\\ 與 tool\\）；不是可攜版回傳 None。"""
    py = os.path.dirname(os.path.abspath(sys.executable))
    root = os.path.dirname(py)
    if os.path.basename(py).lower() == 'python' and os.path.isfile(os.path.join(root, 'tool', 'app', 'main.py')) \
            and os.path.isfile(os.path.join(root, LAUNCHER)):
        return root
    return None


def _ps_quote(s):
    return "'" + s.replace("'", "''") + "'"


def _runtime_files(py_dir):
    """python\\ 底下要算進執行環境的檔案（相對路徑用「/」、排序）。__pycache__ 不算（Python 執行時自己會產生）。"""
    out = []
    for d, dirs, files in os.walk(py_dir):
        dirs[:] = [x for x in dirs if x != '__pycache__']
        for f in files:
            p = os.path.join(d, f)
            out.append((os.path.relpath(p, py_dir).replace(os.sep, '/'), p))
    out.sort()
    return out


def runtime_hash(py_dir, copy_to=None):
    """執行環境（python\\ 資料夾）的指紋：每個檔案的相對路徑、大小、SHA-256 再合起來算 SHA-256。
    打包時（tools/build_dist.py）算一次給伺服器；更新時對安裝中的 python\\ 算，一樣才只下載小的工具包。
    copy_to：順便把檔案複製過去（讀一次就好；算出來的是複製出去的內容）。"""
    total = hashlib.sha256()
    for rel, p in _runtime_files(py_dir):
        h, size = hashlib.sha256(), 0
        dst = None
        if copy_to is not None:
            dst_path = os.path.join(copy_to, *rel.split('/'))
            os.makedirs(os.path.dirname(dst_path), exist_ok=True)
            dst = open(dst_path, 'wb')
        try:
            with open(p, 'rb') as f:
                for chunk in iter(lambda: f.read(1 << 20), b''):
                    h.update(chunk)
                    size += len(chunk)
                    if dst:
                        dst.write(chunk)
        finally:
            if dst:
                dst.close()
        if copy_to is not None:
            shutil.copystat(p, dst_path)
        total.update(f'{rel}\0{size}\0{h.hexdigest()}\n'.encode('utf-8'))
    return total.hexdigest()


class LiteUnusable(Exception):
    """小的工具包用不了（執行環境不同、檔案不對）：改下載完整版。"""


class Updater:
    def __init__(self, data_dir, log=print, root=None, allowed=ALLOWED_PREFIXES, user_agent='sywdatalab-tool'):
        self.dir = os.path.join(data_dir, '更新')
        self.root = root if root is not None else install_root()
        self.log, self.allowed, self.ua = log, allowed, user_agent
        self.lock = threading.Lock()
        self.state, self.progress, self.error = None, 0.0, None   # None／downloading／ready／applying／error
        self.version, self.staged = None, None
        self.apply_when_ready = False

    @property
    def available(self):
        return self.root is not None

    def status(self):
        return {'available': self.available, 'state': self.state, 'progress': round(self.progress, 3),
                'error': self.error, 'version': self.version}

    # ── 下載與檢查 ─────────────────────────────────────────
    def prepare(self, info):
        """info：{'latest', 'zip', 'sha256'}。已在準備或已準備好同一版就不重做。"""
        if not self.available or not info or not info.get('zip') or not info.get('sha256'):
            return False
        with self.lock:
            if self.version == info['latest'] and self.state in ('downloading', 'ready', 'applying'):
                return True
            if not str(info['zip']).startswith(self.allowed):
                self.state, self.error = 'error', f'更新檔網址不在允許的網域：{info["zip"]}'
                self.log('── 更新：' + self.error)
                return False
            self.state, self.progress, self.error, self.version = 'downloading', 0.0, None, info['latest']
        threading.Thread(target=self._prepare, args=(info,), daemon=True, name='updater').start()
        return True

    def _lite_info(self, info):
        """伺服器有給小的工具包（只有 tool\\ 與啟動檔，不含 python\\）且網址允許時回傳 (網址, SHA-256, 執行環境指紋)。"""
        z, s, r = info.get('lite_zip'), info.get('lite_sha256'), info.get('runtime')
        if z and s and r and str(z).startswith(self.allowed):
            return str(z), str(s).lower(), str(r).lower()
        return None

    def _fetch(self, url, sha256, latest, what, bad=RuntimeError):
        """下載（已經下載過、SHA-256 對的就不重下）並比對 SHA-256，回傳本機路徑。"""
        zpath = os.path.join(self.dir, os.path.basename(url.split('?')[0]))
        if not (os.path.exists(zpath) and self._sha256(zpath) == sha256.lower()):
            self.log(f'── 更新：下載新版 {latest}（{what}）…')
            self._download(url, zpath)
            got = self._sha256(zpath)
            if got != sha256.lower():
                os.remove(zpath)
                raise bad(f'SHA-256 不符（{got[:12]}…），已刪除下載的檔案')
        return zpath

    def _prepare_lite(self, info, lite):
        """執行環境沒變時：把目前的 python\\ 複製到「.new」（邊複製邊算指紋），一樣才下載小的工具包解壓進去。
        回傳「.new」路徑；執行環境不同回傳 None（改下載完整版）。下載失敗照常報錯（下次接著下載）。"""
        url, sha, want = lite
        staged = self.root + '.new'
        if os.path.exists(staged):
            shutil.rmtree(staged)
        self.log('── 更新：檢查執行環境（python 資料夾）是否和新版相同…')
        try:
            got = runtime_hash(os.path.join(self.root, 'python'), copy_to=os.path.join(staged, 'python'))
        except OSError as e:
            got = f'error: {e}'
        if got != want:
            self.log(f'── 更新：執行環境和新版不同（{got[:12]}… ≠ {want[:12]}…），下載完整版')
            shutil.rmtree(staged, ignore_errors=True)
            return None
        try:
            zpath = self._fetch(url, sha, info['latest'], '只有工具程式', bad=LiteUnusable)
            return self._extract(zpath, lite=True)
        except LiteUnusable as e:
            self.log(f'── 更新：{e}，下載完整版')
            shutil.rmtree(staged, ignore_errors=True)
            return None

    def _prepare(self, info):
        try:
            os.makedirs(self.dir, exist_ok=True)
            lite = self._lite_info(info)
            self.staged = self._prepare_lite(info, lite) if lite else None
            if self.staged is None:
                zpath = self._fetch(info['zip'], info['sha256'], info['latest'], '完整版')
                self.staged = self._extract(zpath)
            with self.lock:
                self.state, self.progress = 'ready', 1.0
            self.log(f'── 更新：新版 {info["latest"]} 已下載並檢查完成' +
                     ('，馬上套用' if self.apply_when_ready else '，原神沒在執行時會自動更新（或在主畫面按「立即更新」）'))
        except Exception as e:
            with self.lock:
                self.state, self.error = 'error', str(e)
            self.log(f'── 更新失敗：{e}')

    def _download(self, url, path, tries=10):
        """下載到 .part，中斷就用 Range 從斷點接著下載（2026-12-03：大陸測試者連到香港主機很慢，
        133 MB 下載到一半逾時、或連線提早結束只拿到一部分（SHA-256 不符），每次都從頭來）。
        .part 留著，下次檢查到新版時也會接著下載；下載完要跟伺服器給的大小一樣。"""
        import http.client
        import time
        import urllib.error
        tmp = path + '.part'
        last = None
        for attempt in range(tries):
            have = os.path.getsize(tmp) if os.path.exists(tmp) else 0
            headers = {'User-Agent': self.ua}
            if have:
                headers['Range'] = f'bytes={have}-'
            try:
                try:
                    r = urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60)
                except urllib.error.HTTPError as e:
                    if e.code == 416 and have:            # 已經下載完整（斷點就在檔尾）
                        os.replace(tmp, path)
                        return
                    raise
                with r:
                    cr = r.headers.get('Content-Range') or ''
                    if have and r.status == 206 and cr.startswith(f'bytes {have}-'):
                        mode, total = 'ab', int(cr.rsplit('/', 1)[1]) if not cr.endswith('/*') else 0
                    else:                                  # 伺服器不支援接續：從頭下載
                        mode, have, total = 'wb', 0, int(r.headers.get('Content-Length') or 0)
                    done = have
                    with open(tmp, mode) as f:
                        while True:
                            chunk = r.read(1 << 20)
                            if not chunk:
                                break
                            f.write(chunk)
                            done += len(chunk)
                            if total:
                                self.progress = done / total
                size = os.path.getsize(tmp)
                if total and size > total:
                    os.remove(tmp)
                    raise RuntimeError(f'下載的檔案比預期大（{size}／{total}），已刪除重新下載')
                if total and size < total:
                    raise ConnectionError(f'連線提早結束（{size / 1e6:.0f}／{total / 1e6:.0f} MB）')
                os.replace(tmp, path)
                return
            except (OSError, urllib.error.URLError, http.client.HTTPException, RuntimeError) as e:
                last = e
                if attempt + 1 >= tries:
                    break
                have = os.path.getsize(tmp) if os.path.exists(tmp) else 0
                wait = min(60, 5 * (attempt + 1))
                self.log(f'── 更新：下載中斷（{e}；已下載 {have / 1e6:.0f} MB），{wait} 秒後接著下載')
                time.sleep(wait)
        raise last

    @staticmethod
    def _sha256(path):
        h = hashlib.sha256()
        with open(path, 'rb') as f:
            for chunk in iter(lambda: f.read(1 << 20), b''):
                h.update(chunk)
        return h.hexdigest()

    def _extract(self, zpath, lite=False):
        """解壓到安裝資料夾旁的「<名稱>.new」。zip 裡只能有一個最上層資料夾，且要有 python\\pythonw.exe、tool\\app\\main.py 與啟動檔。
        lite：小的工具包（不含 python\\），解壓進已經放好 python\\ 的「.new」；結構不對丟 LiteUnusable（改下載完整版）。"""
        staged = self.root + '.new'
        bad = LiteUnusable if lite else RuntimeError
        if not lite and os.path.exists(staged):
            shutil.rmtree(staged)
        with zipfile.ZipFile(zpath) as z:
            names = z.namelist()
            tops = {n.split('/', 1)[0] for n in names}
            if len(tops) != 1:
                raise bad('更新檔結構不對（最上層不只一個資料夾）')
            top = tops.pop() + '/'
            need = {top + 'tool/app/main.py', top + LAUNCHER} | (set() if lite else {top + 'python/pythonw.exe'})
            if not need <= set(names):
                raise bad('更新檔結構不對（缺少必要檔案）')
            if lite and any(n.startswith(top + 'python/') for n in names):
                raise bad('工具包不應含 python 資料夾')
            if lite and not os.path.isfile(os.path.join(staged, 'python', 'pythonw.exe')):
                raise bad('執行環境沒有複製好')
            base = os.path.abspath(staged)
            for info in z.infolist():
                rel = info.filename[len(top):]
                if not rel:
                    continue
                dst = os.path.abspath(os.path.join(base, rel))
                if not dst.startswith(base + os.sep):
                    raise RuntimeError(f'更新檔含有不安全的路徑：{info.filename}')
                if info.is_dir():
                    os.makedirs(dst, exist_ok=True)
                    continue
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                with z.open(info) as src, open(dst, 'wb') as out:
                    shutil.copyfileobj(src, out, 1 << 20)
        return staged

    # ── 套用 ────────────────────────────────────────────
    def script(self, pid):
        root = self.root
        old = root + '.old'
        log = os.path.join(self.dir, 'update.log')
        return f'''# sywdatalab 統計工具自動更新：等舊版結束 → 換資料夾 → 啟動新版
$ErrorActionPreference = 'Stop'
$root = {_ps_quote(root)}
$new = {_ps_quote(self.staged)}
$old = {_ps_quote(old)}
$log = {_ps_quote(log)}
function L($m) {{ Add-Content -LiteralPath $log -Value ((Get-Date -Format 'yyyy-MM-dd HH:mm:ss') + ' ' + $m) -Encoding UTF8 }}
L "start, waiting for pid {pid}"
try {{ Wait-Process -Id {pid} -Timeout 900 -ErrorAction SilentlyContinue }} catch {{}}
Start-Sleep -Milliseconds 800
$ok = $false
for ($i = 0; $i -lt 30 -and -not $ok; $i++) {{
  try {{
    if (Test-Path -LiteralPath $old) {{ Remove-Item -LiteralPath $old -Recurse -Force }}
    Rename-Item -LiteralPath $root -NewName (Split-Path $old -Leaf)
    try {{ Rename-Item -LiteralPath $new -NewName (Split-Path $root -Leaf); $ok = $true }}
    catch {{ Rename-Item -LiteralPath $old -NewName (Split-Path $root -Leaf); throw }}
  }} catch {{ L ("rename failed: " + $_); Start-Sleep -Seconds 1 }}
}}
if ($ok) {{ L "swapped"; $dir = $root }} else {{ L "fallback: start from new folder"; $dir = $new }}
# 不另開瀏覽器：原本開著的主畫面會自動重新連線並重新載入（2026-12-03，以前會多開一個分頁、舊分頁像壞掉）
$exe = Join-Path $dir {_ps_quote(LAUNCHER_EXE)}
if (-not (Test-Path -LiteralPath $exe)) {{ $exe = Join-Path $dir {_ps_quote(LAUNCHER)} }}
Start-Process -FilePath $exe -ArgumentList '--no-browser' -WorkingDirectory $dir -WindowStyle Hidden
if ($ok) {{
  Start-Sleep -Seconds 5
  try {{ Remove-Item -LiteralPath $old -Recurse -Force; L "done" }} catch {{ L ("cleanup failed: " + $_) }}
}}
'''

    def apply(self, quit_app, pid=None):
        """寫腳本、在背景啟動它，然後結束工具（腳本等工具結束才換資料夾）。"""
        with self.lock:
            if self.state != 'ready':
                return False
            self.state = 'applying'
        ps1 = os.path.join(self.dir, 'apply.ps1')
        with open(ps1, 'w', encoding='utf-8-sig', newline='\r\n') as f:
            f.write(self.script(pid or os.getpid()))
        cmd = ['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-WindowStyle', 'Hidden', '-File', ps1]
        # CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW。不能加 DETACHED_PROCESS：PowerShell 沒有主控台時什麼都不做就結束（實測）
        flags = 0x00000200 | 0x08000000
        try:
            # 脫離工具所在的工作（Job）：有些啟動方式會在工具結束時把它的子行程一起關掉，腳本就來不及換資料夾
            subprocess.Popen(cmd, cwd=self.dir, creationflags=flags | 0x01000000, close_fds=True)   # CREATE_BREAKAWAY_FROM_JOB
        except OSError:
            subprocess.Popen(cmd, cwd=self.dir, creationflags=flags, close_fds=True)
        self.log(f'── 更新：套用新版 {self.version}，工具會自動重新啟動')
        quit_app()
        return True
