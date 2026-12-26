"""即時寫入本地資料庫（與離線原型同一套結構：proto/store.py）。

所有寫入都在 OCR 背景執行緒裡呼叫（工作依序執行），所以只有一個執行緒碰資料庫。
"""
import collections
import json
import os
import re
import sqlite3
import sys
import uuid
from datetime import datetime, timezone

PROTO = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'proto')
sys.path.insert(0, os.path.abspath(PROTO))
from store import SCHEMA, Tracker, add_record, resolve_sets  # noqa: E402
from parse import key as card_key  # noqa: E402
from stats_table import slot_id, SLOTS, MAIN_BASE5  # noqa: E402

# 事件的「部位/名稱」字串開頭的部位名（所有語言包的寫法）
# 分隔的「/」也會被讀成「人」「入」「\」（2026-12-09「60時之沙人命途輪轉的谐」）；只在部位名稱後面才當分隔字元
SLOT_IN_CRUMB = re.compile(r'(' + '|'.join(re.escape(n) for v in SLOTS.values() for n in v) + r')\s*[/／卜1丨|.人入\\]+\s*')
SLOT_PREFIX = re.compile(r'^(' + '|'.join(re.escape(n) for v in SLOTS.values() for n in v) + r')?\s*[/／卜1丨|.]*\s*')

DEFAULT_DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '本地資料', '紀錄.db')
DEDUPE_S = 600   # 同一張卡 10 分鐘內重複點開只記一次


def crumb_piece(art):
    """強化／重塑頁標題「生之花 / 荣花之期」→ 部位名稱。標題最左邊的圖示偶爾被讀成字（2026-12-06「A生之花/荣花之期」），
    所以部位名稱前面有雜字也要拿掉。"""
    m = SLOT_IN_CRUMB.search(art)
    return art[m.end():].strip() if m else SLOT_PREFIX.sub('', art)


def main_id(slot, name_id):
    """事件的主詞條：花、羽固定；其他部位用面板讀到的名稱（沙杯冠的生命／攻擊／防禦一定是百分比，與 parse_card 相同）。"""
    fixed = {'flower': 'hp', 'plume': 'atk'}.get(slot)
    if fixed or not name_id:
        return fixed
    if name_id in ('hp', 'atk', 'def'):
        name_id += 'p'
    return name_id if name_id in MAIN_BASE5 else None


def ensure_schema(db):
    """建立／補齊本地資料庫的資料表與欄位。工具啟動時就要做（新安裝時還沒偵測到原神，主畫面與上傳也要能用）。"""
    db.executescript(SCHEMA.replace('CREATE TABLE ', 'CREATE TABLE IF NOT EXISTS '))
    cols = {r[1] for r in db.execute('PRAGMA table_info(artifacts)')}
    for col, typ in (('locked', 'INTEGER'), ('locked_at', 'TEXT')):
        if col not in cols:
            db.execute(f'ALTER TABLE artifacts ADD COLUMN {col} {typ}')
    # 掉落摘要（2026-12-03）：獲得列表上這一批有幾件五星。上傳後伺服器算「有掉落卻沒點開」的比例
    db.execute('''CREATE TABLE IF NOT EXISTS drops (batch TEXT PRIMARY KEY, uid TEXT, source_id INTEGER, source TEXT,
                  n INTEGER, seen INTEGER, open INTEGER, utc TEXT, at TEXT, osig TEXT)''')
    # 紀錄讀自哪張保留的截圖（2026-12-03，只存在本地、不上傳）：主畫面查看紀錄時顯示
    db.execute('CREATE TABLE IF NOT EXISTS record_shots (record_id INTEGER, name TEXT, PRIMARY KEY (record_id, name))')
    # 上鎖／解鎖的歷程（只在本地，不上傳）：要不要繼續追蹤一件聖遺物看的是鎖頭（2026-12-10）
    db.execute('''CREATE TABLE IF NOT EXISTS lock_events (artifact_id INTEGER, locked INTEGER, at TEXT,
                  source_id INTEGER, video_t REAL)''')
    # 只經過強化／重塑的花、羽以前沒有主詞條（2026-12-06）：這兩個部位固定，直接補上
    db.execute("UPDATE artifacts SET main_id='hp' WHERE slot='flower' AND main_id IS NULL")
    db.execute("UPDATE artifacts SET main_id='atk' WHERE slot='plume' AND main_id IS NULL")
    # 部位名稱前面留著「生之花/」之類的標題（前面多了雜字時以前拿不掉）：清成部位名稱，再對一次套裝
    bad = [(aid, p) for aid, p in db.execute('SELECT id, piece_name FROM artifacts WHERE piece_name IS NOT NULL').fetchall()
           if SLOT_IN_CRUMB.search(p)]
    for aid, pname in bad:
        db.execute('UPDATE artifacts SET piece_name=? WHERE id=?', (crumb_piece(pname), aid))
    if bad:
        resolve_sets(db)
    # 每筆紀錄是哪個工具版本、哪個介面語言讀的（2026-12-08，本地紀錄頁篩選用；跟上傳的 client.tool／lang 對應）
    rcols = {r[1] for r in db.execute('PRAGMA table_info(records)')}
    for col in ('tool', 'lang'):
        if col not in rcols:
            db.execute(f'ALTER TABLE records ADD COLUMN {col} TEXT')
    if 'res' not in {r[1] for r in db.execute('PRAGMA table_info(sources)')}:
        db.execute('ALTER TABLE sources ADD COLUMN res TEXT')     # 遊戲視窗解析度（上傳的 client.res）
    db.commit()


def ensure_db(db_path):
    os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
    with sqlite3.connect(db_path) as db:
        ensure_schema(db)


class Writer:
    def __init__(self, db_path=DEFAULT_DB, source_name=None, log=print, res=None):
        os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
        self.db = sqlite3.connect(db_path, check_same_thread=False)
        ensure_schema(self.db)
        self.log = log
        self.start = datetime.now()
        self.uid = None
        name = source_name or f"即時 {self.start:%Y-%m-%d %H:%M}"
        self.source_id = self.db.execute('INSERT INTO sources (name, uid, started_at, duration, res) VALUES (?,?,?,?,?)',
                                         (name, None, self.start.strftime('%Y-%m-%d %H:%M'), 0, res)).lastrowid
        self.tr = Tracker(self.db)
        self.recent = {}          # 去重：卡片 key → 最後時間
        self.card_art = {}        # 卡片序號 → 聖遺物 id（鎖頭變化要記到哪一件）
        self.last_card_seq = 0
        self.lock_wait = {}       # 卡片序號 → 還沒套用的鎖頭變化（卡片要重讀時）
        self.counts = {'card': 0, 'lock': 0, 'enhance': 0, 'reshape': 0}   # 狀態視窗顯示用
        self.on_saved = None      # 寫入強化／重塑事件後呼叫（即時版用來更新本地紀錄頁面）
        self.on_uid = None        # 讀到 UID 後通知（Uploader.wake：新 UID 馬上自動開啟上傳，2026-12-11）
        self.signer = None        # 記錄當下簽章（Uploader.sign_record）；沒有上傳功能時是 None
        self.drop_signer = None   # 掉落摘要的簽章（Uploader.sign_drop）
        self.tool = None          # 工具版本（記在每筆紀錄上）
        self.lang_of = None       # 回傳目前介面語言的函式（引擎的 lang）
        self.batch = None         # 目前的獲得列表（一批），見 batch_start
        self.recent_acq = collections.deque(maxlen=40)   # 最近的取得卡（列表讀完之前就點開的也要配得進去）
        self.assigned = set()     # 已經屬於某一批的紀錄
        self.closed_t = -1e9      # 上一批結束的時間（引擎時間）
        self.db.commit()

    def _link_shots(self, rid, e):
        for name in dict.fromkeys(e.get('shots') or []):
            self.db.execute('INSERT OR IGNORE INTO record_shots VALUES (?,?)', (rid, name))

    def _add(self, **r):
        try:
            lang = self.lang_of() if self.lang_of else None
        except Exception:
            lang = None
        return add_record(self.db, **r, tool=self.tool, lang=lang)

    # 時間：本地紀錄用實際時間；上傳時只取到小時（計畫書 6.3）
    def _now(self):
        return datetime.now()

    @staticmethod
    def _utc():
        """UTC 時間（記錄當下換算，之後改時區也不影響）。上傳時用它判斷日期與上傳週。"""
        return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')

    def _hour(self):
        return self._now().strftime('%Y-%m-%d %H:00')

    def _elapsed(self):
        return (self._now() - self.start).total_seconds()

    def set_uid(self, uid):
        self.uid = uid
        self.db.execute('UPDATE sources SET uid=? WHERE id=?', (uid, self.source_id))
        # 補上 UID 確定前寫入的紀錄
        self.db.execute('UPDATE records SET uid=? WHERE source_id=? AND uid IS NULL', (uid, self.source_id))
        self.db.execute('UPDATE artifacts SET uid=? WHERE uid IS NULL', (uid,))
        self.db.execute('UPDATE drops SET uid=? WHERE source_id=? AND uid IS NULL', (uid, self.source_id))
        h = self._hour()
        self.db.execute('INSERT INTO uids (uid, first_seen, last_seen) VALUES (?,?,?) '
                        'ON CONFLICT(uid) DO UPDATE SET last_seen=excluded.last_seen', (uid, h, h))
        self.db.commit()
        if self.on_uid is not None:
            try:
                self.on_uid(uid)
            except Exception:
                pass

    def _seal(self, kind, when, lf, lt, note, payload):
        """寫入前用裝置私鑰簽觀察到的內容（防止本地資料庫被改過，2026-12-02）。回傳 JSON 字串。"""
        if self.signer is not None:
            try:
                sig = self.signer(kind, when, lf, lt, note, payload)
                if sig:
                    payload['osig'] = sig
            except Exception as e:
                self.log(f'簽章失敗：{e!r}')
        return json.dumps(payload, ensure_ascii=False)

    def card(self, art):
        k = (art['context'],) + card_key(art)
        now = self._elapsed()
        when = self._hour()
        if k in self.recent and now - self.recent[k] < DEDUPE_S:
            aid = self.tr.find(self.uid, art['slot'], art['subs'], art['level'])
            self.recent[k] = now
            if aid:
                self.card_art[art['seq']] = aid
                self._set_lock(aid, art.get('locked'))
                self._waiting_lock(art['seq'], aid)
                # 一定要 commit：_set_lock 會寫入，不 commit 的話寫入鎖一直留著，上傳那邊等 30 秒後失敗
                # （2026-12-10「database is locked」：重複的卡片之後 90 秒都沒有新的 commit）
                self.db.commit()
            return
        self.recent[k] = now
        aid = self.tr.get(self.uid, art['slot'], art['subs'], art['level'], when, main_id=art.get('main_id'),
                          set_name=art.get('set'), piece_name=art.get('name'), init_subs=art.get('init_subs'),
                          elixir=art.get('elixir'))
        self.card_art[art['seq']] = aid
        note = 'elixir' if art.get('elixir') else None
        payload = {'subs': art['subs'], 'main': art.get('main'), 'main_value': art.get('main_value'),
                   'warnings': art.get('warnings'), 'locked': art.get('locked'),
                   'at': self._now().isoformat(timespec='seconds'), 'utc': self._utc()}
        if art.get('raw'):
            payload['raw'] = art['raw']          # 詳情卡辨識出的原始文字（上傳時伺服器比對數值）
        cur = self._add(uid=self.uid, artifact_id=aid, kind=art['context'], source_id=self.source_id,
                   video_t=round(now, 2), at_hour=when, level_from=art['level'], level_to=art['level'],
                   status='suspicious' if art.get('warnings') else 'ok', note=note,
                   # 消耗（合成台、強化素材）讀得正常就可計入（2026-12-05；以前一律 0，伺服器全部不採納）；取得由批次決定，查看不是事件
                   uploadable=int(art['context'] in ('synth_consume', 'enhance_fodder') and not art.get('warnings')),
                   payload=self._seal(art['context'], when, art['level'], art['level'], note, payload))
        if art.get('shot'):
            self.db.execute('INSERT OR IGNORE INTO record_shots VALUES (?,?)', (cur.lastrowid, art['shot']))
        self._set_lock(aid, art.get('locked'))
        self._waiting_lock(art['seq'], aid)
        self.counts['card'] += 1
        if art['context'] == 'acquire' and art.get('stars') == 5 and art.get('level') == 0:
            rid = cur.lastrowid
            if art.get('elixir'):
                # 祝聖之霜：定製完成後產出的詳情卡會自動彈出，一次一件，自己就是完整的一批
                self._finish([rid], 'elixir', complete=True)
            else:
                self.recent_acq.append((art.get('t', 0), rid, art))
                if self.batch:
                    self._match(rid, art)
        resolve_sets(self.db)
        self.db.commit()

    # ── 一批（計畫書 3.1）─────────────────────────────────
    # 獲得列表讀出這一批有幾件五星聖遺物（秘境結算還有名稱）；之後點開的 +0 五星取得卡依名稱（沒有名稱就依數量）配進去。
    # 2026-12-03 起不再要求整批看完：看過的每一件照常上傳（決定點不點開下一件時還不知道它長怎樣，看過的不會偏），
    # 另外記一筆掉落摘要（這批有幾件），由伺服器按月算「有掉落卻沒點開」的比例，超過 15% 整個月不採納。
    # （舊規則「沒配齊整批不上傳」反而會偏：前幾件不好就不看了的批次被丟掉，留下的偏好。）
    def batch_start(self, items, source, t, update=False, open_ended=False):
        """items：[{'piece': (套裝 id, 部位, 名稱) 或 None}...]；t：列表第一次出現的時間（引擎時間）。
        update：同一個列表重讀到更完整的內容（進場動畫時第一次可能讀少），換掉清單、已點開的重新配。"""
        if update and self.batch:
            b = self.batch
            b.update(need=[x.get('piece') for x in items], source=source, open=open_ended)
            arts, b['got'] = b['got'], []
            b['left'], b['extra'] = list(range(len(b['need']))), 0
            for rid, art in arts:
                self._match(rid, art)
            self.log(f'── 獲得列表重讀：五星聖遺物 {len(items)} 件')
            return
        self.batch_end()
        self.batch = {'id': uuid.uuid4().hex[:12], 'source': source, 'need': [x.get('piece') for x in items],
                      'got': [], 'left': list(range(len(items))), 'extra': 0, 'open': open_ended}
        self.log(f'── 獲得列表：{ {"domain": "秘境", "synth": "合成台", "stygian": "幽境危戰"}.get(source, "其他") }，五星聖遺物 {len(items)} 件')
        # 上一批結束之後點開、還沒歸到任何一批的取得卡（列表可能在第一張卡之後才偵測到）
        for at, rid, art in list(self.recent_acq):
            if at > self.closed_t and at > t - 20 and rid not in self.assigned:
                self._match(rid, art)
        self.db.commit()

    def _match(self, rid, art):
        b = self.batch
        if any(r == rid for r, _ in b['got']):
            return
        # 卡片上的名稱是辨識原文（繁體介面是繁體、可能讀錯一個字），換成列表用的簡體名稱再比（2026-12-04）
        from reward import match_piece
        hit = match_piece(art.get('name'))
        name = hit[2] if hit else art.get('name')
        pick = next((i for i in b['left'] if b['need'][i] and b['need'][i][2] == name), None)
        if pick is None:
            pick = next((i for i in b['left'] if b['need'][i] is None), None)
        if pick is None:
            # 列表上點開了一件 +0 五星，卻沒有對應的格子：列表讀少了（例如被淡出的卡蓋住），這一批不能算配齊
            b['extra'] += 1
            b['got'].append((rid, art))
            return
        b['left'].remove(pick)
        b['got'].append((rid, art))
        if not b['left']:
            self.log(f'── 獲得列表：{len(b["got"])} 件都看過了')

    def batch_end(self, t=None):
        """列表關掉（或下一個列表出現）時才判定：全部配齊才可上傳，沒配齊整批不上傳。"""
        b = self.batch
        if t is not None:
            self.closed_t = t
        if not b:
            return
        self.batch = None
        self.assigned.update(r for r, _ in b['got'])
        if not b['need'] and not b['extra']:
            return                     # 沒有五星聖遺物
        # open：列表一排超出畫面（可以捲動）而且看不出五星總數，無法確認配齊
        complete = not b['left'] and not b['extra'] and not b['open']
        self._finish([r for r, _ in b['got']], b['source'], complete=complete, batch_id=b['id'])
        seen = len(b['got']) - b['extra']
        if b['need']:
            self._drop(b, len(b['need']), seen)
        self.log(f'── 獲得列表關閉：看過 {seen}／{len(b["need"])} 件' + (f'，另有 {b["extra"]} 件對不上列表' if b['extra'] else '')
                 + ('，列表超出畫面、看不出總數' if b['open'] else '')
                 + ('' if complete else f'；沒點開的 {len(b["need"]) - seen} 件會算進這 7 天結算期的漏記比例'))
        self.db.commit()

    def _finish(self, rids, source, complete, batch_id=None):
        batch_id = batch_id or uuid.uuid4().hex[:12]
        rows = [self.db.execute('SELECT id, status, payload FROM records WHERE id=?', (r,)).fetchone() for r in rids]
        rows = [r for r in rows if r]
        ok = all(st == 'ok' for _, st, _ in rows)      # 不再要求整批看完（見上方說明）
        for rid, st, payload in rows:
            p = json.loads(payload) if payload else {}
            p.update(batch=batch_id, batch_n=len(rows), batch_complete=complete)
            self.db.execute('UPDATE records SET note=?, uploadable=?, payload=? WHERE id=?',
                            (source, int(ok), json.dumps(p, ensure_ascii=False), rid))

    def _drop(self, b, n, seen):
        src = b['source'] if b['source'] in ('domain', 'synth', 'stygian') else 'other'
        utc = self._utc()
        d = {'batch': b['id'], 'source': src, 'n': n, 'hour': utc[:13] + 'Z'}
        sig = None
        if self.drop_signer is not None:
            try:
                sig = self.drop_signer(d)
            except Exception as e:
                self.log(f'簽章失敗：{e!r}')
        self.db.execute('INSERT OR IGNORE INTO drops (batch, uid, source_id, source, n, seen, open, utc, at, osig) VALUES (?,?,?,?,?,?,?,?,?,?)',
                        (b['id'], self.uid, self.source_id, src, n, seen, int(bool(b['open'])), utc,
                         self._now().isoformat(timespec='seconds'), sig))

    def _set_lock(self, aid, locked, seen=False):
        """seen：看到玩家按鎖頭（一定記一筆歷程）；否則是卡片上的狀態，跟之前記的不同才記（期間在別處改過）。"""
        if locked is None or aid is None:
            return
        row = self.db.execute('SELECT locked FROM artifacts WHERE id=?', (aid,)).fetchone()
        if seen or (row and row[0] is not None and bool(row[0]) != bool(locked)):
            self.db.execute('INSERT INTO lock_events VALUES (?,?,?,?,?)',
                            (aid, int(locked), self._now().isoformat(timespec='seconds'), self.source_id,
                             round(self._elapsed(), 2)))
        self.db.execute('UPDATE artifacts SET locked=?, locked_at=?, last_seen=? WHERE id=?',
                        (int(locked), self._now().isoformat(timespec='seconds'), self._hour(), aid))

    def _waiting_lock(self, seq, aid):
        # 卡片讀不出來時按的鎖頭：套到之後第一張讀出來的卡（提示消失後卡片縮圖變了，會當成新的一張）
        for s in sorted(self.lock_wait):
            if s <= seq:
                locked = self.lock_wait.pop(s)
                if s > self.last_card_seq:
                    self._set_lock(aid, locked, seen=True)
                    self.counts['lock'] += 1
        self.last_card_seq = max(self.last_card_seq, seq)

    def lock(self, seq, locked, t):
        aid = self.card_art.get(seq)
        if aid is None:
            self.lock_wait[seq] = locked   # 卡片還沒讀出來（會重讀）：讀到後再套用
            return
        self._set_lock(aid, locked, seen=True)
        self.counts['lock'] += 1
        self.db.commit()

    def events(self, events):
        when = self._hour()
        at = self._now().isoformat(timespec='seconds')   # 本地時間（對照截圖用）
        utc = self._utc()                                # UTC：上傳時判斷日期與上傳週
        for e in events:
            art = e.get('artifact') or ''
            slot = slot_id(art)
            piece = crumb_piece(art) if art else None
            before = [x for x in e['before'] if x['stat']]
            lv0 = e.get('from_level', 20)
            aid = self.tr.get(self.uid, slot, before, lv0, when, piece_name=piece, init_subs=e.get('init_subs'),
                              main_id=main_id(slot, e.get('main_name')))
            if e['type'] == 'enhance':
                ok = e.get('consistent', True)
                cur = self._add(uid=self.uid, artifact_id=aid, kind='enhance', source_id=self.source_id,
                           video_t=round(self._elapsed(), 2), at_hour=when, level_from=e['from_level'], level_to=e['to_level'],
                           status='ok' if ok else 'suspicious', uploadable=int(ok), note=e.get('after_source'),
                           payload=self._seal('enhance', when, e['from_level'], e['to_level'], e.get('after_source'),
                                              {'before': e['before'], 'after': e['after'], 'steps': e.get('steps', []),
                                               'init_subs': e.get('init_subs'), 'at': at, 'utc': utc}))
                self._link_shots(cur.lastrowid, e)
                self.tr.advance(aid, e['after'], e['to_level'])
                self.counts['enhance'] += 1
            else:
                status = 'suspicious' if e.get('warnings') else 'ok'
                cur = self._add(uid=self.uid, artifact_id=aid, kind='reshape', source_id=self.source_id,
                           video_t=round(self._elapsed(), 2), at_hour=when, level_from=20, level_to=20, status=status,
                           uploadable=int(status == 'ok'), note=None,
                           payload=self._seal('reshape', when, 20, 20, None,
                                              {k: e[k] for k in ('pair', 'dust', 'guarantee', 'pair_hits', 'before', 'after', 'warnings')}
                                              | {'kept': e.get('kept'), 'source': e.get('source'), 'at': at, 'utc': utc}))
                self._link_shots(cur.lastrowid, e)
                if e.get('kept') != 'original':   # 維持原狀：聖遺物不變，只記這次重塑的結果
                    self.tr.advance(aid, e['after'], 20)
                self.counts['reshape'] += 1
        resolve_sets(self.db)
        self.db.commit()
        if self.on_saved and events:
            self.on_saved()

    def close(self):
        self.db.execute('UPDATE sources SET duration=? WHERE id=?', (self._elapsed(), self.source_id))
        self.db.commit()
        self.db.close()
