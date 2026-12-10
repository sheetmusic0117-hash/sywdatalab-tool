"""打包封閉測試版：解壓後雙擊就能用，不必安裝 Python。

用這台電腦已安裝的 Python（同版本）組出可攜版：複製 Python 執行環境，加上工具實際用到的套件，不從網路下載任何東西。
執行：python tools/build_dist.py [輸出資料夾，預設 dist]
輸出：dist/sywdatalab-tool-<版本>.zip（完整版）
      dist/sywdatalab-tool-<版本>-lite.zip（只有 tool\\ 與啟動檔、說明，給執行環境沒變的自動更新用，幾 MB）
      dist/sywdatalab-tool-<版本>.release.txt（伺服器要設的環境變數：兩個 zip 的 SHA-256 與執行環境指紋）

包內路徑全部用英數（bat 依系統字碼頁讀取，大陸是 GBK、這台是 Big5；舊版 Windows 解壓也不一定認得 UTF-8 檔名）。
資料放在 %LOCALAPPDATA%\\sywdatalab（換新版不會丟資料）。
"""
import glob
import hashlib
import importlib.metadata as md
import os
import re
import shutil
import subprocess
import sys
import zipfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
# 工具要用的兩個伺服器共用檔：開發時在 伺服器/，公開版在 server/
SERVER = next((os.path.join(ROOT, d) for d in ('伺服器', 'server') if os.path.isdir(os.path.join(ROOT, d))), os.path.join(ROOT, '伺服器'))
sys.path.insert(0, os.path.join(ROOT, 'app'))
from uploader import TOOL_VERSION  # noqa: E402
from updater import runtime_hash  # noqa: E402

# 工具直接用到的套件；依賴會自動跟著加進來
ROOTS = ['rapidocr-onnxruntime', 'onnxruntime', 'opencv-python', 'numpy', 'pystray', 'pillow', 'cryptography',
         'pywin32', 'dxcam']
SKIP_LIB = {'site-packages', 'test', 'idlelib', 'ensurepip', 'lib2to3', 'turtledemo', '__pycache__'}

EXE_NAME = '聖遺物統計工具.exe'     # 啟動器（tools/launcher.cs，2026-12-09 起）；bat 留著給舊版的自動更新與舊捷徑用

LAUNCHER = r'''@echo off
rem sywdatalab stats tool launcher (ASCII only: cmd reads .bat in the system code page)
set "STATS_DATA_DIR=%LOCALAPPDATA%\sywdatalab"
start "" "%~dp0python\pythonw.exe" -E -s "%~dp0tool\app\main.py" %*
'''

DIAG_BAT = r'''@echo off
rem sywdatalab capture diagnosis (ASCII only)
"%~dp0python\python.exe" -E -s "%~dp0tool\capture_diag.py"
'''

README = '''聖遺物統計工具 {ver}（封閉測試版）

使用方式
1. 把整個資料夾解壓縮到任意位置（路徑可以有中文）。
2. 雙擊「聖遺物統計工具.exe」（舊的「啟動統計工具.bat」也還能用）。工具會在背景執行，並自動打開主畫面（瀏覽器 http://127.0.0.1:8770/）。
   想放在桌面：在 exe 上按右鍵「顯示其他選項 > 傳送到 > 桌面（建立捷徑）」。
   第一次執行時 Windows 可能顯示「Windows 已保護您的電腦」：按「其他資訊」→「仍要執行」。
3. 開啟原神（簡體或繁體中文介面，工具會自動判斷；也可以在主畫面「運作」指定），正常遊玩：刷秘境、強化、重塑時工具會自動記錄。

要結束工具：主畫面「運作」分頁按「結束工具」，或在右下角系統匣的圖示按右鍵選「結束」。

資料存在哪裡
- 所有紀錄存在 %LOCALAPPDATA%\\sywdatalab（在檔案總管網址列輸入這串就能打開）。
- 自動更新：註冊後，有新版本時工具會自動下載，原神沒在執行時自動換成新版並重新啟動（也可以在主畫面頂端按「立即更新」）。
  資料夾位置不變，紀錄不會不見。

上傳與隱私
- 沒有註冊、也沒有開啟上傳時，工具不會連網。
- 註冊與開啟上傳都在主畫面「運作」分頁的「上傳」區塊；開啟前可以按「預覽將上傳的資料」。
- 隱私政策：https://sywdatalab.com/privacy/

測試說明與回報問題：https://sywdatalab.com/beta/
'''


def make_icon(path):
    """啟動器圖示：深色圓角方塊上一顆金色四角星（和重塑頁的選取記號同一個形狀）。"""
    from PIL import Image, ImageDraw
    big = 256
    img = Image.new('RGBA', (big, big), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((8, 8, big - 8, big - 8), radius=52, fill='#2b2937')
    c, r, w = big / 2, 92, 24
    d.polygon([(c, c - r), (c + w, c - w), (c + r, c), (c + w, c + w), (c, c + r), (c - w, c + w), (c - r, c), (c - w, c - w)],
              fill='#f0b04a')
    img.save(path, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])


def build_launcher(out):
    """用 Windows 內建的 C# 編譯器把 tools/launcher.cs 編成啟動器 exe。"""
    win = os.environ.get('WINDIR', r'C:\Windows')
    csc = next((p for p in (os.path.join(win, 'Microsoft.NET', fw, 'v4.0.30319', 'csc.exe')
                            for fw in ('Framework64', 'Framework')) if os.path.isfile(p)), None)
    if not csc:
        sys.exit('找不到 .NET Framework 4 的 csc.exe，無法編譯啟動器')
    ico = os.path.join(os.path.dirname(out), 'launcher.ico')
    make_icon(ico)
    exe = os.path.join(out, EXE_NAME)
    r = subprocess.run([csc, '/nologo', '/target:winexe', '/optimize+', '/codepage:65001', f'/win32icon:{ico}',
                        f'/out:{exe}', '/r:System.Windows.Forms.dll', os.path.join(ROOT, 'tools', 'launcher.cs')],
                       capture_output=True, text=True, encoding='mbcs', errors='replace')
    if r.returncode or not os.path.isfile(exe):
        sys.exit('啟動器編譯失敗：\n' + r.stdout + r.stderr)
    os.remove(ico)
    print(f'  啟動器：{EXE_NAME}（{os.path.getsize(exe) / 1e3:.0f} KB）')


def deps_closure(roots):
    """從要用的套件出發，加上它們（在這台電腦上實際安裝了的）依賴。"""
    seen, todo = set(), list(roots)
    while todo:
        name = todo.pop()
        try:
            d = md.distribution(name)
        except md.PackageNotFoundError:
            print('  （略過，沒安裝）', name)
            continue
        key = d.metadata['Name'].lower().replace('_', '-')
        if key in seen:
            continue
        seen.add(key)
        for req in d.requires or []:
            if 'extra ==' in req:
                continue
            if ';' in req and ('sys_platform != "win32"' in req or "platform_system != 'Windows'" in req
                               or 'platform_system == "Darwin"' in req or 'sys_platform == "darwin"' in req
                               or 'sys_platform == "linux"' in req or 'platform_system == "Linux"' in req):
                continue
            todo.append(re.split(r'[\s;<>=!~\[(]', req, 1)[0])
    return sorted(seen)


def copy_dist(name, site):
    d = md.distribution(name)
    n = 0
    for f in d.files or []:
        src = d.locate_file(f)
        rel = str(f)
        if rel.startswith('..') or '__pycache__' in rel or not os.path.isfile(src):
            continue
        dst = os.path.join(site, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(src, dst)
        n += 1
    return n


def main():
    base = sys.base_prefix
    dist = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(ROOT, 'dist')   # 測試時可另指資料夾
    out = os.path.join(dist, f'sywdatalab-tool-{TOOL_VERSION}')
    if os.path.exists(out):
        shutil.rmtree(out)
    py = os.path.join(out, 'python')
    os.makedirs(py)
    print('Python 執行環境：', base)
    for f in os.listdir(base):
        p = os.path.join(base, f)
        if os.path.isfile(p) and (f.lower().endswith(('.exe', '.dll')) or f == 'LICENSE.txt'):
            shutil.copy2(p, py)
    shutil.copytree(os.path.join(base, 'DLLs'), os.path.join(py, 'DLLs'))
    if os.path.isdir(os.path.join(base, 'tcl')):            # 狀態視窗（tkinter）要用
        shutil.copytree(os.path.join(base, 'tcl'), os.path.join(py, 'tcl'),
                        ignore=shutil.ignore_patterns('*demo*', '__pycache__'))
    shutil.copytree(os.path.join(base, 'Lib'), os.path.join(py, 'Lib'),
                    ignore=lambda d, names: [n for n in names if n in SKIP_LIB])
    site = os.path.join(py, 'Lib', 'site-packages')
    os.makedirs(site)
    dists = deps_closure(ROOTS)
    print('套件：', ', '.join(dists))
    total = sum(copy_dist(n, site) for n in dists)
    print(f'  共 {total} 個檔案')
    # 語言包自己指定的辨識模型（目前沒有：簡繁都用內建模型；proto/lang/models/，tools/fetch_models.py 下載）放進執行環境的 RapidOCR models 資料夾：
    # 屬於執行環境，換版時沒變就不用重新下載（小工具包不含），只有模型變了才要下載完整版
    sys.path.insert(0, os.path.join(ROOT, 'proto'))
    import lang
    mdir = os.path.join(site, 'rapidocr_onnxruntime', 'models')
    for code, p in lang.PACKS.items():
        name = p.ocr_cfg.get('rec_model')
        if not name:
            continue
        src = os.path.join(lang.MODEL_DIR, name)
        if not os.path.isfile(src):
            sys.exit(f'缺少 {code} 的辨識模型 {name}：先執行 python tools/fetch_models.py')
        shutil.copy2(src, mdir)
        print(f'  辨識模型 {code}：{name}（{os.path.getsize(src) / 1e6:.1f} MB）')

    tool = os.path.join(out, 'tool')
    ign = shutil.ignore_patterns('__pycache__', '*.pyc')
    shutil.copytree(os.path.join(ROOT, 'app'), os.path.join(tool, 'app'), ignore=ign)
    shutil.copytree(os.path.join(ROOT, 'proto'), os.path.join(tool, 'proto'),
                    ignore=shutil.ignore_patterns('__pycache__', '*.pyc', 'models'))   # 模型已放進執行環境
    os.makedirs(os.path.join(tool, 'server', 'app'))
    shutil.copy2(os.path.join(SERVER, 'client_lib.py'), os.path.join(tool, 'server'))
    shutil.copy2(os.path.join(SERVER, 'app', 'rules.py'), os.path.join(tool, 'server', 'app'))

    with open(os.path.join(out, '啟動統計工具.bat'), 'w', encoding='ascii', newline='\r\n') as f:
        f.write(LAUNCHER)
    build_launcher(out)
    # 擷取診斷（2026-12-03）：比較工具擷取與傳統截圖的亮度、讀出螢幕 HDR 設定（畫面偏暗時請使用者跑）
    shutil.copy2(os.path.join(ROOT, 'tools', 'capture_diag.py'), os.path.join(tool, 'capture_diag.py'))
    with open(os.path.join(out, '擷取診斷.bat'), 'w', encoding='ascii', newline='\r\n') as f:
        f.write(DIAG_BAT)
    with open(os.path.join(out, '使用說明.txt'), 'w', encoding='utf-8-sig', newline='\r\n') as f:
        f.write(README.format(ver=TOOL_VERSION))

    zpath, lpath = out + '.zip', out + '-lite.zip'
    top = os.path.basename(out)
    for path, lite in ((zpath, False), (lpath, True)):
        if os.path.exists(path):
            os.remove(path)
        with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            for d, dirs, files in os.walk(out):
                if lite and d == out:
                    dirs[:] = [x for x in dirs if x != 'python']     # 工具包不含執行環境
                for f in files:
                    p = os.path.join(d, f)
                    z.write(p, os.path.join(top, os.path.relpath(p, out)))
    size = lambda p: sum(os.path.getsize(os.path.join(d, f)) for d, _, fs in os.walk(p) for f in fs)
    print(f'完成：{out}（{size(out) / 1e6:.0f} MB）→ {zpath}（{os.path.getsize(zpath) / 1e6:.0f} MB）、'
          f'{lpath}（{os.path.getsize(lpath) / 1e6:.1f} MB）')

    # 伺服器 /etc/sywdatalab/env 要設的值（發布步驟見 伺服器/README.md）
    rt = runtime_hash(py)
    url = 'https://sywdatalab.com/download/'
    env = (f'TOOL_LATEST={TOOL_VERSION}\n'
           f'TOOL_ZIP={url}{os.path.basename(zpath)}\nTOOL_SHA256={sha256(zpath)}\n'
           f'TOOL_LITE_ZIP={url}{os.path.basename(lpath)}\nTOOL_LITE_SHA256={sha256(lpath)}\n'
           f'TOOL_RUNTIME={rt}\n')
    with open(out + '.release.txt', 'w', encoding='utf-8', newline='\n') as f:
        f.write(env)
    print(env, end='')
    prev = sorted(glob.glob(os.path.join(dist, 'sywdatalab-tool-*.release.txt')))
    for p in prev:
        if p != out + '.release.txt':
            with open(p, encoding='utf-8') as f:
                old = dict(line.strip().split('=', 1) for line in f if '=' in line)
            print(f'  執行環境和 {old.get("TOOL_LATEST")} {"相同" if old.get("TOOL_RUNTIME") == rt else "不同"}')


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


if __name__ == '__main__':
    main()
