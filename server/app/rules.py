"""紀錄內容的檢查（規格 3.2）：id 是否合法、數值是否由合法檔位組成、前後是否一致。

數值表與 proto/stats_table.py、網站 engine.js 相同（五星，第七～第十檔）。
檢查不過的紀錄不拒收，只回傳 flags（照收、預設不進公開統計）。
"""
from datetime import timedelta
from itertools import combinations_with_replacement

TIERS = {
    'hp':   [209.13, 239.00, 268.88, 298.75],
    'atk':  [13.62, 15.55, 17.51, 19.45],
    'def':  [16.20, 18.52, 20.83, 23.15],
    'em':   [16.32, 18.65, 20.98, 23.31],
    'hpp':  [4.08, 4.66, 5.25, 5.83],
    'atkp': [4.08, 4.66, 5.25, 5.83],
    'defp': [5.10, 5.83, 6.56, 7.29],
    'er':   [4.53, 5.18, 5.83, 6.48],
    'cr':   [2.72, 3.11, 3.50, 3.89],
    'cd':   [5.44, 6.22, 6.99, 7.77],
}
PCT = {'hpp', 'atkp', 'defp', 'er', 'cr', 'cd'}
SUBS = set(TIERS)
MAINS = SUBS | {'heal', 'phys', 'pyro', 'hydro', 'electro', 'cryo', 'anemo', 'geo', 'dendro'}
SLOTS = {'flower', 'plume', 'sands', 'goblet', 'circlet'}
KINDS = {'acquire', 'enhance', 'reshape', 'consume'}
SOURCES = {'domain', 'boss', 'weekly', 'abyss', 'stygian', 'synth', 'elixir', 'other'}
USES = {'fodder', 'synth'}
MAX_K = 6

# 伺服器（UID 第一碼）與遊戲伺服器時間的時差（固定時差，不跟夏令時間）。公開數據的「日」以各伺服器的 0 點切。
REGION_OFFSET = {'cn': 8, 'asia': 8, 'tw': 8, 'us': -5, 'eu': 1}
_REGION_BY_DIGIT = {'1': 'cn', '2': 'cn', '5': 'cn', '6': 'us', '7': 'eu', '8': 'asia', '9': 'tw'}


def region_of(uid):
    """UID → 伺服器代碼；看不出來（例如 10 位數 UID、代號）回傳 None。工具與伺服器共用。"""
    if isinstance(uid, str) and len(uid) == 9 and uid.isdigit():
        return _REGION_BY_DIGIT.get(uid[0])
    return None


def game_day(hour_utc, region):
    """UTC 時間 → 該伺服器時間的日期（date）。不知道伺服器時當作 UTC+8（大部分伺服器）。"""
    return (hour_utc + timedelta(hours=REGION_OFFSET.get(region, 8))).date()

_ks_cache = {}


def possible_ks(stat, value):
    """這個數值可能是幾次命中（含初始）組成的；空集合＝不可能。"""
    key = (stat, round(float(value), 4))
    if key in _ks_cache:
        return _ks_cache[key]
    tiers, out = TIERS[stat], set()
    for k in range(1, MAX_K + 1):
        tol = (0.05 if stat in PCT else 0.5) + 0.006 * k   # 表中檔位已四捨五入，留一點誤差（與 engine.js 相同）
        for combo in combinations_with_replacement(range(4), k):
            if abs(sum(tiers[t] for t in combo) - value) <= tol:
                out.add(k)
                break
    _ks_cache[key] = out
    return out


def expected_total(init_subs, level):
    """等級 level 時四個詞條命中次數（含初始、含未激活的第 4 詞條）的總和。"""
    ups = level // 4
    return 4 + ups if init_subs == 4 else 3 + max(1, ups)


class Bad(ValueError):
    """格式錯誤：整包拒收（422）。"""


def _need(cond, msg):
    if not cond:
        raise Bad(msg)


def check_subs_shape(subs, name):
    _need(isinstance(subs, list) and len(subs) == 4, f'{name} 要有 4 個副詞條')
    seen = set()
    for s in subs:
        _need(isinstance(s, dict) and s.get('stat') in SUBS, f'{name} 的詞條 id 不合法')
        _need(isinstance(s.get('value'), (int, float)) and s['value'] > 0, f'{name} 的數值不合法')
        _need(isinstance(s.get('pending', False), bool), f'{name} 的 pending 不合法')
        seen.add(s['stat'])
    _need(len(seen) == 4, f'{name} 的詞條重複')


def check_item(item, kind):
    """強化、重塑只分析副詞條命中，套裝／部位／主詞條可以不知道（null）；取得、消耗一定要有。"""
    _need(isinstance(item, dict), 'item 不合法')
    opt = kind in ('enhance', 'reshape')
    _need(isinstance(item.get('set'), int) or (opt and item.get('set') is None), 'item.set 要是套裝 id')
    _need(item.get('slot') in SLOTS or (opt and item.get('slot') is None), 'item.slot 不合法')
    _need(item.get('main') in MAINS or (opt and item.get('main') is None), 'item.main 不合法')
    _need(item.get('rarity') == 5, '目前只收五星')
    _need(item.get('init_subs') in (3, 4, None), 'item.init_subs 要是 3、4 或 null（不知道）')
    _need(isinstance(item.get('elixir', False), bool), 'item.elixir 不合法')


def _level(x, name):
    _need(isinstance(x, int) and 0 <= x <= 20, f'{name} 要是 0～20')
    return x


def check_record(r):
    """格式檢查（不過就拒收整包）。回傳正規化後的 data（kind 專屬欄位）。"""
    _need(isinstance(r, dict), '紀錄格式不合法')
    _need(isinstance(r.get('rid'), str) and 0 < len(r['rid']) <= 64, 'rid 不合法')
    _need(r.get('kind') in KINDS, 'kind 不合法')
    _need(isinstance(r.get('order'), int) and r['order'] >= 0, 'order 不合法')
    _need(isinstance(r.get('art'), str) and 0 < len(r['art']) <= 64, 'art 不合法')
    k = r['kind']
    check_item(r.get('item'), k)
    if k == 'acquire':
        _need(r.get('source') in SOURCES, 'source 不合法')
        _need(r.get('batch') is None or (isinstance(r['batch'], str) and len(r['batch']) <= 64), 'batch 不合法')
        check_subs_shape(r.get('subs'), 'subs')
        return {'source': r['source'], 'batch': r.get('batch'), 'subs': r['subs'], 'level': _level(r.get('level', 0), 'level')}
    if k == 'consume':
        _need(r.get('use') in USES, 'use 不合法')
        check_subs_shape(r.get('subs'), 'subs')
        return {'use': r['use'], 'subs': r['subs'], 'level': _level(r.get('level', 0), 'level')}
    check_subs_shape(r.get('before'), 'before')
    check_subs_shape(r.get('after'), 'after')
    if k == 'enhance':
        return {'level_from': _level(r.get('level_from'), 'level_from'), 'level_to': _level(r.get('level_to'), 'level_to'),
                'before': r['before'], 'after': r['after']}
    # reshape
    pair = r.get('pair')
    _need(isinstance(pair, list) and len(pair) == 2 and len(set(pair)) == 2 and all(p in SUBS for p in pair), 'pair 不合法')
    _need(r.get('guarantee') in (2, 3, 4), 'guarantee 要是 2～4')
    _need(r.get('kept') in ('original', 'result'), 'kept 不合法')
    _need(isinstance(r.get('dust', 1), int), 'dust 不合法')
    return {'before': r['before'], 'after': r['after'], 'pair': pair, 'guarantee': r['guarantee'],
            'kept': r['kept'], 'dust': r.get('dust', 1)}


def _totals(subs):
    """四個詞條命中次數總和的所有可能值；None＝有數值無法由檔位組成。"""
    ks = [possible_ks(s['stat'], s['value']) for s in subs]
    if any(not x for x in ks):
        return None
    sums = {0}
    for x in ks:
        sums = {a + b for a in sums for b in x}
    return sums


def record_init_subs(r, data):
    """檢查數值與命中總數。回傳 (flags, 推得的初始詞條數或 None)。
    item.init_subs 為 null（工具沒看到 +0 時的樣子）時，用總數推：初始三和初始四在同等級差 1 次。"""
    k = r['kind']
    if k in ('acquire', 'consume'):
        pairs = [(data['subs'], data['level'])]
    elif k == 'enhance':
        pairs = [(data['before'], data['level_from']), (data['after'], data['level_to'])]
    else:
        pairs = [(data['before'], 20), (data['after'], 20)]
    totals = [(_totals(subs), level) for subs, level in pairs]
    if any(t is None for t, _ in totals):
        return ['bad_value'], None
    given = r['item'].get('init_subs')
    fits = [n for n in (3, 4) if all(expected_total(n, lv) in t for t, lv in totals)]
    if given is not None:
        return ([] if given in fits else ['bad_total']), given
    if not fits:
        return ['bad_total'], None
    return [], fits[0] if len(fits) == 1 else None


def record_flags(r, data):
    """內容檢查（不過只標記）。"""
    k = r['kind']
    flags, init = record_init_subs(r, data)
    if r['item'].get('init_subs') is None and init is not None:
        data['init_subs_inferred'] = init
    if k == 'enhance':
        b, a = data['before'], data['after']
        same = [x['stat'] for x in b] == [x['stat'] for x in a]
        if (not same or data['level_to'] <= data['level_from']
                or any(y['value'] + 1e-9 < x['value'] for x, y in zip(b, a))):
            flags.append('bad_enhance')
    elif k == 'reshape':
        b, a = data['before'], data['after']
        stats = {x['stat'] for x in b}
        if stats != {x['stat'] for x in a} or not set(data['pair']) <= stats or any(x.get('pending') for x in b + a):
            flags.append('bad_reshape')
    return flags


DUP_FIELDS = ('level', 'level_from', 'level_to', 'subs', 'before', 'after', 'pair', 'guarantee', 'kept')


def dup_signature(uid, kind, hour, data):
    """同一個事件的指紋：UID＋種類＋小時＋詞條內容（不含套裝、來源等兩台裝置可能讀得不一樣的欄位）。
    託管帳號時兩台電腦各自記錄，正常不會記到同一件事；指紋相同代表疑似重複（例如串流畫面兩邊都在記）。
    只用在事件（取得、強化、重塑、消耗）。"""
    import hashlib
    import json
    if kind not in KINDS:
        return None
    body = {k: data.get(k) for k in DUP_FIELDS if k in data}
    for k in ('subs', 'before', 'after'):
        if isinstance(body.get(k), list):
            body[k] = [[x.get('stat'), x.get('value'), bool(x.get('pending'))] for x in body[k] if isinstance(x, dict)]
    raw = json.dumps([uid, kind, hour.strftime('%Y-%m-%dT%H'), body], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()


# ── 本地紀錄簽章（2026-12-02）─────────────────────────────
# 工具在「讀到數值、寫進本地資料庫」的那一刻，用裝置私鑰對觀察到的內容簽章（osig）。
# 只簽記錄當下就確定、之後工具不會再改的內容；UID、批次、來源、可上傳等之後會補或會改的不簽。
OBS_FIELDS = ('kind', 'hour', 'level', 'level_from', 'level_to', 'subs', 'before', 'after',
              'pair', 'guarantee', 'kept', 'dust', 'use')
OBS_PREFIX = b'sywdatalab-obs-v1|'


def observation(r):
    """上傳格式的紀錄 → 要簽章的內容（bytes）。工具簽、伺服器驗，兩邊共用這個函式。"""
    import json
    body = {k: r[k] for k in OBS_FIELDS if k in r}
    return OBS_PREFIX + json.dumps(body, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode('utf-8')


# ── 掉落摘要與漏記比例（2026-12-03）─────────────────────────
# 獲得列表上看得到這一批有幾件五星聖遺物（n）。使用者不一定每件都點開看（看到前幾件不好就不看了、
# 或開了自動上鎖發現沒鎖就跳過），所以不再要求「整批看完才採納」：看過的照收，
# 改成按月統計「有掉落、卻沒有詳細紀錄」的件數，帳號或 UID 某個月超過 MISS_RATIO 就整個月都不採納。
DROP_PREFIX = b'sywdatalab-drop-v1|'
DROP_SOURCES = {'domain', 'synth', 'stygian', 'other'}
MISS_RATIO = 0.15


def check_drop(d):
    """格式檢查。回傳正規化後的 dict。"""
    _need(isinstance(d, dict), '掉落摘要格式不合法')
    _need(isinstance(d.get('batch'), str) and 0 < len(d['batch']) <= 64, 'batch 不合法')
    _need(d.get('source') in DROP_SOURCES, 'source 不合法')
    _need(isinstance(d.get('n'), int) and 1 <= d['n'] <= 60, 'n 不合法')
    _need(isinstance(d.get('open', False), bool), 'open 不合法')
    _need(isinstance(d.get('hour'), str) and len(d['hour']) == 14 and d['hour'].endswith('Z'), 'hour 不合法')
    return {'batch': d['batch'], 'source': d['source'], 'n': d['n'], 'open': bool(d.get('open', False)), 'hour': d['hour']}


def drop_observation(d):
    """要簽章的內容（工具記錄當下簽、伺服器驗）：防止把本地的掉落件數改小。"""
    import json
    body = {k: d[k] for k in ('batch', 'source', 'n', 'hour')}
    return DROP_PREFIX + json.dumps(body, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode('utf-8')


def miss_ratio(drops, seen):
    """drops：[(batch, n)]；seen：{batch: 有詳細紀錄的件數}。回傳 (掉落總數, 漏記件數)。
    列表讀多了（點開的比列表上多）不會抵掉別批的漏記。"""
    total = sum(n for _, n in drops)
    miss = sum(max(0, n - seen.get(b, 0)) for b, n in drops)
    return total, miss
