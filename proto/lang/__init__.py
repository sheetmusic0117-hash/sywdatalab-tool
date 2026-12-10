"""遊戲介面語言包（2026-12-04）。

每個語言一個 JSON（zh-Hans.json、zh-Hant.json…），內容是畫面上會出現、辨識時要比對的遊戲文字：
詞條名稱、部位名稱、按鈕與標題的字、確認框的句型，以及這個語言要用的 OCR 辨識模型。
套裝與部位名稱不放在語言包裡，在 data/sets.json 的 names（proto/fetch_sets.py 從同一個來源抓所有語言）。

用法分兩種：
- 比對文字一律用「全部語言包的聯集」（words()、table()、pieces()）：詞彙是封閉的，聯集幾乎不會誤認，
  而且就算語言判斷錯了、或模型把繁體讀成簡體，也一樣對得上。這也是改成語言包之前的行為（簡繁都收）。
- 跟語言有關的只有兩件事：用哪個辨識模型（make_ocr，語言包沒指定就用內建的簡中模型），
  以及介面是哪個語言（probe／Detector：簡中模型讀出的字裡，各語言「專用字」各有幾個）。
存進資料庫的名稱一律是簡中（標準寫法），見 canonical_slot()、pieces()。

新增語言：照 zh-Hant.json 寫一個新檔（需要的話在 ocr.rec_model 指定模型），script_chars 填這個語言專用的字
（tools/gen_script_chars.py），fetch_sets.py 的 LANGS 加上 API 代碼。
"""
import glob
import json
import os
import re
import threading
from collections import deque

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, '..', 'data')
MODEL_DIR = os.path.join(HERE, 'models')      # 開發環境：tools/fetch_models.py 下載到這裡（不進 git）
DEFAULT = 'zh-Hans'                           # 標準寫法，也是偵測到之前的預設
BUILTIN_MODEL = 'ch_PP-OCRv4_rec_infer.onnx'  # RapidOCR 內建的辨識模型（簡中，也讀得出大部分繁體字）


class Pack:
    def __init__(self, d):
        self.code = d['code']
        self.name = d.get('label') or d['name']
        self.d = d
        self.ocr_cfg = d.get('ocr') or {}
        self.model = self.ocr_cfg.get('rec_model') or BUILTIN_MODEL   # 讀字用的辨識模型檔名
        self.script = frozenset(d.get('script_chars', ''))             # 判斷語言用：這個語言才有的字

    def words(self, key):
        return list(self.d.get('text', {}).get(key, []))

    def __repr__(self):
        return f'<Pack {self.code}>'


def _load():
    packs = {}
    for p in sorted(glob.glob(os.path.join(HERE, '*.json'))):
        with open(p, encoding='utf-8') as f:
            d = json.load(f)
        packs[d['code']] = Pack(d)
    # 預設語言排第一：聯集的順序（模糊比對同分時取前面的）與改版前一樣
    return dict(sorted(packs.items(), key=lambda kv: kv[0] != DEFAULT))


PACKS = _load()


def get(code):
    return PACKS.get(code) or PACKS[DEFAULT]


def codes():
    return list(PACKS)


def _uniq(xs):
    out = []
    for x in xs:
        if x not in out:
            out.append(x)
    return out


def words(key):
    """某類文字在所有語言的寫法（聯集，預設語言在前）。"""
    return _uniq(w for p in PACKS.values() for w in p.words(key))


def regexes(key):
    return [re.compile(r) for r in words(key)]


def table(kind):
    """'stats'／'mains'／'slots' → {id: (各語言寫法…)}，id 的順序照預設語言包。"""
    out = {}
    for p in PACKS.values():
        for k, v in p.d.get(kind, {}).items():
            out.setdefault(k, [])
            for x in (v if isinstance(v, list) else [v]):
                if x not in out[k]:
                    out[k].append(x)
    return {k: tuple(v) for k, v in out.items()}


def canonical_slot(slot):
    """部位 id → 簡中名稱（資料庫與事件的「部位/名稱」字串用這個）。"""
    return PACKS[DEFAULT].d['slots'].get(slot)


# ── 套裝與部位名稱（data/sets.json） ─────────────────────────

_sets = None


def sets():
    global _sets
    if _sets is None:
        try:
            with open(os.path.join(DATA, 'sets.json'), encoding='utf-8') as f:
                _sets = json.load(f)
        except OSError:
            _sets = []
    return _sets


def pieces():
    """{任何語言的部位名稱: (套裝 id, 部位, 簡中名稱)}。簡中排前面。"""
    out = {}
    for s in sets():
        for slot, name in s['pieces'].items():
            out[name] = (s['id'], slot, name)
    for s in sets():
        for code, n in (s.get('names') or {}).items():
            for slot, name in n.get('pieces', {}).items():
                if slot in s['pieces']:
                    out.setdefault(name, (s['id'], slot, s['pieces'][slot]))
    return out


def set_names():
    """{任何語言的套裝名稱: (套裝 id, 簡中名稱)}。"""
    out = {}
    for s in sets():
        out[s['name']] = (s['id'], s['name'])
    for s in sets():
        for n in (s.get('names') or {}).values():
            out.setdefault(n['name'], (s['id'], s['name']))
    return out


# ── 簡繁異體字 ───────────────────────────────────────────

_fold = None


def fold_map():
    """{字: 標準字}：同一個詞在兩個語言包（或兩種語言的套裝、部位名稱）裡字數相同時，逐字對齊得到的異體字（击→擊、风→風…）。
    模糊比對前把文字與詞彙都換成同一種寫法：簡中模型讀繁體畫面時常讀出簡繁混雜的字（「风元素傷害加成」），
    不換的話跟「火元素傷害加成」「風元素傷害加成」距離一樣，會誤判。"""
    global _fold
    if _fold is None:
        pairs = []
        ref = PACKS[DEFAULT]
        for p in PACKS.values():
            if p is ref:
                continue
            for kind in ('stats', 'mains', 'slots'):
                for k, v in ref.d.get(kind, {}).items():
                    pairs.append((v, p.d.get(kind, {}).get(k)))
            for st in sets():
                n = (st.get('names') or {}).get(p.code)
                if n:
                    pairs.append((st['name'], n['name']))
                    pairs += [(v, n['pieces'].get(k)) for k, v in st['pieces'].items()]
        votes = {}
        for a, b in pairs:
            if not (isinstance(a, str) and isinstance(b, str) and len(a) == len(b)):
                continue
            diff = [(x, y) for x, y in zip(a, b) if x != y]
            if len(diff) * 2 > len(a):
                continue          # 不是逐字對應的譯名（用字不同），不拿來對齊
            for x, y in diff:
                if x.isalpha() and y.isalpha() and ord(x) > 0x2e80 and ord(y) > 0x2e80:
                    votes.setdefault(x, {}).setdefault(y, 0)
                    votes[x][y] += 1
        m = {x: max(c, key=c.get) for x, c in votes.items()}
        # 兩個不同的字換成同一個字會讓詞彙裡原本不同的詞撞在一起：這種對應不用
        dup = {y for y in m.values() if list(m.values()).count(y) > 1}
        _fold = {x: y for x, y in m.items() if y not in dup}
    return _fold


def fold(text):
    m = fold_map()
    return ''.join(m.get(c, c) for c in text)


# ── 從畫面判斷介面語言 ─────────────────────────────────────

def probe(texts):
    """讀出來的文字（用預設模型讀的）→ {語言: 這個語言專用字出現幾次}。都沒有時回傳 {}。

    做法（2026-12-05 改）：簡中模型的字表簡繁都有。簡體畫面它幾乎只讀出簡體字（7 張實測畫面，繁體專用字 0 個）；
    繁體畫面讀出來簡繁混雜，但繁體專用字約是簡體專用字的 2 倍（14 張畫面＋錄影都是）。
    所以一定要用預設（簡中）模型讀的字：繁中模型的字表幾乎沒有簡化字，看簡體畫面也讀出繁體字，不能拿來判斷。
    舊做法（同一批文字行用各語言模型讀、比信心）在壓縮過的錄影上判斷錯：繁中模型讀數字（+20、11.7%）信心低，拉低平均。"""
    t = ''.join(texts)
    out = {code: sum(c in p.script for c in t) for code, p in PACKS.items()}
    return out if any(out.values()) else {}


class Detector:
    """累積最近幾次 probe() 的結果判斷介面語言：最近 AGREE 次投票都投給同一個語言才算判斷出來。
    一次投票：專用字最多的語言，至少 MIN_HITS 個、而且是第二名的 RATIO 倍以上；不然不投（None）。"""
    AGREE = 3
    MIN_HITS = 3
    RATIO = 1.5

    def __init__(self):
        self.votes = deque(maxlen=self.AGREE)
        self.lock = threading.Lock()
        self.n = 0

    def feed(self, scores):
        """scores：probe() 的結果。回傳這次投給誰（None＝不分勝負）。沒有任何專用字的不算一次。"""
        if not scores:
            return None
        ranked = sorted(scores.items(), key=lambda kv: -kv[1]) + [(None, 0)]
        (top, a), (_, b) = ranked[:2]
        vote = top if a >= self.MIN_HITS and a >= self.RATIO * b else None
        with self.lock:
            self.votes.append(vote)
            self.n += 1
        return vote

    def verdict(self):
        with self.lock:
            v = list(self.votes)
        if len(v) == self.AGREE and v[0] is not None and all(x == v[0] for x in v):
            return v[0]
        return None

    def reset(self):
        with self.lock:
            self.votes.clear()


# ── 辨識模型 ──────────────────────────────────────────────

def model_path(name):
    """模型檔位置：開發環境放 proto/lang/models/；打包版放在執行環境裡 RapidOCR 的 models 資料夾（換版不用重新下載）。"""
    if not name:
        return None
    cands = [os.path.join(MODEL_DIR, name)]
    try:
        import rapidocr_onnxruntime
        cands.append(os.path.join(os.path.dirname(rapidocr_onnxruntime.__file__), 'models', name))
    except ImportError:
        pass
    return next((p for p in cands if os.path.isfile(p)), None)


def has_model(code):
    p = get(code)
    name = p.ocr_cfg.get('rec_model')
    return not name or model_path(name) is not None


def same_model(a, b):
    """兩個語言讀字用同一個辨識模型（換語言時不用重新載入）。"""
    return get(a).model == get(b).model


def make_ocr(code=DEFAULT, log=None, **kw):
    """建立這個語言的辨識器（RapidOCR，偵測模型共用、辨識模型依語言）。回傳的物件多一個 .pack 屬性。
    模型檔不在時退回預設模型（並記在日誌），不讓工具因此停擺。"""
    from rapidocr_onnxruntime import RapidOCR
    pack = get(code)
    name = pack.ocr_cfg.get('rec_model')
    if name:
        path = model_path(name)
        if path:
            kw['rec_model_path'] = path
            if pack.ocr_cfg.get('rec_keys'):
                kw['rec_keys_path'] = model_path(pack.ocr_cfg['rec_keys'])
        elif log:
            log(f'找不到 {pack.name} 的辨識模型 {name}，先用預設模型（繁體字可能讀錯）')
    ocr = RapidOCR(**kw)
    ocr.pack = pack
    ocr.model = os.path.basename(kw.get('rec_model_path') or BUILTIN_MODEL)
    return ocr


_shared = {}
_shared_lock = threading.Lock()


def shared_ocr(code):
    """各語言一個共用的辨識器（第二意見、語言判斷用；第一次用到才載入模型）。只在讀字的背景執行緒裡用。"""
    with _shared_lock:
        if code not in _shared:
            _shared[code] = make_ocr(code, intra_op_num_threads=2, inter_op_num_threads=1)
        return _shared[code]


def second_opinion(ocr):
    """辨識器用的不是預設模型時，另一個用預設模型的辨識器（第一次用到才建立，之後重用）；已經是預設模型時回傳 None。
    獲得列表的格子名稱字小、底色雜：其他語言的模型偶爾讀錯、簡中模型反而讀得對（2026-12-04 實測繁中模型「天授之殁」「止於榮禮的緞彩」），
    五星格子的名稱對不上時再讀一次。"""
    if is_default_model(ocr):
        return None
    return shared_ocr(DEFAULT)


def is_default_model(ocr):
    return getattr(ocr, 'model', BUILTIN_MODEL) == PACKS[DEFAULT].model


def default_reader(ocr):
    """判斷語言要用預設模型讀的字（見 probe）：ocr 本身就是的話直接用，不然用共用的預設模型辨識器。"""
    return ocr if is_default_model(ocr) else shared_ocr(DEFAULT)


def of(ocr):
    """辨識器所屬的語言包（測試時直接給 RapidOCR 也可以：當成預設語言）。"""
    return getattr(ocr, 'pack', None) or PACKS[DEFAULT]
