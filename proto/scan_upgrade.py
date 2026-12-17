"""強化／重塑結果原型：從錄屏讀強化頁、重塑頁的面板快照，組成事件。

用法：python scan_upgrade.py <影片> [--fps 10] [--out ../out]
輸出：out/<影片名>.upgrade.jsonl（每行一個事件）、out/<影片名>.snaps.jsonl（所有快照，除錯用）
"""
import argparse, json, os, sys, time
import cv2
import numpy as np
from panel import (PANEL, read_panel, read_dialog, has_dialog, read_crumb, read_detail, header_orange, ws_badge, white_sweep,
                   has_choice, choice_pick, read_choice)
from stats_table import slot_id
import lang

STABLE = 15      # 灰階差超過 15 是閃光／轉場，一定不穩
TEXT_STABLE = 0.005  # 白字遮罩差 < 0.5% 算停住：背景粒子與光暈幾乎不影響白字，結果橫幅的光暈動畫中也能判定
CHECKPOINT_DELAY = 0.5   # 標題列變橘後固定等 0.5 秒：副詞條 0.3 秒內揭曉完，穩定期約 1 秒
HEADER_GAP = 0.12         # 標題列熄滅超過 0.12 秒再亮起，且距上次觸發超過 0.8 秒，才算新的一步
MIN_STEP = 0.8            # （同一步裡的金光會讓橘色消失約 0.2 秒；兩步之間最短只熄滅約 0.24 秒）
TEXT_CHANGE = 0.08  # 變動的白字佔全部白字 8% 以上，才算內容換了（重塑前後可能只差幾個數字）


def panel_thumb(frame):
    H, W = frame.shape[:2]
    rx0, rx1, ry0, ry1 = PANEL
    p = cv2.cvtColor(frame[int(ry0 * H):int(ry1 * H), int(W - rx0 * H):int(W - rx1 * H)], cv2.COLOR_BGR2GRAY)
    th = cv2.resize(p, (96, 64), interpolation=cv2.INTER_AREA)
    big = cv2.resize(p, (288, 192), interpolation=cv2.INTER_AREA)
    return th.astype(np.int16), big > 190


def valid(s):
    """排除畫面變暗、被遮住的半成品快照。"""
    lv = s['main']['level']
    if lv is None:
        return False
    if lv >= 4 and len(s['subs']) != 4:
        return False          # +4 以上一定有 4 條副詞條
    counts = [x['count'] for x in s['subs']]
    if None in counts:
        return False
    if s['banner'] is not None:
        return True           # 橫幅：副詞條可能還沒揭曉，見 settled()
    return settled(s)


def settled(s, init3=None):
    """命中次數合計與等級吻合：每 4 級命中 1 次，初始 3 詞條少 1（解鎖不算命中）。
    結果橫幅剛出現時副詞條還是舊值，命中的那條要等動畫揭曉才更新，這時合計會少 1。
    init3 未知時兩種都接受。"""
    lv = s['main']['level']
    counts = [x['count'] for x in s['subs']]
    if lv is None or None in counts:
        return False
    ok = {lv // 4 - 1} if init3 else ({lv // 4} if init3 is False else {lv // 4, lv // 4 - 1})
    return sum(counts) in ok


def true_level(s, init3=None):
    """等級一律由主詞條數值反查。橫幅的主詞條是「這一步的舊值 → 新值」，新值就是升到的等級；
    橫幅標題的「+N」不是升到的等級（例如標題 +16、主詞條 38.7% → 46.6% 是 +16 → +20）。"""
    return s['main']['level']


def ident(s):
    """同一件聖遺物：前三條副詞條種類與順序（第 4 條可能是強化時才解鎖）。"""
    # 不含主詞條：百分比主詞條從數值猜不出是生命還是攻擊（範圍相同），詳情頁與強化頁會對不上
    return tuple(x['stat'] for x in s['subs'][:3])


def sub_sig(s):
    return tuple((x['stat'], x['value'], x['count']) for x in s['subs'])


def fill_left(left, page):
    """選擇畫面左邊（重塑前）圓圈沒讀到的列：同一列重塑頁讀到的命中次數（詞條、數值都一樣才用），否則用數值的唯一拆法。
    （2026-12-16：左邊暴擊傷害 31.1 圓圈讀成 None，重塑頁讀到 4，結果被當成 0，總命中 1 → 5 被標成可疑）"""
    out = []
    for i, x in enumerate(left):
        if x['count'] is None and x['stat']:
            x = dict(x)
            p = page[i] if page and len(page) == len(left) else None
            if p and p['stat'] == x['stat'] and p['count'] is not None and abs(p['value'] - x['value']) < 0.05:
                x['count'] = p['count']
            elif len(x.get('k') or []) == 1:
                x['count'] = x['k'][0] - 1
        out.append(x)
    return out


def fill_hidden(s, ref):
    """名稱被遮住、或圓圈讀不到（命中次數未知）的列：
    名稱依位置沿用 ref（同一件的上一個狀態）；命中次數用數值的唯一拆法，否則沿用 ref 再看數值有沒有變大。"""
    from stats_table import decompose
    for i, x in enumerate(s['subs']):
        if i >= len(ref['subs']):
            continue
        r = ref['subs'][i]
        if x['stat'] is None:
            x['stat'] = r['stat']
            x['k'] = decompose(x['stat'], x['value'])
        if x['count'] is None:
            if len(x.get('k') or []) == 1:
                x['count'] = x['k'][0] - 1
            elif r.get('count') is not None and r['stat'] == x['stat']:
                x['count'] = r['count'] + (1 if x['value'] > r['value'] + 1e-9 else 0)


def plausible(s, prev):
    """逐步資料的合理性：等級不能往回走、命中次數不能變少、命中合計要和等級大致相符。
    1080p 下標題列與主詞條的小字偶爾讀錯（例如 +4 讀成 +11），這種讀數丟掉。"""
    lv = s['level']
    counts = [x['count'] for x in s['subs'] if x['count'] is not None]
    if lv is None or lv > 20:
        return False
    if counts and sum(counts) > lv // 4:
        return False
    if counts and len(counts) == len(s['subs']) and sum(counts) < lv // 4 - 2:
        return False      # 少於「3 詞條＋尚未揭曉」能解釋的範圍
    if prev is not None:
        if lv < prev['level']:
            return False
        pc = {x['stat']: x['count'] for x in prev['subs'] if x['count'] is not None}
        if any(x['count'] is not None and x['stat'] in pc and x['count'] < pc[x['stat']] for x in s['subs']):
            return False
    return True




def shots_of(*items):
    """這些快照／確認框／選擇畫面讀自哪幾張保留的截圖（2026-12-08 起強化、重塑紀錄也對應截圖，主畫面「截圖」按鈕看得到）。"""
    return [x['shot'] for x in items if x and x.get('shot')]


def main_name(*snaps):
    """快照裡讀到的主詞條名稱 id（第一個讀得到的）。2026-12-06 以前事件沒有帶主詞條，只經過強化／重塑的聖遺物主詞條都是空的。"""
    for s in snaps:
        m = (s or {}).get('main') or {}
        if m.get('name_id'):
            return m['name_id']
    return None


def assemble(items):
    """items：依時間排序的快照與確認框。回傳事件列表。"""
    events = []
    enh_base, enh_seq = None, []
    rs_base, rs_pending = None, None

    def close_enhance():
        nonlocal enh_base, enh_seq
        if enh_base and enh_seq:
            init3 = enh_base['init3']
            after = max(enh_seq, key=lambda s: (s['level'], s['tab'] == 'detail', settled(s, init3), s['banner'] is None, s['t']))
            # 沒看到「待激活」時，以強化後的最終狀態確認初始詞條數
            if not enh_base['pending_seen'] and after['level'] >= 4 and settled(after):
                enh_base['init3'] = sum(x['count'] for x in after['subs']) == after['level'] // 4 - 1
            events.append({
                'type': 'enhance', 't': enh_base['t'], 't_end': after['t'], 'artifact': enh_base['crumb'] or after['crumb'],
                'main_name': main_name(enh_base, after, *enh_seq),
                'shots': shots_of(enh_base, *enh_seq),
                'init_subs': 3 if enh_base['init3'] else 4,
                'from_level': enh_base['level'], 'to_level': after['level'],
                # 最後停在橫幅而不是強化後的頁面：可能還有之後的門檻沒拍到
                'ended_on_page': after['banner'] is None or after['level'] == 20,
                'before': enh_base['subs'], 'after': after['subs'],
                'after_source': after['tab'] if after['banner'] is None else 'banner',
                # 橫幅多半拍到「副詞條尚未揭曉」的瞬間：那時的命中次數是上一個門檻的狀態
                'steps': [{'level': s['level'], 'state_level': s['level'] if settled(s, enh_base['init3']) else s['level'] - 4,
                           'subs': s['subs']} for s in enh_seq if s['banner'] is not None or s.get('step')],
                'consistent': settled(after, enh_base['init3']),
            })
        enh_base, enh_seq = None, []

    last_detail = {}   # 每件最近一次的詳情頁快照（看有沒有「待激活」）

    def set_base(s):
        nonlocal enh_base
        lv = s['main']['level']
        d = last_detail.get(ident(s))
        pend = any(x.get('pending') for x in s['subs']) or bool(d and d['main']['level'] == 0 and any(x.get('pending') for x in d['subs']))
        s['pending_seen'] = pend
        # 有「待激活」一定是 3 詞條；沒看到時先當 4 詞條（+0 只讀到 3 列除外），強化結束再確認
        total = sum((x['count'] or 0) for x in s['subs'])
        # 3 詞條：看到「待激活」、+0 只有 3 列、或 +4 以上命中合計比等級應有的少 1（解鎖那次不算命中）
        s['init3'] = pend or (lv == 0 and len(s['subs']) == 3) or (lv >= 4 and total == lv // 4 - 1)
        s['level'] = lv
        enh_base = s

    def reshape_event(base, result, t_end, kept, source):
        pair = rs_pending['pair'] if rs_pending else []
        from_marks = False
        if not rs_pending and marks is not None and len(base['subs']) == 4:
            # 沒讀到確認框（一閃而過）：用重塑頁最後一次的選取圖示，對應重塑前的副詞條順序
            pair = [base['subs'][i]['stat'] for i in marks['rows']]
            from_marks = None not in pair
            if not from_marks:
                pair = []
        hits = sum((x['count'] or 0) for x in result['subs'] if x['stat'] in pair)
        ev = {'type': 'reshape', 't': base['t'], 't_end': t_end, 'artifact': base.get('crumb'), 'main_name': main_name(base, result),
              'shots': shots_of(base, rs_pending, result),
              'pair': pair, 'dust': rs_pending['dust'] if rs_pending else None, 'guarantee': base.get('guarantee'),
              'before': base['subs'], 'after': result['subs'], 'pair_hits': hits, 'kept': kept,
              'source': source, 'warnings': []}
        if from_marks:
            ev['pair_from'] = 'marks'
        elif not rs_pending:
            ev['warnings'].append('沒讀到重塑確認框（選了哪兩條未知）')
        if ev['guarantee'] and hits < ev['guarantee']:
            ev['warnings'].append(f'選中兩條共命中 {hits} 次，少於保底 {ev["guarantee"]}')
        tb = sum(x['count'] or 0 for x in base['subs'])
        ta = sum(x['count'] or 0 for x in result['subs'])
        if tb != ta:
            ev['warnings'].append(f'重塑前後總命中次數不同（{tb} → {ta}）')
        events.append(ev)
        return ev

    choice_ev = None   # 由選擇畫面組成、還在等重塑頁佐證「選了哪邊」的事件
    marks = None       # 重塑頁最後一次的選取圖示（選了哪兩列）


    for it in items:
        if it['kind'] == 'reshape_confirm':
            rs_pending = it
            continue
        if it['kind'] == 'reshape_marks':
            marks = it
            continue
        if it['kind'] == 'reshape_choice':
            # 選擇畫面：左＝原本、右＝重塑結果。不論最後選哪邊都記一筆（只記採用的會造成選擇偏差，計畫書 3.3）
            close_enhance()
            left, right = it.get('left'), it.get('right')
            if right and len(right['subs']) == 4 and all(x['stat'] for x in right['subs']):
                base = dict(rs_base or {}, t=(rs_base or it)['t'])
                if left and len(left['subs']) == 4:
                    base['subs'] = fill_left(left['subs'], (rs_base or {}).get('subs'))   # 選擇畫面左邊有圓圈命中數，比重塑頁可靠
                if choice_ev is not None and 'subs' in base and choice_ev['_sig'] == {'original': sub_sig(base), 'result': sub_sig(right)}:
                    # 同一個選擇畫面讀到第二次（2026-12-16：先「未看到選了哪邊」、0.5 秒後「維持原狀」，存成兩筆）：
                    # 併進前一筆，只補上選了哪邊
                    kept = {'left': 'original', 'right': 'result'}.get(it.get('pick'))
                    if kept and not choice_ev['kept']:
                        choice_ev['kept'] = kept
                        choice_ev['warnings'] = [w for w in choice_ev['warnings'] if w != '沒看到選了哪一邊']
                    choice_ev['shots'] += shots_of(it)
                    continue
                if 'subs' in base:
                    base.setdefault('crumb', None)
                    kept = {'left': 'original', 'right': 'result'}.get(it.get('pick'))
                    choice_ev = reshape_event(base, right, it['t'], kept, 'choice')
                    choice_ev['shots'] += shots_of(it)
                    choice_ev['_sig'] = {'original': sub_sig(base), 'result': sub_sig(right)}
                    if kept is None:
                        choice_ev['warnings'].append('沒看到選了哪一邊')
                    rs_pending = None
            continue
        if it['kind'] != 'snap':
            continue
        s = it
        if s['tab'] == 'detail':
            last_detail[ident(s)] = s
            # 退出強化後的詳情頁：同一件、等級不低於最後一個橫幅，就是強化後的最終狀態（也用來佐證橫幅）
            if enh_base is not None and enh_seq and ident(s) == ident(enh_base) and s['main']['level'] >= enh_seq[-1]['level']:
                s['level'] = s['main']['level']
                ref = max((x for x in enh_seq if x['banner'] is not None), key=lambda x: (x['level'], settled(x)), default=enh_base)
                last = {x['stat']: x for x in ref['subs']}
                for x in s['subs']:   # 詳情頁沒有圓圈：數值只有一種拆法就用它；否則沿用上一個狀態，數值變大的那條 +1
                    p = last.get(x['stat'])
                    if len(x['k']) == 1:
                        x['count'] = x['k'][0] - 1
                    elif p is not None and p['count'] is not None:
                        x['count'] = p['count'] + (1 if x['value'] > p['value'] + 1e-9 else 0)
                if not settled(s, enh_base['init3']):
                    s['warn'] = '詳情頁推得的命中次數與等級不吻合'
                enh_seq.append(s)
            close_enhance()
            continue
        if s['tab'] == 'enhance':
            rs_base = None
            if any(x['stat'] is None or x['count'] is None for x in s['subs']):
                if enh_base is None:
                    continue
                fill_hidden(s, enh_seq[-1] if enh_seq else enh_base)
            same = enh_base is not None and ident(s) == ident(enh_base)
            if same:
                s['level'] = true_level(s, enh_base['init3'])
            higher = same and s['level'] > enh_base['level']
            if not same:
                close_enhance()
                if s['banner'] is None:
                    set_base(s)       # 強化前的穩定頁面
            elif higher and not plausible(s, enh_seq[-1] if enh_seq else enh_base):
                pass                  # 讀錯的逐步讀數（等級往回、命中變少、與等級不符），丟掉
            elif higher:
                if enh_seq and enh_seq[-1]['banner'] is not None and enh_seq[-1]['level'] == s['level']:
                    if settled(s, enh_base['init3']) or not settled(enh_seq[-1], enh_base['init3']):
                        # 同一門檻讀到兩次：留命中已揭曉的那次。換成強化後的頁面時仍算這個門檻的結果
                        # （2026-12-11：+0→+15 橫幅的第 4 條名稱沒讀到，被頁面取代後這次強化變成 0 個門檻）
                        s['step'] = True
                        enh_seq[-1] = s
                else:
                    enh_seq.append(s) # 門檻橫幅，或強化後的頁面
                if s['banner'] is None and settled(s, enh_base['init3']):
                    close_enhance()
                    set_base(s)       # 強化後的頁面也是下一次強化的起點
                # 合計少 1 的頁面＝副詞條尚未揭曉的過場，不結束事件
            elif s['banner'] is None and not enh_seq and len(s['subs']) >= len(enh_base['subs']):
                set_base(s)           # 同一件、等級沒變：更新起點（只在詞條讀得一樣完整時）
        else:  # reshape
            close_enhance()
            if choice_ev is not None:
                # 選擇畫面之後的重塑頁＝最後留下的狀態，用來佐證選了哪邊
                sig = sub_sig(s)
                seen = next((k for k, v in choice_ev['_sig'].items() if v == sig), None)
                if seen and choice_ev['kept'] and seen != choice_ev['kept']:
                    choice_ev['warnings'].append(f"選鈕顯示 {choice_ev['kept']}，之後的頁面卻是 {seen}")
                if seen:
                    choice_ev['kept'] = seen
                if not choice_ev.get('artifact'):
                    choice_ev['artifact'] = s['crumb']
                choice_ev['shots'] += shots_of(s)     # 重塑後的頁面（佐證選了哪邊）
                if seen or choice_ev['kept']:
                    choice_ev['warnings'] = [w for w in choice_ev['warnings'] if w != '沒看到選了哪一邊']
                choice_ev.pop('_sig')
                choice_ev = None
            elif rs_pending and rs_base and ident(s) == ident(rs_base) and sub_sig(s) != sub_sig(rs_base):
                # 沒讀到選擇畫面的備援：只看得到「採用」的結果（維持原狀的會漏掉）
                ev = reshape_event(rs_base, s, s['t'], 'result', 'page')
                ev['artifact'] = ev['artifact'] or s['crumb']
                ev['warnings'].append('沒讀到選擇畫面（由重塑後頁面推得）')
                rs_pending = None
            rs_base = s
    close_enhance()
    if choice_ev is not None:
        choice_ev.pop('_sig', None)
    # 路徑（部位／名稱）沒讀到時，用之後的詳情頁（+20 後自動跳回）補名稱
    details = [s for s in items if s.get('kind') == 'snap' and s.get('tab') == 'detail' and s.get('name')]
    for ev in events:
        if not ev.get('artifact'):
            d = next((s for s in details if s['t'] >= ev['t']), None)
            if d:
                zh = lang.canonical_slot(d.get('slot'))   # 事件裡的「部位/名稱」一律用簡中部位名
                ev['artifact'] = f"{zh}/{d['name']}" if zh else d['name']
    return events


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('video')
    ap.add_argument('--fps', type=float, default=10)
    ap.add_argument('--start', type=float, default=0)
    ap.add_argument('--end', type=float, default=1e9)
    ap.add_argument('--out', default=os.path.join(os.path.dirname(__file__), '..', 'out'))
    ap.add_argument('--lang', default=lang.DEFAULT, choices=lang.codes(), help='遊戲介面語言（辨識模型）')
    a = ap.parse_args()
    base = os.path.splitext(os.path.basename(a.video))[0]
    os.makedirs(a.out, exist_ok=True)
    ocr = lang.make_ocr(a.lang, intra_op_num_threads=4, inter_op_num_threads=1)

    cap = cv2.VideoCapture(a.video)
    vfps = cap.get(cv2.CAP_PROP_FPS) or 60
    step = max(1, round(vfps / a.fps))
    cap.set(cv2.CAP_PROP_POS_FRAMES, int(a.start * vfps))
    idx0 = int(a.start * vfps)
    idx, prev, last_mask, dialog_done, retry_at = -1, None, None, False, 0
    last_ho, last_onset, checkpoint_at, cp_tries = -1e9, -1e9, None, 0

    def snapshot(frame, t, checkpoint=False, panel_only=False):
        nonlocal n_ocr
        n_ocr += 1
        s = read_panel(ocr, frame)
        hidden = s and any(x['stat'] is None for x in s['subs'])
        if checkpoint and hidden and s['main'] and s['main']['level'] is not None and len(s['subs']) == 4:
            pass   # 檢查點：有列被提示框遮住也先收下，組事件時依位置補名稱
        elif not s or not s['main'] or len(s['subs']) < 3 or hidden or not valid(s):
            s = None if (checkpoint or panel_only) else read_detail(ocr, frame)
            if not s or len(s['subs']) < 3:
                return None
        crumb = read_crumb(ocr, frame)  # 打開素材格子時路徑會被遮住，只當顯示用
        crumb = crumb if slot_id(crumb) else None
        s.update(kind='snap', t=t, crumb=crumb, checkpoint=checkpoint)
        last_snap = next((i for i in reversed(items) if i['kind'] == 'snap'), None)
        if last_snap and (last_snap['tab'], last_snap['banner'], sub_sig(last_snap)) == (s['tab'], s['banner'], sub_sig(s)):
            return s  # 跟上一張一樣（例如重塑頁點選詞條時外框變了）
        items.append(s)
        subs = ' '.join(f"{x['stat']}={x['value']}({x['count']})" for x in s['subs'])
        tag = ('檢查點+' if checkpoint else '標題+') + str(s['banner']) if s['banner'] is not None else s['tab']
        print(f"{t:7.2f}s  {tag:<8} {crumb or s.get('name')}  Lv{s['main']['level']}  {subs}")
        return s

    items, n_ocr, t0 = [], 0, time.time()
    n_seen = 0
    # ── 分層狀態機 ─────────────────────────────────────────────
    # outside：每 0.5 秒看一次左上角 W/S 圖示，不做 OCR
    # page   ：強化／重塑頁，每秒 10 次像素檢查；畫面穩定且內容換了才 OCR（強化前狀態、重塑頁、確認框）
    # burst  ：標題列變橘後每一幀都檢查，挑「沒有白條、文字穩定」的幀 OCR，直到讀到完整結果
    # exit   ：W/S 圖示消失 3 秒（打開素材格子時也會暫時消失）才算離開；離開時若這次有強化，讀一次跳回的詳情頁
    state, last_badge, session_steps, exit_until = 'outside', -1e9, 0, None
    choice = None
    burst_start, burst_tries, burst_last_try, burst_prev_mask, burst_best = None, 0, -1e9, None, None
    step_out, step_page = max(1, round(vfps / 2)), max(1, round(vfps / a.fps))
    while True:
        if not cap.grab():
            break
        idx += 1
        t = round((idx + idx0) / vfps, 3)
        if t > a.end:
            break
        every = 1 if state == 'burst' else (step_page if state in ('page', 'exit') else step_out)
        if idx % every:
            continue
        ok, frame = cap.retrieve()
        if not ok:
            break
        n_seen += 1
        badge = ws_badge(frame)
        if badge:
            last_badge = t

        if state == 'outside':
            if badge:
                state = 'page'
                print(f"{t:7.2f}s  ── 進入強化／重塑頁")
            continue

        if state == 'exit':
            if badge:
                state = 'page'
                continue
            th, mask = panel_thumb(frame)
            stable = prev is not None and (prev[1] != mask).mean() < TEXT_STABLE and mask.mean() > 0.002
            prev = (th, mask)
            if stable and session_steps:
                s = read_detail(ocr, frame); n_ocr += 1
                if s and len(s['subs']) >= 3:
                    s.update(kind='snap', t=t, crumb=None, checkpoint=False)
                    items.append(s)
                    print(f"{t:7.2f}s  detail   {s.get('name')}  Lv{s['main']['level']}  " + ' '.join(f"{x['stat']}={x['value']}({x['count']})" for x in s['subs']))
                    session_steps = 0
            if t > exit_until or not session_steps:
                state = 'outside'
                print(f"{t:7.2f}s  ── 離開")
            continue

        ho = header_orange(frame)
        th, mask = panel_thumb(frame)

        if state == 'burst':
            # 結束條件：讀到完整結果、或標題列熄滅超過 0.3 秒（下一步／離開）、或超過 2 秒
            if (t - last_ho > 0.3) or (t - burst_start > 2.0):
                if burst_best is None:
                    print(f"{t:7.2f}s  檢查點：顯示期間都讀不到完整結果（試了 {burst_tries} 次；+20 這步沒有穩定期屬正常，由詳情頁補）")
                state = 'page'
                prev = (th, mask)
                continue
            if ho:
                if t - last_ho > HEADER_GAP and t - burst_start > MIN_STEP:
                    # 上一步還沒讀到就接著下一步（兩步之間標題列只熄滅約 0.24 秒）
                    if burst_best is None:
                        print(f"{t:7.2f}s  檢查點：上一步顯示期間讀不到完整結果")
                    burst_start, burst_tries, burst_last_try, burst_prev_mask, burst_best = t, 0, -1e9, None, None
                    last_onset = t
                    session_steps += 1
                    print(f"{t:7.2f}s  觸發（標題列變橘）→ 全速")
                last_ho = t
            clean = (burst_prev_mask is not None and (burst_prev_mask != mask).mean() < 0.006 and not white_sweep(frame))
            # 優先挑乾淨的幀；0.8 秒後還沒讀到就每 0.15 秒直接試
            cand = ho and t - burst_start >= 0.25 and (
                (clean and t - burst_last_try >= 0.1) or (t - burst_start >= 0.8 and t - burst_last_try >= 0.15))
            burst_prev_mask = mask
            if cand and burst_best is None:
                burst_tries += 1
                burst_last_try = t
                s = snapshot(frame, t, checkpoint=True)
                hidden = s and any(x['stat'] is None or x['count'] is None for x in s['subs'])
                # 收下的條件：命中合計與等級吻合（已全部揭曉）；有被遮住的列則先收下，組事件時再補
                if s and (hidden or settled(s)):
                    burst_best = s
                    last_mask = mask
            continue

        # state == 'page'
        if ho:
            if t - last_ho > HEADER_GAP and t - last_onset > MIN_STEP:
                state, burst_start, burst_tries, burst_last_try, burst_prev_mask, burst_best = 'burst', t, 0, -1e9, None, None
                last_onset = t
                session_steps += 1
                print(f"{t:7.2f}s  觸發（標題列變橘）→ 全速")
            last_ho = t
            prev = (th, mask)
            continue
        if has_choice(frame):
            # 重塑選擇畫面（背景變暗）：讀兩個面板一次，之後每幀看選鈕
            if choice is None:
                choice = {'kind': 'reshape_choice', 't': t, 'left': None, 'right': None, 'pick': None, 'tries': 0}
                items.append(choice)
            elif choice['right'] is None and choice['tries'] < 3:
                choice['tries'] += 1
                choice.update(read_choice(ocr, frame)); n_ocr += 1
                for k in ('left', 'right'):
                    v = choice[k]
                    print(f"{t:7.2f}s  選擇畫面{'左' if k == 'left' else '右'} " + (' '.join(f"{x['stat']}={x['value']}({x['count']})" for x in v['subs']) if v else '讀不到'))
            p = choice_pick(frame)
            if p:
                choice['pick'] = p
            prev = (th, mask)
            continue
        if choice is not None:
            print(f"{t:7.2f}s  選擇：{ {'left': '維持原狀', 'right': '採用重塑結果'}.get(choice['pick'], '未看到')}")
            choice, last_mask = None, None   # 之後的重塑頁一定再讀一次，佐證選了哪邊
        if t - last_badge > 0.3:
            # W/S 圖示消失：可能是離開（跳回詳情頁），也可能只是打開素材格子。
            # 有強化過就馬上讀第一張穩定的詳情頁（+20 後自動跳回的就是這頁）；消失滿 3 秒才算真的離開。
            stable = prev is not None and (prev[1] != mask).mean() < TEXT_STABLE and mask.mean() > 0.002
            prev = (th, mask)
            if stable and session_steps and t >= retry_at:
                d = read_detail(ocr, frame); n_ocr += 1
                if d and len(d['subs']) >= 3:
                    d.update(kind='snap', t=t, crumb=None, checkpoint=False)
                    items.append(d)
                    print(f"{t:7.2f}s  detail   {d.get('name')}  Lv{d['main']['level']}  " + ' '.join(f"{x['stat']}={x['value']}({x['count']})" for x in d['subs']))
                    session_steps = 0
                else:
                    retry_at = t + 0.3
            if t - last_badge > 3.0:
                state = 'outside'
                print(f"{t:7.2f}s  ── 離開")
            continue
        stable = (prev is not None and np.abs(prev[0] - th).mean() < STABLE
                  and (prev[1] != mask).mean() < TEXT_STABLE and mask.mean() > 0.002)
        prev = (th, mask)
        if not stable:
            dialog_done = False
            continue
        if has_dialog(frame):
            if not dialog_done:
                d = read_dialog(ocr, frame)
                d['t'] = t
                items.append(d)
                dialog_done = True
                n_ocr += 1
                if d['kind'] == 'reshape_confirm':
                    print(f"{t:7.2f}s  重塑確認  選 {d['pair']}  消耗 {d['dust']}")
            continue
        if last_mask is not None and (last_mask != mask).sum() < TEXT_CHANGE * max(1, last_mask.sum(), mask.sum()):
            continue
        if t < retry_at:
            continue
        if snapshot(frame, t, panel_only=True):
            last_mask = mask
        else:
            retry_at = t + 0.5   # 讀失敗不記成「讀過」，0.5 秒後可再試

    events = assemble(items)
    with open(os.path.join(a.out, base + '.snaps.jsonl'), 'w', encoding='utf-8') as f:
        for it in items:
            f.write(json.dumps({k: v for k, v in it.items() if k != 'raw'}, ensure_ascii=False) + '\n')
    with open(os.path.join(a.out, base + '.upgrade.jsonl'), 'w', encoding='utf-8') as f:
        for e in events:
            f.write(json.dumps(e, ensure_ascii=False) + '\n')
    print('\n事件：', file=sys.stderr)
    for e in events:
        fmt = lambda subs: ' '.join(f"{x['stat']}{x['value']}({x['count']})" for x in subs)
        if e['type'] == 'enhance':
            print(f"  {e['t']:7.2f}s 強化 {e['artifact']} {e['init_subs']}詞 +{e['from_level']}→+{e['to_level']}{'' if e['ended_on_page'] else '?'}  {fmt(e['before'])}  →  {fmt(e['after'])}  門檻橫幅 {[x['level'] for x in e['steps']]}", file=sys.stderr)
        else:
            print(f"  {e['t']:7.2f}s 重塑 {e['artifact']} 選{e['pair']} 保底{e['guarantee']} 命中{e['pair_hits']}  {fmt(e['before'])}  →  {fmt(e['after'])} {'⚠' + ';'.join(e['warnings']) if e['warnings'] else ''}", file=sys.stderr)
    print(f'{len(events)} 個事件，快照 {sum(1 for i in items if i["kind"] == "snap")}，OCR {n_ocr} 次，檢查影格 {n_seen}，耗時 {time.time() - t0:.0f} 秒', file=sys.stderr)


if __name__ == '__main__':
    main()
