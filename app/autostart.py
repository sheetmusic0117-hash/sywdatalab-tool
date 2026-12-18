"""開機自動啟動（2026-12-19）：目前使用者的 Run 登錄機碼（HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run）。

- 值是「<安裝資料夾>\\聖遺物統計工具.exe --no-browser」：開機時在背景啟動，不打開主畫面。
- 每次啟動依設定重寫一次（安裝資料夾換了位置也會跟著更新）；關閉時刪掉這個值。
- 只在正式安裝（打包版、資料在 %LOCALAPPDATA%\\sywdatalab）時管理：從原始碼執行、或測試時用 STATS_DATA_DIR
  指到別的資料夾，都不碰登錄檔（available() 為 False），免得把測試用的資料夾設成開機啟動。
"""
import os
import sys

RUN_KEY = r'Software\Microsoft\Windows\CurrentVersion\Run'
NAME = 'sywdatalab'
LAUNCHER_EXE = '聖遺物統計工具.exe'


def install_root():
    """安裝資料夾（python\\pythonw.exe 的上一層）。"""
    return os.path.dirname(os.path.dirname(os.path.abspath(sys.executable)))


def default_data_dir():
    base = os.environ.get('LOCALAPPDATA')
    return os.path.join(base, 'sywdatalab') if base else None


def available(data_dir):
    """正式安裝才管理開機啟動：Windows、有啟動器、資料夾是預設的 %LOCALAPPDATA%\\sywdatalab。"""
    if sys.platform != 'win32':
        return False
    if not os.path.isfile(os.path.join(install_root(), LAUNCHER_EXE)):
        return False
    d = default_data_dir()
    return bool(d) and os.path.normcase(os.path.abspath(data_dir)) == os.path.normcase(os.path.abspath(d))


def command():
    return f'"{os.path.join(install_root(), LAUNCHER_EXE)}" --no-browser'


def current():
    """登錄檔裡現在的值；沒有回傳 None。"""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            return winreg.QueryValueEx(k, NAME)[0]
    except OSError:
        return None


def apply(on):
    """依設定寫入或刪除。回傳 None＝成功，否則是錯誤訊息。"""
    import winreg
    try:
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE | winreg.KEY_QUERY_VALUE) as k:
            if on:
                winreg.SetValueEx(k, NAME, 0, winreg.REG_SZ, command())
            else:
                try:
                    winreg.DeleteValue(k, NAME)
                except FileNotFoundError:
                    pass
        return None
    except OSError as e:
        return str(e)
