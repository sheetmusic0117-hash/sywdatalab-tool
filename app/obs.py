"""本地紀錄 → 上傳格式的內容部分（不含聖遺物、狀態）。

記錄當下（writer，簽章用）和上傳時（uploader）都用這裡，兩邊算出來的內容才會一模一樣，
伺服器才能用 rules.observation 重建出工具當初簽的內容（防止本地資料庫被改過，2026-12-02）。
這個檔案不能引用 cryptography 等套件：記錄端在沒有上傳功能時也要能用。
"""
from datetime import datetime, timedelta, timezone

KIND_MAP = {'synth_consume': 'consume', 'enhance_fodder': 'consume', 'bag_view': 'view'}


def parse_iso(s):
    return datetime.strptime(s, '%Y-%m-%dT%H:%M:%SZ')


def local_to_utc(d):
    """本地資料庫存的是本地時間（無時區），換成 UTC。"""
    return d.astimezone(timezone.utc).replace(tzinfo=None)


def record_time(at_hour, payload):
    """紀錄的實際時間（UTC）。新紀錄有 utc（記錄當下換算）；舊紀錄只有本地時間 at（用目前的時區換算），
    更舊的只有到小時，取那一小時的中間。"""
    if isinstance(payload, dict) and payload.get('utc'):
        try:
            return parse_iso(payload['utc'])
        except ValueError:
            pass
    at = payload.get('at') if isinstance(payload, dict) else None
    if at:
        try:
            return local_to_utc(datetime.fromisoformat(at))
        except ValueError:
            pass
    return local_to_utc(datetime.strptime(at_hour, '%Y-%m-%d %H:%M') + timedelta(minutes=30))


def up_kind(kind):
    k = KIND_MAP.get(kind, kind)
    return k if k in ('acquire', 'consume', 'enhance', 'reshape', 'view') else 'other'


def subs(xs):
    return [{'stat': x['stat'], 'value': x['value'], 'pending': bool(x.get('pending'))}
            for x in (xs or []) if isinstance(x, dict) and x.get('stat') and isinstance(x.get('value'), (int, float))]


def content(kind, at_hour, lf, lt, note, p):
    """→ (內容 dict, UTC 時間)。內容含 kind、hour 與各種類的數值欄位。"""
    t = record_time(at_hour, p)
    k = up_kind(kind)
    r = {'kind': k, 'hour': t.strftime('%Y-%m-%dT%HZ')}
    if k == 'acquire':
        src = note if note in ('domain', 'synth', 'elixir', 'stygian') else 'other'
        r.update(source=src, batch=p.get('batch'), subs=subs(p.get('subs')), level=lt or 0)
    elif k == 'consume':
        r.update(use='synth' if kind == 'synth_consume' else 'fodder', subs=subs(p.get('subs')), level=lt or 0)
    elif k == 'enhance':
        r.update(level_from=lf, level_to=lt, before=subs(p.get('before')), after=subs(p.get('after')))
    elif k == 'reshape':
        r.update(before=subs(p.get('before')), after=subs(p.get('after')), pair=p.get('pair'),
                 guarantee=p.get('guarantee'), kept=p.get('kept'), dust=p.get('dust') or 1)
    else:
        r.update(subs=subs(p.get('subs')), level=lt or 0)
    return r, t
