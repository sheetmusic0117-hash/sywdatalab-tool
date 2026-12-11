"""上傳（計畫書 6.2、6.2.1、6.6；格式與 API 見 ../伺服器/規格.md）。

- 裝置金鑰：Ed25519。私鑰用 Windows DPAPI 加密後存在 本地資料/裝置.json，
  只有這台電腦的這個 Windows 帳號解得開，檔案被複製走也不能用。
- 上傳開關依 UID 設定。開啟後上傳這個 UID 的「全部」紀錄（含開啟前的歷史、可疑、推算、不完整），
  背景每 10 分鐘一次，也可以按「立即上傳」。要不要計入統計（採納）由伺服器依規則判斷，規則不變：
  只算上傳期間內、狀態正常的紀錄；週中關閉要到那一週結束才生效；關閉期間的紀錄不上傳。
- 每個上傳週結束後送一份「這一週有哪些紀錄」的清單（正式規則要求清單上的紀錄全部收到，那一週才算數）。
- 沒有註冊、沒有開啟任何 UID 的上傳時，完全不連線。
"""
import base64
import email.utils
import ctypes
import hashlib
import hmac
import importlib.util
import json
import os
import sqlite3
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from ctypes import wintypes
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
# 開發時在 ../伺服器；打包版改名 ../server（包內路徑全用英數，避免各地 Windows 編碼不同解壓出亂碼）
SERVER_DIR = next((p for p in (os.path.abspath(os.path.join(HERE, '..', d)) for d in ('伺服器', 'server')) if os.path.isdir(p)),
                  os.path.abspath(os.path.join(HERE, '..', '伺服器')))
sys.path.insert(0, SERVER_DIR)
from client_lib import DeviceKey, canonical  # noqa: E402
import reports_local  # noqa: E402
import obs  # noqa: E402


def _load_rules():
    """和伺服器用同一份檢查規則（伺服器/app/rules.py），送出前先擋掉格式不合的紀錄。"""
    spec = importlib.util.spec_from_file_location('server_rules', os.path.join(SERVER_DIR, 'app', 'rules.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


rules = _load_rules()

TOOL_VERSION = '0.6.10'
DEFAULT_SERVER = 'https://api.sywdatalab.com'
WEEK = timedelta(days=7)
PERIOD_DAYS = 1           # 上傳期間的單位：每天（0.5.4 起；之前是每週）
SEAL_DELAY = timedelta(minutes=10)     # 週結束後等一下再封存，讓背景讀字把最後的紀錄寫完
SYNC_EVERY = 10 * 60
UPDATE_EVERY = 3600       # 每小時查一次新版本（只是一個 GET，沒註冊時不查）
BATCH = 300
CLOCK_TOLERANCE = 600        # 電腦時鐘和伺服器差超過 10 分鐘，那段期間的紀錄時間就不可靠

SCHEMA = '''
CREATE TABLE IF NOT EXISTS upload_cycles (
  cycle_id TEXT PRIMARY KEY, uid TEXT, start TEXT, stop_at TEXT, uid_mode TEXT);
CREATE TABLE IF NOT EXISTS clock_checks (checked_at TEXT, offset_s REAL, max_rid INTEGER);
CREATE TABLE IF NOT EXISTS upload_sent (rid INTEGER PRIMARY KEY, sent_at TEXT);
CREATE TABLE IF NOT EXISTS upload_drops (batch TEXT PRIMARY KEY, sent_at TEXT);
CREATE TABLE IF NOT EXISTS upload_shots (rid INTEGER PRIMARY KEY, n INTEGER, sent_at TEXT);
CREATE TABLE IF NOT EXISTS upload_weeks (
  cycle_id TEXT, seq INTEGER, uid TEXT, content TEXT, n_records INTEGER, sealed_at TEXT,
  sent_at TEXT, server_week INTEGER, error TEXT, PRIMARY KEY (cycle_id, seq));
'''


# ── Windows DPAPI ────────────────────────────────────────
class _Blob(ctypes.Structure):
    _fields_ = [('cbData', wintypes.DWORD), ('pbData', ctypes.POINTER(ctypes.c_char))]


def _dpapi(data: bytes, protect: bool) -> bytes:
    buf = ctypes.create_string_buffer(data, len(data))
    src, out = _Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), _Blob()
    fn = ctypes.windll.crypt32.CryptProtectData if protect else ctypes.windll.crypt32.CryptUnprotectData
    if not fn(ctypes.byref(src), None, None, None, None, 0x1, ctypes.byref(out)):   # 0x1：不跳出任何提示
        raise OSError('DPAPI 失敗')
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(out.pbData)


# ── 時間 ────────────────────────────────────────────────
def utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def iso(d):
    return d.strftime('%Y-%m-%dT%H:%M:%SZ')


def parse_iso(s):
    return datetime.strptime(s, '%Y-%m-%dT%H:%M:%SZ')


def local_to_utc(d):
    """本地資料庫存的是本地時間（無時區），換成 UTC。"""
    return d.astimezone(timezone.utc).replace(tzinfo=None)


record_time = obs.record_time        # 舊名稱（其他地方還在用）


class Uploader:
    def __init__(self, db_path, data_dir, settings, save_settings, log=print, now=utcnow):
        self.db_path, self.settings, self.save_settings, self.log, self.now = db_path, settings, save_settings, log, now
        self.key_path = os.path.join(data_dir, '裝置.json')
        self.shot_root = os.path.join(data_dir, '截圖')
        self.lock = threading.RLock()
        self.recovery = None          # 剛產生、還沒確認存好的恢復碼（只放記憶體，不存檔）
        self.last_error, self.last_sync, self.busy = None, None, False
        self.update, self._update_checked = None, 0       # 有新版本時：{'latest', 'download'}
        self.key, self.account = None, None
        self._wake = threading.Event()
        self._force = False           # 「立即上傳」：這一輪不等上傳日結束，全部送出
        with self._db() as db:
            db.executescript(SCHEMA)
            # 舊資料庫可能還沒有解析度欄位（Writer 第一次偵測到原神時才會加）
            if 'res' not in {r[1] for r in db.execute('PRAGMA table_info(sources)')}:
                db.execute('ALTER TABLE sources ADD COLUMN res TEXT')
            self._migrate_daily(db)
        self._load_key()

    def _migrate_daily(self, db):
        """0.5.4：上傳單位從每週改成每天。舊的每週期間如果還在上傳：工具這邊停在現在、接一段新的每日期間；
        伺服器會把舊期間照原本的承諾延到那一週結束，兩段重疊，連續上傳天數不會中斷。"""
        if 'period_days' not in {r[1] for r in db.execute('PRAGMA table_info(upload_cycles)')}:
            db.execute('ALTER TABLE upload_cycles ADD COLUMN period_days INTEGER')
        now = self.now()
        for cid, uid, start, stop, mode in db.execute(
                'SELECT cycle_id, uid, start, stop_at, uid_mode FROM upload_cycles WHERE period_days IS NULL').fetchall():
            db.execute('UPDATE upload_cycles SET period_days=7 WHERE cycle_id=?', (cid,))
            if stop is None:
                db.execute('UPDATE upload_cycles SET stop_at=? WHERE cycle_id=?', (iso(now), cid))
                db.execute('INSERT INTO upload_cycles (cycle_id, uid, start, stop_at, uid_mode, period_days) VALUES (?,?,?,?,?,?)',
                           (uuid.uuid4().hex, uid, iso(now), None, mode, PERIOD_DAYS))
                self.log(f'── 上傳：UID {uid} 改成每天上傳（原本的每週期間照常跑到這一週結束）')

    @property
    def server(self):
        return (self.settings.get('server') or DEFAULT_SERVER).rstrip('/')

    def _db(self):
        return sqlite3.connect(self.db_path, timeout=30)

    # ── 裝置金鑰 ─────────────────────────────────────────
    def _load_key(self):
        try:
            with open(self.key_path, encoding='utf-8') as f:
                d = json.load(f)
            self.key = DeviceKey(_dpapi(base64.b64decode(d['key']), False))
            self.account = d.get('account')
        except FileNotFoundError:
            # 第一次啟動就產生裝置金鑰（只存在本機、不連網）：註冊前的紀錄也要能在記錄當下簽章；註冊時再把公鑰送到伺服器
            try:
                self.key = DeviceKey()
                self._save_key()
            except Exception as e:
                self.key, self.last_error = None, f'無法建立裝置金鑰：{e!r}'
        except Exception as e:
            self.last_error = f'讀不到裝置金鑰：{e!r}'

    def _save_key(self):
        os.makedirs(os.path.dirname(self.key_path), exist_ok=True)
        d = {'device': self.key.device, 'account': self.account, 'server': self.server,
             'key': base64.b64encode(_dpapi(self.key.private_bytes(), True)).decode(),
             'note': '私鑰已用 Windows DPAPI 加密，只有這台電腦的這個 Windows 帳號能使用。'}
        tmp = self.key_path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(d, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.key_path)

    def sign_record(self, kind, at_hour, lf, lt, note, payload):
        """記錄當下對觀察到的內容簽章（writer 寫入前呼叫）。伺服器用同一個 rules.observation 重建內容驗證。"""
        if self.key is None:
            return None
        core, _ = obs.content(kind, at_hour, lf, lt, note, payload)
        return self.key.sign_bytes(rules.observation(core))

    def _period_missing(self, db, uid, now):
        """目前這個 7 天結算期（伺服器 adopt.py 第 7 條，2026-12-10 起；原本按月）的掉落件數與沒點開的件數。
        結算期從連續開啟上傳的起點（上傳期間首尾空隙不超過 30 分鐘算連續）每 7 天一期。沒開上傳時回傳 None。"""
        spans = sorted((parse_iso(st), parse_iso(sp) if sp else None) for _, st, sp, _, _ in self._cycles(db, uid))
        segs = []
        for a, b in spans:
            end = b or now
            if segs and a <= segs[-1][1] + timedelta(minutes=30):
                segs[-1] = (segs[-1][0], max(segs[-1][1], end), segs[-1][2] or b is None or b > now)
            else:
                segs.append((a, end, b is None or b > now))
        live = [x for x in segs if x[2] and x[0] <= now]
        if not live:
            return None
        a = live[-1][0]
        k = int((now - a) / timedelta(days=7))
        ps, pe = a + timedelta(days=7) * k, a + timedelta(days=7) * (k + 1)
        try:
            rows = db.execute('SELECT n, seen, utc FROM drops WHERE uid=? AND utc >= ?',
                              (uid, ps.strftime('%Y-%m-%dT%H:%M:%SZ'))).fetchall()
        except sqlite3.OperationalError:
            return None
        rows = [(n, seen) for n, seen, utc in rows if parse_iso(utc) < pe]
        total = sum(n for n, _ in rows)
        miss = sum(max(0, n - (seen or 0)) for n, seen in rows)
        return {'start': f'{local(ps):%Y-%m-%d %H:%M}', 'end': f'{local(pe):%Y-%m-%d %H:%M}', 'first': k == 0,
                'drops': total, 'missing': miss, 'over': bool(total) and miss / total > rules.MISS_RATIO}

    def sign_drop(self, d):
        """掉落摘要記錄當下簽章（writer 寫入前呼叫）。"""
        if self.key is None:
            return None
        return self.key.sign_bytes(rules.drop_observation(d))

    def _pending_drops(self, db, uid, now):
        """這個 UID 還沒上傳的掉落摘要（跟紀錄一樣：最後一段上傳期間結束之後的不上傳）。"""
        cycles = self._cycles(db, uid)
        if not cycles:
            return []
        active = any(stop is None or parse_iso(stop) > now for _, _, stop, _, _ in cycles)
        last_stop = max((parse_iso(stop) for _, _, stop, _, _ in cycles if stop), default=None)
        try:
            rows = db.execute('SELECT batch, source, n, open, utc, osig FROM drops WHERE uid=? '
                              'AND batch NOT IN (SELECT batch FROM upload_drops) ORDER BY utc', (uid,)).fetchall()
        except sqlite3.OperationalError:          # 還沒有 drops 表（工具還沒偵測過原神）
            return []
        cut = self._hold_from(db, uid, now)
        out = []
        for batch, source, n, op, utc, osig in rows:
            if not (active or (last_stop and parse_iso(utc) < last_stop)):
                continue
            if cut is not None and parse_iso(utc) >= cut:
                continue
            d = {'batch': batch, 'source': source, 'n': n, 'open': bool(op), 'hour': utc[:13] + 'Z'}
            if osig:
                d['osig'] = osig
            out.append(d)
        return out[:500]

    def _art_alias(self, artifact_id):
        """聖遺物代號：同一台裝置上同一件不變，但看不出本地資料庫的編號。"""
        if self.key is None:                 # 還沒註冊（只是預覽）
            return '（註冊後產生）'
        k = hashlib.sha256(b'art-alias' + self.key.private_bytes()).digest()
        return hmac.new(k, str(artifact_id).encode(), hashlib.sha256).hexdigest()[:16]

    # ── HTTP ────────────────────────────────────────────
    def _http(self, path, body=None, sign=False):
        if sign:
            body = self.key.sign(body or {}, now=self.now().replace(tzinfo=timezone.utc))
        data = None if body is None else json.dumps(body, ensure_ascii=False).encode('utf-8')
        req = urllib.request.Request(self.server + path, data=data, method='GET' if body is None else 'POST',
                                     headers={'Content-Type': 'application/json', 'User-Agent': f'sywdatalab-tool/{TOOL_VERSION}'})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status, json.loads(r.read() or b'{}')
        except urllib.error.HTTPError as e:
            try:
                return e.code, json.loads(e.read() or b'{}')
            except Exception:
                return e.code, {'error': 'http_error'}

    @staticmethod
    def _explain(code, body):
        err = body.get('error', '')
        if err == 'stale':
            return '電腦時間和伺服器差太多，請校正 Windows 時間（設定 → 時間與語言 → 立即同步）'
        return f'{code} {err} {body.get("detail", "")}'.strip()

    # ── 註冊、恢復碼、網站登入 ─────────────────────────────
    def register(self):
        with self.lock:
            if self.account:
                return {'ok': True}
            code, cfg = self._http('/api/v1/config')
            if code != 200:
                raise RuntimeError('連不上伺服器：' + self._explain(code, cfg))
            key = self.key or DeviceKey()
            self.log(f'── 上傳：註冊裝置（計算量證明 {cfg["pow_bits"]} 位元，約需數秒）…')
            pow_ = key.proof_of_work(int(cfg['pow_bits']))
            self.key = key
            code, out = self._http('/api/v1/register', {'pow': pow_, 'recovery': False}, sign=True)   # 恢復碼預設不產生
            if code != 200:
                raise RuntimeError('註冊失敗：' + self._explain(code, out))
            self.account, self.recovery = out['account'], out.get('recovery_code')
            self.settings['recovery_made'] = bool(self.recovery)   # 舊伺服器還是會給恢復碼
            self.save_settings(self.settings)
            self._save_key()
            self.log('── 上傳：裝置已註冊' + ('，請把畫面上的恢復碼存好' if self.recovery else ''))
            self._update_checked = 0
            self._wake.set()           # 馬上檢查新版本、開始上傳（不用等下一輪）
        self.auto_enable()
        return {'ok': True}

    def rotate_recovery(self):
        with self.lock:
            code, out = self._http('/api/v1/recovery/rotate', {}, sign=True)
            if code != 200:
                raise RuntimeError(self._explain(code, out))
            self.recovery = out['recovery_code']
            made = self.settings.get('recovery_made', True)
            self.settings['recovery_made'] = True
            self.save_settings(self.settings)
            self.log('── 上傳：' + ('已產生新的恢復碼（舊的作廢）' if made else '已產生恢復碼'))
            return {'ok': True}

    def ack_recovery(self):
        self.recovery = None
        return {'ok': True}

    def approve_login(self, code_text):
        if not self.account:
            raise RuntimeError('這台裝置還沒註冊')
        code, out = self._http('/api/v1/login/approve', {'code': code_text}, sign=True)
        if code != 200:
            raise RuntimeError('短碼錯誤或已過期' if code == 404 else self._explain(code, out))
        self.log('── 上傳：已確認網站登入')
        return {'ok': True}

    # ── 上傳期間（每天一份清單；舊的期間是每週）──────────────────
    def _cycles(self, db, uid):
        """[(cycle_id, start, stop_at, uid_mode, 期間天數)]"""
        return [(c, s, st, m, p or 7) for c, s, st, m, p in db.execute(
            'SELECT cycle_id, start, stop_at, uid_mode, period_days FROM upload_cycles WHERE uid=? ORDER BY start', (uid,)).fetchall()]

    def _active(self, db, uid, now):
        for cid, start, stop, mode, pdays in reversed(self._cycles(db, uid)):
            if stop is None or parse_iso(stop) > now:
                return cid, parse_iso(start), parse_iso(stop) if stop else None, mode, pdays
        return None

    @staticmethod
    def _week_of(start, t, pdays=7):
        """t 落在第幾個上傳日（週），以及那一段的起訖。"""
        p = timedelta(days=pdays)
        seq = int((t - start) / p) + 1
        ws = start + p * (seq - 1)
        return seq, ws, ws + p

    def send_uid_pref(self, uid):
        """還沒開始上傳時，「是否上傳 UID」的選擇（預設上傳；不論上傳與否，UID 都不會公開）。"""
        return bool((self.settings.get('send_uid') or {}).get(uid, self.settings.get('send_uid_default', True)))

    def set_send_uid(self, uid, send):
        """開啟上傳時就決定、整段上傳期間不變（同一段期間換來換去，伺服器會把它當成兩個 UID）。"""
        with self.lock, self._db() as db:
            if self._active(db, uid, self.now()):
                raise RuntimeError('上傳期間不能更改；要更改請先關閉上傳，等當天結束後再重新開啟')
        self.settings.setdefault('send_uid', {})[uid] = bool(send)
        self.save_settings(self.settings)
        return {'ok': True}

    def _uid_alias(self, uid):
        """不上傳 UID 時送的代號：用這台裝置的私鑰算 HMAC，伺服器沒有私鑰，無法反推回 UID
        （單純雜湊不行：UID 只有約十億種，暴力列舉就能還原）。"""
        k = hashlib.sha256(b'uid-alias' + self.key.private_bytes()).digest()
        return 'a:' + hmac.new(k, uid.encode(), hashlib.sha256).hexdigest()[:16]

    def set_upload(self, uid, on):
        """開啟：沒有進行中的期間就從現在起算（是否上傳 UID 用目前的選擇）；
        有進行中的期間（例如關閉了、還沒生效）就取消關閉。
        關閉：要到當天（上傳日）結束才生效（6.2），當天剩下的紀錄照樣上傳。"""
        if on and not self.account:
            raise RuntimeError('請先註冊裝置')
        now = self.now()
        with self.lock, self._db() as db:
            act = self._active(db, uid, now)
            if on:
                if act:
                    db.execute('UPDATE upload_cycles SET stop_at=NULL WHERE cycle_id=?', (act[0],))
                    self.log(f'── 上傳：UID {uid} 繼續上傳')
                else:
                    mode = 'raw' if self.send_uid_pref(uid) else 'alias'
                    db.execute('INSERT INTO upload_cycles (cycle_id, uid, start, stop_at, uid_mode, period_days) VALUES (?,?,?,?,?,?)',
                               (uuid.uuid4().hex, uid, iso(now), None, mode, PERIOD_DAYS))
                    self.log(f'── 上傳：UID {uid} 開啟上傳（{"上傳 UID" if mode == "raw" else "不上傳 UID，改送代號"}），'
                             f'每天一份清單，從 {local(now):%Y-%m-%d %H:%M} 起算；連續上傳滿 7 天之後的紀錄才計入統計')
            elif act and act[2] is None:
                _, _, we = self._week_of(act[1], now, act[4])
                db.execute('UPDATE upload_cycles SET stop_at=? WHERE cycle_id=?', (iso(we), act[0]))
                self.log(f'── 上傳：UID {uid} 關閉上傳，當天結束（{local(we):%m-%d %H:%M}）才生效')
        self._wake.set()
        return {'ok': True}

    def removal_block(self, uid):
        """本地移除 UID 前的檢查（2026-12-10）：上傳中（含已關閉、還沒生效）或還有沒送出的每日清單時不能移除，
        否則伺服器那邊的每日清單會斷掉。回傳原因，可以移除時回傳 None。沒註冊時什麼都不會上傳，一律可以移除。"""
        if not self.account:
            return None
        with self.lock, self._db() as db:
            if self._active(db, uid, self.now()):
                return '這個 UID 正在上傳，不能移除。請先按「關閉上傳」，等關閉生效（當天結束）後再移除。'
            if db.execute('SELECT 1 FROM upload_weeks WHERE uid=? AND sent_at IS NULL', (uid,)).fetchone():
                return '這個 UID 還有沒送出的每日清單，等工具連上伺服器送出後再移除。'
        return None

    def auto_enable(self):
        """上傳預設開啟：已註冊時，從來沒開過上傳的 UID（包括之後才讀到的新 UID）自動開啟。
        使用者關閉過的 UID 有上傳期間紀錄，不會被自動重新開啟。"""
        if not self.account or self.settings.get('auto_upload') is False:     # 第一次設定時選了不自動上傳
            return []
        with self._db() as db:
            known = [r[0] for r in db.execute('SELECT uid FROM uids').fetchall() if r[0]]
            todo = [u for u in known if not self._cycles(db, u)]
        for uid in todo:
            self.set_upload(uid, True)
        return todo

    # ── 上傳內容 ────────────────────────────────────────
    # 全部紀錄都上傳（含開啟前的歷史、可疑、推算、不完整、查看），要不要計入統計由伺服器依採納規則判斷。
    # 上傳期間結束（關閉生效）之後的紀錄不再上傳。

    RECORD_SQL = '''
        SELECT r.id, r.kind, r.at_hour, r.level_from, r.level_to, r.status, r.uploadable, r.note, r.payload,
               a.id, a.slot, a.main_id, a.set_id, a.init_subs, a.elixir, s.res
        FROM records r LEFT JOIN artifacts a ON a.id = r.artifact_id LEFT JOIN sources s ON s.id = r.source_id
        WHERE r.uid = ? {extra} ORDER BY r.id'''

    def _record(self, row):
        """本地紀錄 → 上傳格式（照實上傳，不在這裡擋；格式不完整的伺服器也收，只是不採納）。回傳 (record, 時間, 解析度)。"""
        (rid, kind, at_hour, lf, lt, status, uploadable, note, payload,
         aid, slot, main, set_id, init, elixir, res) = row
        p = json.loads(payload) if payload else {}
        core, t = obs.content(kind, at_hour, lf, lt, note, p)
        r = {'rid': str(rid), 'order': int(rid),
             'art': self._art_alias(aid) if aid else None,
             'item': {'set': set_id, 'slot': slot, 'main': main, 'rarity': 5, 'init_subs': init, 'elixir': bool(elixir)},
             'status': status if status in ('ok', 'inferred', 'suspicious', 'incomplete') else 'incomplete',
             'uploadable': bool(uploadable), **core}
        if p.get('osig'):
            r['osig'] = p['osig']            # 記錄當下的簽章（防止本地資料庫被改過）
        if isinstance(p.get('raw'), list):
            r['raw'] = p['raw']              # 詳情卡辨識出的原始文字
        return r, t, res or self.settings.get('res') or 'unknown'

    def _client(self, res):
        return {'tool': TOOL_VERSION, 'lang': self.settings.get('game_lang', 'zh-Hans'), 'res': res}

    def _uid_payload(self, uid, mode):
        send = mode == 'raw'
        if send:
            return {'uid': uid, 'uid_mode': 'raw'}
        # 不上傳 UID 時另外送伺服器代碼（只有幾種），伺服器才知道「日」要用哪個時區切
        return {'uid': self._uid_alias(uid), 'uid_mode': 'alias', 'region': rules.region_of(uid)}

    # ── 電腦時鐘檢查 ─────────────────────────────────────
    # 每次同步前和伺服器對一次時間，記下當時最新的紀錄編號。一筆紀錄落在兩次檢查之間：
    # 前後任一次差超過 10 分鐘，或兩次之間時鐘被調了超過 10 分鐘，這筆的時間就不可靠（clock: bad），
    # 伺服器照收、照算其他統計，只是不進以日為單位的統計。
    def clock_check(self):
        req = urllib.request.Request(self.server + '/api/v1/config', headers={'User-Agent': f'sywdatalab-tool/{TOOL_VERSION}'})
        with urllib.request.urlopen(req, timeout=30) as r:
            server_t = email.utils.parsedate_to_datetime(r.headers['Date']).astimezone(timezone.utc).replace(tzinfo=None)
        local_t = self.now()
        off = (server_t - local_t).total_seconds()
        with self._db() as db:
            max_rid = db.execute('SELECT COALESCE(MAX(id), 0) FROM records').fetchone()[0]
            db.execute('INSERT INTO clock_checks VALUES (?,?,?)', (iso(local_t), off, max_rid))
        if abs(off) > CLOCK_TOLERANCE:
            self.log(f'── 上傳：電腦時鐘和伺服器差 {off / 60:+.0f} 分鐘，請校正 Windows 時間')
        return off

    @staticmethod
    def _clock_of(checks, rid):
        before = [o for m, o in checks if m < rid]
        after = [o for m, o in checks if m >= rid]
        a, b = (before[-1] if before else None), (after[0] if after else None)
        offs = [x for x in (a, b) if x is not None]
        if any(abs(x) > CLOCK_TOLERANCE for x in offs) or (len(offs) == 2 and abs(a - b) > CLOCK_TOLERANCE):
            return 'bad'
        return 'ok'

    def _hold_from(self, db, uid, now):
        """每天上傳一次（2026-12-10）：上傳中的 UID，當天（上傳日）的紀錄等這一天結束才送；
        開啟上傳後的第一天還沒結束時全部先留著（包括開啟前的紀錄），可以先在「預覽」確認內容。
        回傳時間：這個時間（UTC）以後的紀錄先不送；None＝不留（沒在上傳、或按了「立即上傳」）。"""
        if self._force:
            return None
        act = self._active(db, uid, now)
        if not act:
            return None
        seq, ws, _ = self._week_of(act[1], now, act[4] or PERIOD_DAYS)
        return datetime.min if seq == 1 else ws

    def next_upload(self, db, uid, now):
        """下一次自動上傳（目前上傳日結束）的時間（UTC）；沒在上傳時回傳 None。"""
        act = self._active(db, uid, now)
        if not act:
            return None
        return self._week_of(act[1], now, act[4] or PERIOD_DAYS)[2]

    def _pending(self, db, uid, now, hold=True):
        """這個 UID 還沒上傳的紀錄。開啟過上傳才會上傳；最後一段上傳期間結束之後的紀錄不上傳。
        hold：當天的紀錄等上傳日結束才送（_hold_from）；預覽時不留，列出全部會送出的。"""
        cycles = self._cycles(db, uid)
        if not cycles:
            return []
        active = any(stop is None or parse_iso(stop) > now for _, _, stop, _, _ in cycles)
        last_stop = max((parse_iso(stop) for _, _, stop, _, _ in cycles if stop), default=None)
        rows = db.execute(self.RECORD_SQL.format(extra='AND r.id NOT IN (SELECT rid FROM upload_sent)'), (uid,)).fetchall()
        checks = db.execute('SELECT max_rid, offset_s FROM clock_checks ORDER BY rowid').fetchall()
        cut = self._hold_from(db, uid, now) if hold else None
        out = []
        for row in rows:
            r, t, res = self._record(row)
            r['clock'] = self._clock_of(checks, row[0])
            if cut is not None and t >= cut:
                continue
            if active or (last_stop and t < last_stop):
                out.append((r, res))
        return out

    def seal_due(self):
        """上傳日（舊的期間是上傳週）結束後，記下「這一天有哪些紀錄」的清單（只做一次），之後送給伺服器。"""
        now = self.now()
        n = 0
        with self.lock, self._db() as db:
            for (cid, uid, start, stop, mode, pdays) in db.execute(
                    'SELECT cycle_id, uid, start, stop_at, uid_mode, period_days FROM upload_cycles').fetchall():
                cs, stop = parse_iso(start), parse_iso(stop) if stop else None
                pdays = pdays or 7
                period = timedelta(days=pdays)
                seq = 1
                while True:
                    ws = cs + period * (seq - 1)
                    we = ws + period
                    if we + SEAL_DELAY > now or (stop and ws >= stop):
                        break
                    if not db.execute('SELECT 1 FROM upload_weeks WHERE cycle_id=? AND seq=?', (cid, seq)).fetchone():
                        lo = (ws - timedelta(days=1)).strftime('%Y-%m-%d %H:%M')
                        hi = (we + timedelta(days=1)).strftime('%Y-%m-%d %H:%M')
                        rows = db.execute(self.RECORD_SQL.format(extra='AND r.at_hour BETWEEN ? AND ?'), (uid, lo, hi)).fetchall()
                        rids = sorted(str(row[0]) for row in rows if ws <= record_time(row[2], json.loads(row[8]) if row[8] else {}) < we)
                        content = {'v': 1, **self._uid_payload(uid, mode),
                                   'cycle': {'id': cid, 'start': iso(cs), 'stop_at': iso(stop) if stop else None, 'period_days': pdays},
                                   'seq': seq, 'rids': rids}
                        db.execute('INSERT INTO upload_weeks (cycle_id, seq, uid, content, n_records, sealed_at) VALUES (?,?,?,?,?,?)',
                                   (cid, seq, uid, canonical(content).decode('utf-8'), len(rids), iso(now)))
                        unit = '天' if pdays == 1 else '週'
                        self.log(f'── 上傳：UID {uid} 第 {seq} {unit}結束（{local(ws):%m-%d %H:%M}～{local(we):%m-%d %H:%M}），清單 {len(rids)} 筆')
                        n += 1
                    seq += 1
        return n

    def sync(self):
        """上傳還沒送的紀錄（含上傳期間資訊），再送到期的週清單。回傳送出的紀錄筆數。"""
        if not self.account:
            return 0
        with self.lock:
            self.busy = True
            failed, sent = False, 0
            try:
                try:
                    self.clock_check()
                except Exception:
                    pass                    # 連不上：下面上傳也會失敗，稍後重試
                now = self.now()
                with self._db() as db:
                    uids = [r[0] for r in db.execute('SELECT DISTINCT uid FROM upload_cycles').fetchall()]
                for uid in uids:
                    with self._db() as db:
                        cycles = self._cycles(db, uid)
                        pending = self._pending(db, uid, now)
                        drops = self._pending_drops(db, uid, now)
                    mode = cycles[-1][3]                      # 目前（最新）期間的「是否上傳 UID」
                    cyc = [{'id': c, 'start': s, 'stop_at': st, 'period_days': p} for c, s, st, m, p in cycles if m == mode]
                    groups = {}
                    for r, res in pending:
                        groups.setdefault(res, []).append(r)
                    batches = [(res, recs[i:i + BATCH]) for res, recs in groups.items() for i in range(0, len(recs), BATCH)] \
                        or [(self.settings.get('res') or 'unknown', [])]      # 沒有紀錄也要回報上傳期間
                    for res, chunk in batches:
                        body = {'v': 1, **self._uid_payload(uid, mode), 'client': self._client(res), 'cycles': cyc, 'records': chunk}
                        if drops:
                            body['drops'], drops = drops, []        # 掉落摘要跟第一包一起送
                        try:
                            code, out = self._http('/api/v1/records', body, sign=True)
                        except Exception as e:
                            self.last_error = f'連不上伺服器（{type(e).__name__}），稍後自動重試'
                            failed = True
                            break
                        if code != 200:
                            self.last_error = '上傳失敗：' + self._explain(code, out)
                            self.log('── ' + self.last_error)
                            failed = True
                            break
                        with self._db() as db:
                            db.executemany('INSERT OR IGNORE INTO upload_sent (rid, sent_at) VALUES (?, ?)',
                                           [(int(r['rid']), iso(self.now())) for r in chunk])
                            db.executemany('INSERT OR IGNORE INTO upload_drops (batch, sent_at) VALUES (?, ?)',
                                           [(d['batch'], iso(self.now())) for d in body.get('drops', [])])
                        sent += len(chunk)
                        if chunk:
                            extra = '、'.join(f'{k} {v} 筆' for k, v in (('重複', out.get('duplicate')), ('被標記', out.get('flagged')),
                                                                        ('與先前不同', out.get('changed'))) if v)
                            self.log(f'── 上傳：UID {uid} 送出 {out.get("accepted", 0)} 筆' + (f'（{extra}）' if extra else ''))
                    if failed:
                        break
                if not failed:
                    self.seal_due()
                    with self._db() as db:
                        lists = db.execute('SELECT cycle_id, seq, content FROM upload_weeks WHERE sent_at IS NULL ORDER BY sealed_at, seq').fetchall()
                    for cid, seq, content in lists:
                        try:
                            code, out = self._http('/api/v1/weeks', json.loads(content), sign=True)
                        except Exception as e:
                            self.last_error = f'連不上伺服器（{type(e).__name__}），稍後自動重試'
                            failed = True
                            break
                        with self._db() as db:
                            if code == 200:
                                db.execute('UPDATE upload_weeks SET sent_at=?, server_week=?, error=NULL WHERE cycle_id=? AND seq=?',
                                           (iso(self.now()), out.get('week'), cid, seq))
                                self.log(f'── 上傳：第 {seq} 份清單已送出')
                            else:
                                msg = self._explain(code, out)
                                db.execute('UPDATE upload_weeks SET error=? WHERE cycle_id=? AND seq=?', (msg, cid, seq))
                                self.last_error = f'第 {seq} 份清單送出失敗：{msg}'
                                self.log('── 上傳：' + self.last_error)
                                failed = True
                if not failed:
                    failed = not self._send_reports()
                if not failed:
                    failed = not self._send_shots()
                if not failed:
                    self.last_error = None
                self.last_sync = self.now()
                return sent
            finally:
                self.busy = False

    SHOTS_PER_RECORD = 3

    def _incomplete(self, r):
        """讀取不完整：工具判斷不是正常（可疑、推算、不完整），或欄位不完整（例如主詞條、部位沒讀到）。
        「查看」不算；uploadable=0 不是讀取問題，也不算。"""
        if r['kind'] not in ('acquire', 'consume', 'enhance', 'reshape'):
            return False
        if r['status'] != 'ok':
            return True
        try:
            rules.check_record(r)
            return False
        except rules.Bad:
            return True

    def _shots_for(self, rid):
        return [x['name'] for x in reports_local.candidates(self.db_path, self.shot_root, rid, limit=self.SHOTS_PER_RECORD)]

    def _send_shots(self):
        """開「保留截圖」時：讀取不完整的紀錄自動附上時間最接近的截圖（最多 3 張，先塗掉 UID）。回傳是否全部成功。"""
        if not self.settings.get('shots'):
            return True
        with self._db() as db:
            # 已上傳、還沒處理過截圖的紀錄（不分 UID）
            rows = db.execute(self.RECORD_SQL.replace(
                'WHERE r.uid = ? {extra}',
                'WHERE r.id IN (SELECT rid FROM upload_sent) AND r.id NOT IN (SELECT rid FROM upload_shots)')).fetchall()
        for row in rows:
            r, _, _ = self._record(row)
            rid = int(r['rid'])
            names = self._shots_for(rid) if self._incomplete(r) else []
            if not names:
                with self._db() as db:
                    db.execute('INSERT OR IGNORE INTO upload_shots (rid, n) VALUES (?, 0)', (rid,))
                continue
            imgs = []
            for n in names:
                try:
                    imgs.append(base64.b64encode(reports_local.upload_image(reports_local.shot_path(self.shot_root, n))).decode())
                except ValueError:
                    pass
            try:
                code, out = self._http('/api/v1/records/shots', {'rid': str(rid), 'images': imgs}, sign=True)
            except Exception as e:
                self.last_error = f'連不上伺服器（{type(e).__name__}），稍後自動重試'
                return False
            if code == 200:
                with self._db() as db:
                    db.execute('INSERT OR REPLACE INTO upload_shots (rid, n, sent_at) VALUES (?,?,?)', (rid, len(imgs), iso(self.now())))
                self.log(f'── 上傳：紀錄 #{rid}（讀取不完整）附上 {len(imgs)} 張截圖')
            elif code == 429:
                self.log('── 上傳：今天上傳的截圖已達上限，明天再傳')
                return True
            else:
                self.last_error = f'截圖上傳失敗（紀錄 #{rid}）：' + self._explain(code, out)
                self.log('── 上傳：' + self.last_error)
                return False
        return True

    # ── 預覽：開啟上傳前後都能看「會送出什麼」──────────────────
    def preview(self, uid, limit=3000):
        """這個 UID 還沒上傳、之後會上傳的紀錄（就是會送出的內容），以及會附上的截圖。
        還沒開啟上傳的 UID：列出開啟後會上傳的全部紀錄。"""
        now = self.now()
        with self._db() as db:
            cycles = self._cycles(db, uid)
            act = self._active(db, uid, now)
            nxt = self.next_upload(db, uid, now)
            if cycles:
                items = self._pending(db, uid, now, hold=False)
            else:
                items = [(rec, res) for rec, _, res in (self._record(row) for row in db.execute(self.RECORD_SQL.format(extra=''), (uid,)).fetchall())]
            sent = db.execute('SELECT COUNT(*) FROM records WHERE uid=? AND id IN (SELECT rid FROM upload_sent)', (uid,)).fetchone()[0]
        mode = (act[3] if act else ('raw' if self.send_uid_pref(uid) else 'alias'))
        uid_sent = uid if mode == 'raw' else (self._uid_alias(uid) if self.key else '（註冊後產生的代號）')
        shots_on = bool(self.settings.get('shots'))
        recs, shots = [], {}
        for r, res in items[:limit]:
            r = dict(r)
            r['_res'] = res
            r['_incomplete'] = self._incomplete(r)
            if shots_on and r['_incomplete']:
                names = self._shots_for(int(r['rid']))
                if names:
                    shots[r['rid']] = names
            recs.append(r)
        return {'uid': uid, 'uid_sent': uid_sent, 'mode': mode, 'enabled': bool(cycles), 'on': bool(act and act[2] is None),
                'count': len(items), 'shown': len(recs), 'sent': sent, 'shots_on': shots_on, 'records': recs, 'shots': shots,
                'tool': TOOL_VERSION, 'next': f'{local(nxt):%Y-%m-%d %H:%M}' if nxt else None}

    def _send_reports(self):
        """報錯（計畫書 6.2.1）：已上傳的紀錄才送；撤回的也通知伺服器。回傳是否全部成功。"""
        with self._db() as db:
            reports_local.ensure(db)
            rows = db.execute('''SELECT record_id, "desc", images, status FROM record_reports
                WHERE record_id IN (SELECT rid FROM upload_sent)
                  AND ((status = 'active' AND sent_at IS NULL)
                       OR (status = 'withdrawn' AND sent_at IS NOT NULL AND withdraw_sent_at IS NULL))''').fetchall()
        for rid, desc, images, st in rows:
            try:
                if st == 'active':
                    imgs = []
                    for name in json.loads(images or '[]'):
                        try:
                            imgs.append(base64.b64encode(reports_local.upload_image(reports_local.shot_path(self.shot_root, name))).decode())
                        except ValueError:
                            pass            # 截圖被刪掉了：只送文字
                    code, out = self._http('/api/v1/reports', {'rid': str(rid), 'desc': desc, 'images': imgs}, sign=True)
                    col, what = 'sent_at', '送出'
                else:
                    code, out = self._http('/api/v1/reports/withdraw', {'rid': str(rid)}, sign=True)
                    col, what = 'withdraw_sent_at', '撤回'
            except Exception as e:
                self.last_error = f'連不上伺服器（{type(e).__name__}），稍後自動重試'
                return False
            with self._db() as db:
                if code == 200:
                    db.execute(f'UPDATE record_reports SET {col}=?, error=NULL WHERE record_id=?', (iso(self.now()), rid))
                    self.log(f'── 上傳：紀錄 #{rid} 的報錯已{what}')
                else:
                    msg = self._explain(code, out)
                    db.execute('UPDATE record_reports SET error=? WHERE record_id=?', (msg, rid))
                    self.last_error = f'報錯{what}失敗（紀錄 #{rid}）：{msg}'
                    self.log('── 上傳：' + self.last_error)
                    return False
        return True

    # ── 背景 ───────────────────────────────────────────
    def check_update(self):
        """已註冊才檢查（沒註冊時工具不連網）。最多每小時一次（0.5.2 以前每 6 小時）。"""
        if not self.account or time.time() - self._update_checked < UPDATE_EVERY:
            return
        self._update_checked = time.time()
        try:
            code, cfg = self._http('/api/v1/config')
        except Exception:
            return
        t = (cfg or {}).get('tool') or {}
        ver = lambda v: tuple(int(x) for x in str(v).split('.') if x.isdigit())
        if code == 200 and t.get('latest') and ver(t['latest']) > ver(TOOL_VERSION):
            if not self.update or self.update.get('latest') != t['latest']:
                self.log(f'── 有新版本 {t["latest"]}（目前 {TOOL_VERSION}）：{t.get("download")}')
            self.update = {k: t.get(k) for k in ('latest', 'download', 'zip', 'sha256', 'lite_zip', 'lite_sha256', 'runtime')}
        else:
            self.update = None

    def start(self, should_stop):
        def loop():
            while not should_stop():
                try:
                    self.check_update()
                except Exception:
                    pass
                try:
                    self.auto_enable()
                    if self.account and self._has_cycles():
                        try:
                            self.sync()
                        finally:
                            self._force = False
                except Exception as e:
                    self.last_error = f'上傳發生錯誤：{e!r}'
                    self.log('── ' + self.last_error)
                self._wake.wait(SYNC_EVERY)
                self._wake.clear()
        threading.Thread(target=loop, daemon=True, name='uploader').start()

    def wake(self):
        self._wake.set()

    def sync_now(self):
        """「立即上傳」：不等上傳日結束，把目前的紀錄全部送出。"""
        self._force = True
        self._wake.set()

    def _has_cycles(self):
        with self._db() as db:
            return db.execute('SELECT 1 FROM upload_cycles LIMIT 1').fetchone() is not None

    # ── 給「運作」頁的狀態 ───────────────────────────────
    def status(self):
        now = self.now()
        uids = []
        with self._db() as db:
            known = [r[0] for r in db.execute('SELECT uid FROM uids ORDER BY last_seen DESC').fetchall() if r[0]]
            for uid in known:
                act = self._active(db, uid, now)
                sent = db.execute('SELECT COUNT(*) FROM records WHERE uid=? AND id IN (SELECT rid FROM upload_sent)', (uid,)).fetchone()[0]
                waiting = db.execute('SELECT COUNT(*) FROM records WHERE uid=? AND id NOT IN (SELECT rid FROM upload_sent)', (uid,)).fetchone()[0]                     if self._cycles(db, uid) else 0
                weeks = db.execute('SELECT COUNT(*) FROM upload_weeks WHERE uid=? AND sent_at IS NOT NULL', (uid,)).fetchone()[0]
                total = db.execute('SELECT COUNT(*) FROM records WHERE uid=?', (uid,)).fetchone()[0]
                u = {'uid': uid, 'on': bool(act and act[2] is None), 'stopping': bool(act and act[2]),
                     'ever': bool(self._cycles(db, uid)), 'total': total,
                     'send_uid': (act[3] == 'raw') if act else self.send_uid_pref(uid), 'sent': sent, 'waiting': waiting, 'weeks': weeks}
                u['period'] = self._period_missing(db, uid, now)
                if act:
                    seq, ws, we = self._week_of(act[1], now, act[4])
                    u.update(seq=seq, period_days=act[4], week_start=f'{local(ws):%Y-%m-%d %H:%M}', week_end=f'{local(we):%Y-%m-%d %H:%M}',
                             stop_at=f'{local(act[2]):%Y-%m-%d %H:%M}' if act[2] else None)
                uids.append(u)
        return {'registered': bool(self.account), 'auto_upload': self.settings.get('auto_upload') is not False,
                'recovery_made': self.settings.get('recovery_made', True),   # 0.6.9 起註冊時預設不產生恢復碼
                'account': self.account, 'version': TOOL_VERSION, 'update': self.update, 'device': self.key.device[:10] if self.key else None,
                'server': self.server, 'recovery': self.recovery, 'busy': self.busy, 'error': self.last_error,
                'last_sync': f'{local(self.last_sync):%m-%d %H:%M}' if self.last_sync else None, 'uids': uids}


def local(d):
    """UTC（無時區）→ 本地時間，給畫面顯示。"""
    return d.replace(tzinfo=timezone.utc).astimezone().replace(tzinfo=None)
