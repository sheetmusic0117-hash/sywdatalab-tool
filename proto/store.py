"""本地紀錄資料庫（SQLite）與匯入。

結構依計畫書 6.3：本地軟體＝一個帳號，底下多個 UID，每個 UID 底下是紀錄。
目前從離線原型的輸出匯入（out/*.jsonl），即時版之後改為直接寫入。

用法：python store.py            # 重建 out/本地紀錄.db
"""
import glob, json, os, re, sqlite3, sys
from datetime import datetime, timedelta
import cv2
from stats_table import slot_id

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
OUT = os.path.join(ROOT, 'out')
SRC = os.path.join(ROOT, '素材')
DB = os.path.join(OUT, '本地紀錄.db')

SCHEMA = '''
CREATE TABLE sources (            -- 一次擷取來源（目前是錄屏檔；即時版是一次遊戲階段）
  id INTEGER PRIMARY KEY, name TEXT, uid TEXT, started_at TEXT, duration REAL);
CREATE TABLE uids (
  uid TEXT PRIMARY KEY, first_seen TEXT, last_seen TEXT);
CREATE TABLE artifacts (          -- 以指紋追蹤的同一件聖遺物
  id INTEGER PRIMARY KEY, uid TEXT, slot TEXT, main_id TEXT, set_name TEXT, piece_name TEXT,
  init_subs INTEGER, elixir INTEGER, fingerprint TEXT, state TEXT, level INTEGER,
  set_id INTEGER, subs_json TEXT,       -- 目前副詞條（含命中次數、待激活）
  first_seen TEXT, last_seen TEXT);
CREATE TABLE records (
  id INTEGER PRIMARY KEY, uid TEXT, artifact_id INTEGER, kind TEXT, source_id INTEGER,
  video_t REAL, at_hour TEXT,           -- 時間精度：小時（計畫書 6.3）
  level_from INTEGER, level_to INTEGER,
  status TEXT,                          -- ok／inferred（推算）／suspicious（可疑）／incomplete
  uploadable INTEGER, note TEXT, payload TEXT);
'''

KIND_ZH = {'acquire': '取得', 'synth_consume': '合成台消耗', 'enhance_fodder': '強化素材', 'bag_view': '查看',
           'enhance': '強化', 'reshape': '重塑', 'other': '其他'}


def video_info(path):
    cap = cv2.VideoCapture(path)
    dur = (cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0) / (cap.get(cv2.CAP_PROP_FPS) or 60)
    # OBS 在錄完時寫入檔案，修改時間≈結束時間
    end = datetime.fromtimestamp(os.path.getmtime(path))
    return end - timedelta(seconds=dur), dur


def hour(start, t):
    return (start + timedelta(seconds=t)).strftime('%Y-%m-%d %H:00')


def subs_key(subs):
    return '|'.join(f"{x['stat']}={x['value']:g}" for x in subs)


class Tracker:
    """指紋追蹤：
    - 初始指紋：+0 時的「部位＋副詞條種類與數值（含待激活）」，掉落卡片與 +0 的強化前頁面都看得到。
    - 目前狀態：強化／重塑後更新；之後的紀錄以「部位＋目前副詞條」比對同一件。"""

    def __init__(self, db):
        self.db = db

    def find(self, uid, slot, subs, level):
        key = subs_key(subs)
        if level == 0:
            r = self.db.execute('SELECT id FROM artifacts WHERE uid IS ? AND slot IS ? AND fingerprint=?', (uid, slot, key)).fetchone()
            if r:
                return r[0]
        # 部位讀不到（路徑被遮住）時只用副詞條狀態比對
        r = self.db.execute('SELECT id FROM artifacts WHERE uid IS ? AND (slot IS ? OR ? IS NULL) AND state=? ORDER BY id DESC',
                            (uid, slot, slot, key)).fetchone()
        return r[0] if r else None

    def get(self, uid, slot, subs, level, when, **info):
        aid = self.find(uid, slot, subs, level)
        if aid is None:
            key = subs_key(subs)
            cur = self.db.execute(
                'INSERT INTO artifacts (uid, slot, main_id, set_name, piece_name, init_subs, elixir, fingerprint, state, level, subs_json, first_seen, last_seen) '
                'VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)',
                (uid, slot, info.get('main_id'), info.get('set_name'), info.get('piece_name'), info.get('init_subs'),
                 int(bool(info.get('elixir'))), key if level == 0 else None, key, level,
                 json.dumps(subs, ensure_ascii=False), when, when))
            return cur.lastrowid
        sets, vals = ['last_seen=?'], [when]
        for col in ('main_id', 'set_name', 'piece_name', 'init_subs'):
            if info.get(col) is not None:
                sets.append(f'{col}=COALESCE({col}, ?)')
                vals.append(info[col])
        self.db.execute(f'UPDATE artifacts SET {", ".join(sets)} WHERE id=?', vals + [aid])
        return aid

    def advance(self, aid, subs, level):
        self.db.execute('UPDATE artifacts SET state=?, level=?, subs_json=? WHERE id=?',
                        (subs_key(subs), level, json.dumps(subs, ensure_ascii=False), aid))


def load_sets():
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data', 'sets.json')
    return json.load(open(path, encoding='utf-8')) if os.path.exists(path) else []


def _subseq(short, long):
    it = iter(long)
    return all(c in it for c in short)


def _dropped(text, spellings):
    """OCR 漏字：讀到的字依序都在正確名稱裡、而且至少有正確名稱的 6 成（2026-12-09：繁中「靈露傾灑的狂詩」讀成「靈露的狂詩」、
    「諧律異想斷章」讀成「谐律想章」，漏兩個字，編輯距離超過門檻而對不到）。"""
    import lang
    t = lang.fold(text or '')
    if len(t) < 3:
        return False
    return any(len(t) >= 0.6 * len(f) and _subseq(t, f) for f in (lang.fold(x) for x in spellings))


def resolve_sets(db):
    """用部位名稱（OCR）反查套裝，並把名稱修正成正確寫法（簡中）。部位名稱在五星套裝間不重複，比套裝名稱好讀。
    介面不是簡中時（例如繁中），跟那個語言的寫法比（簡繁不同的字多時，跟簡體比差太多會對不到），對到一樣存簡中名稱。"""
    import lang
    from stats_table import edit_distance
    sets = load_sets()
    pieces = [(st['id'], st['name'], slot, nm) for st in sets for slot, nm in st['pieces'].items()]
    spell = {}                     # 簡中部位名稱 → [各語言寫法…]
    for t, (_, _, nm) in lang.pieces().items():
        spell.setdefault(nm, []).append(t)
    set_spell = {}                 # 簡中套裝名稱 → [各語言寫法…]
    for t, (_, nm) in lang.set_names().items():
        set_spell.setdefault(nm, []).append(t)
    for aid, slot, pname, sname in db.execute('SELECT id, slot, piece_name, set_name FROM artifacts').fetchall():
        best = None
        if pname:
            for sid, setn, pslot, nm in pieces:
                if slot and pslot != slot:
                    continue
                d = min(edit_distance(pname, x) for x in spell.get(nm, [nm]))
                if best is None or d < best[0]:
                    best = (d, sid, setn, nm, pslot)
            if best and best[0] > max(1, len(pname) // 3):
                best = None
        if best is None and (pname or sname):
            # 編輯距離對不到時，看是不是漏字：部位名稱、套裝名稱各自只能對到一個，兩個都有讀到時要對到同一套
            p_hit = {(sid, setn, nm, pslot) for sid, setn, pslot, nm in pieces
                     if (not slot or pslot == slot) and _dropped(pname, spell.get(nm, [nm]))}
            s_hit = {st['id'] for st in sets if _dropped(sname, set_spell.get(st['name'], [st['name']]))}
            if len(p_hit) == 1 and (not s_hit or s_hit == {next(iter(p_hit))[0]}):
                best = (0,) + next(iter(p_hit))
            elif not p_hit and len(s_hit) == 1 and slot:
                st = next(x for x in sets if x['id'] in s_hit)
                best = (0, st['id'], st['name'], st['pieces'].get(slot, pname), slot)
        if best is None and sname:   # 部位名稱讀不到時改用套裝名稱
            cand = min(((min(edit_distance(sname, x) for x in set_spell.get(st['name'], [st['name']])), st) for st in sets),
                       key=lambda x: x[0], default=None)
            if cand and cand[0] <= max(1, len(sname) // 3):
                st = cand[1]
                best = (cand[0], st['id'], st['name'], st['pieces'].get(slot, pname), slot)
        if best:
            _, sid, setn, nm, pslot = best
            db.execute('UPDATE artifacts SET set_id=?, set_name=?, piece_name=?, slot=COALESCE(slot, ?) WHERE id=?',
                       (sid, setn, nm, pslot, aid))


def remove_uid(db, uid):
    """把一個 UID 的本地資料全部刪除（2026-12-10）：紀錄、聖遺物、掉落清單、報錯、截圖對應、上傳標記、擷取來源。
    上傳期間（upload_cycles）與已送出的每日清單留著：之後再讀到這個 UID 時，不會被當成新 UID 自動開啟上傳。
    回傳 (各項筆數, 要一起刪掉的截圖名稱)。呼叫端負責 commit 與刪檔。"""
    ids = [r[0] for r in db.execute('SELECT id FROM records WHERE uid=?', (uid,))]
    have = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    shots = []
    out = {'records': len(ids)}
    if ids:
        q = f'IN (SELECT id FROM records WHERE uid=?)'
        if 'record_shots' in have:
            shots = [r[0] for r in db.execute(f'SELECT name FROM record_shots WHERE record_id {q}', (uid,))]
            db.execute(f'DELETE FROM record_shots WHERE record_id {q}', (uid,))
            # 別的紀錄也用到的截圖不刪
            shots = [n for n in set(shots) if not db.execute('SELECT 1 FROM record_shots WHERE name=?', (n,)).fetchone()]
        for t, col in (('record_reports', 'record_id'), ('upload_sent', 'rid'), ('upload_shots', 'rid')):
            if t in have:
                db.execute(f'DELETE FROM {t} WHERE {col} {q}', (uid,))
    out['artifacts'] = db.execute('SELECT COUNT(*) FROM artifacts WHERE uid=?', (uid,)).fetchone()[0]
    if 'drops' in have:
        if 'upload_drops' in have:
            db.execute('DELETE FROM upload_drops WHERE batch IN (SELECT batch FROM drops WHERE uid=?)', (uid,))
        db.execute('DELETE FROM drops WHERE uid=?', (uid,))
    db.execute('DELETE FROM records WHERE uid=?', (uid,))
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='lock_events'").fetchone():
        db.execute('DELETE FROM lock_events WHERE artifact_id IN (SELECT id FROM artifacts WHERE uid=?)', (uid,))
    db.execute('DELETE FROM artifacts WHERE uid=?', (uid,))
    db.execute('DELETE FROM sources WHERE uid=? AND id NOT IN (SELECT DISTINCT source_id FROM records WHERE source_id IS NOT NULL)', (uid,))
    db.execute('DELETE FROM uids WHERE uid=?', (uid,))
    return out, shots


def add_record(db, **r):
    cols = ', '.join(r)
    return db.execute(f'INSERT INTO records ({cols}) VALUES ({", ".join("?" * len(r))})', list(r.values()))


def source_kind(name):
    if '合成台' in name:
        return 'synth'
    if '祝聖之霜' in name:
        return 'elixir'
    if '秘境' in name:
        return 'domain'
    return 'unknown'


def build(lang_filter='簡中'):
    import lang
    from uid import read_uid_video
    if os.path.exists(DB):
        os.remove(DB)
    db = sqlite3.connect(DB)
    db.executescript(SCHEMA)
    ocr = lang.make_ocr('zh-Hant' if lang_filter == '繁中' else lang.DEFAULT, intra_op_num_threads=4, inter_op_num_threads=1)
    tr = Tracker(db)

    videos = sorted(v for v in glob.glob(os.path.join(SRC, '*.mp4')) if lang_filter in os.path.basename(v))
    # 依錄製時間排序，指紋追蹤才會依序串起來
    infos = []
    for v in videos:
        start, dur = video_info(v)
        infos.append((start, dur, v))
    infos.sort()
    for start, dur, v in infos:
        name = os.path.splitext(os.path.basename(v))[0]
        uid = read_uid_video(ocr, v) or '未知'
        sid = db.execute('INSERT INTO sources (name, uid, started_at, duration) VALUES (?,?,?,?)',
                         (name, uid, start.strftime('%Y-%m-%d %H:%M'), dur)).lastrowid
        db.execute('INSERT INTO uids (uid, first_seen, last_seen) VALUES (?,?,?) ON CONFLICT(uid) DO UPDATE SET last_seen=excluded.last_seen',
                   (uid, hour(start, 0), hour(start, dur)))
        print(f'{name}: UID {uid}，{start:%Y-%m-%d %H:%M}，{dur:.0f} 秒', file=sys.stderr)

        # 詳情卡（掉落、合成台、強化素材、查看）
        cards = os.path.join(OUT, name + '.jsonl')
        if os.path.exists(cards):
            for line in open(cards, encoding='utf-8'):
                c = json.loads(line)
                if c.get('stars') != 5:
                    continue
                kind = c.get('context', 'acquire')
                when = hour(start, c['t'])
                aid = tr.get(uid, c['slot'], c['subs'], c['level'], when, main_id=c.get('main_id'), set_name=c.get('set'),
                             piece_name=c.get('name'), init_subs=c.get('init_subs'), elixir=c.get('elixir'))
                note = source_kind(name) if kind == 'acquire' else None
                if kind == 'acquire' and c.get('elixir'):
                    note = 'elixir'
                add_record(db, uid=uid, artifact_id=aid, kind=kind, source_id=sid, video_t=c['t'], at_hour=when,
                           level_from=c['level'], level_to=c['level'],
                           status='suspicious' if c.get('warnings') else 'ok',
                           # 取得紀錄要確認「整批看完」才可上傳（批次判斷尚未實作）
                           uploadable=0, note=note,
                           payload=json.dumps({'subs': c['subs'], 'main': c.get('main'), 'main_value': c.get('main_value'),
                                               'warnings': c.get('warnings')}, ensure_ascii=False))

        # 強化、重塑事件
        ups = os.path.join(OUT, name + '.upgrade.jsonl')
        if os.path.exists(ups):
            for line in open(ups, encoding='utf-8'):
                e = json.loads(line)
                art = e.get('artifact') or ''
                slot = slot_id(art)
                # 路徑「死之羽/昭武翎羽」：去掉部位名稱與分隔字元（「/」常被讀成「卜」「1」）
                piece = re.sub(r'^(生之花|死之羽|时之沙|時之沙|空之杯|理之冠)?\s*[/／卜1丨|.]*\s*', '', art) if art else None
                when = hour(start, e['t'])
                before = [x for x in e['before'] if x['stat']]
                lv0 = e.get('from_level', 20)
                aid = tr.get(uid, slot, before, lv0, when, piece_name=piece,
                             init_subs=e.get('init_subs'))
                if e['type'] == 'enhance':
                    ok = e.get('consistent', True)
                    status = 'ok' if ok else 'suspicious'
                    add_record(db, uid=uid, artifact_id=aid, kind='enhance', source_id=sid, video_t=e['t'], at_hour=when,
                               level_from=e['from_level'], level_to=e['to_level'], status=status,
                               uploadable=int(ok), note=e.get('after_source'),
                               payload=json.dumps({'before': e['before'], 'after': e['after'], 'steps': e.get('steps', []),
                                                   'init_subs': e.get('init_subs')}, ensure_ascii=False))
                    tr.advance(aid, e['after'], e['to_level'])
                else:
                    status = 'suspicious' if e.get('warnings') else 'ok'
                    add_record(db, uid=uid, artifact_id=aid, kind='reshape', source_id=sid, video_t=e['t'], at_hour=when,
                               level_from=20, level_to=20, status=status, uploadable=int(status == 'ok'),
                               note=None, payload=json.dumps({k: e[k] for k in ('pair', 'dust', 'guarantee', 'pair_hits', 'before', 'after', 'warnings')} | {'kept': e.get('kept'), 'source': e.get('source')},
                                                             ensure_ascii=False))
                    if e.get('kept') != 'original':   # 維持原狀：聖遺物不變，只記這次重塑的結果
                        tr.advance(aid, e['after'], 20)
    resolve_sets(db)
    db.commit()
    n = db.execute('SELECT kind, COUNT(*) FROM records GROUP BY kind').fetchall()
    print('匯入完成：', dict(n), '，聖遺物', db.execute('SELECT COUNT(*) FROM artifacts').fetchone()[0], '件', file=sys.stderr)
    return DB


if __name__ == '__main__':
    build()
