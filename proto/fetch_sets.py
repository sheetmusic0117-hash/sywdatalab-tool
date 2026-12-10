"""抓取聖遺物套裝資料與縮圖（Project Amber 公開 API，gi.yatta.moe），存到 proto/data/，之後離線使用。

- data/sets.json：套裝 id、名稱、五個部位的名稱。`name`／`pieces` 是簡中（標準寫法：資料庫與伺服器只存這個），
  `names` 是各介面語言的寫法（語言包代碼 → {name, pieces}），辨識時用來把任何語言的名稱對回簡中。
- data/icons/<id>.png：套裝縮圖（生之花圖示）；data/icons/<id>_<部位>.png：各部位圖示

用法：python fetch_sets.py          新套裝、新語言都會補上；已有的簡中名稱不變（會檢查）
"""
import json, os, sys, time, urllib.request

BASE = 'https://gi.yatta.moe/api/v2/{}/reliquary'
ICON = 'https://gi.yatta.moe/assets/UI/reliquary/{}.png'
HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, 'data')
SLOT = {'EQUIP_BRACER': 'flower', 'EQUIP_NECKLACE': 'plume', 'EQUIP_SHOES': 'sands',
        'EQUIP_RING': 'goblet', 'EQUIP_DRESS': 'circlet'}
# 語言包代碼 → API 的語言代碼（語言包見 proto/lang/）。簡中是標準寫法，放在 name／pieces
LANGS = {'zh-Hant': 'cht', 'en': 'en', 'ja': 'jp', 'ko': 'kr'}


def get(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'artifact-stats-local-tool'})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()


def detail(api_lang, sid):
    d = json.loads(get(f'{BASE.format(api_lang)}/{sid}'))['data']
    suit = {SLOT[k]: p for k, p in d.get('suit', {}).items() if k in SLOT}
    return d['name'], suit


def main():
    os.makedirs(os.path.join(DATA, 'icons'), exist_ok=True)
    path = os.path.join(DATA, 'sets.json')
    old = {}
    if os.path.exists(path):
        with open(path, encoding='utf-8') as f:
            old = {s['id']: s for s in json.load(f)}
    items = json.loads(get(BASE.format('chs')))['data']['items']
    sets = []
    for sid, v in sorted(items.items(), key=lambda kv: kv[1].get('sortOrder', 0)):
        if 5 not in v['levelList']:
            continue
        name, suit = detail('chs', sid)
        pieces = {s: p['name'] for s, p in suit.items()}
        prev = old.get(int(sid))
        if prev and (prev['name'], prev['pieces']) != (name, pieces):
            # 簡中寫法是資料庫裡的標準名稱，不能悄悄改掉
            sys.exit(f'{sid} 的簡中名稱和現有的 sets.json 不同：{prev["name"]} {prev["pieces"]} → {name} {pieces}')
        entry = {'id': int(sid), 'name': name, 'en': v.get('route'), 'pieces': pieces, 'names': {}}
        for code, api_lang in LANGS.items():
            n, s = detail(api_lang, sid)
            entry['names'][code] = {'name': n, 'pieces': {k: p['name'] for k, p in s.items()}}
            time.sleep(0.1)
        sets.append(entry)
        icon = os.path.join(DATA, 'icons', f'{sid}.png')
        if not os.path.exists(icon):
            with open(icon, 'wb') as f:
                f.write(get(ICON.format(v['icon'])))
        for s, p in suit.items():   # 各部位自己的圖示：icons/<套裝>_<部位>.png
            icon = os.path.join(DATA, 'icons', f'{sid}_{s}.png')
            if not os.path.exists(icon):
                with open(icon, 'wb') as f:
                    f.write(get(ICON.format(p['icon'])))
        print(sid, name, ' / '.join(entry['names'][c]['name'] for c in LANGS))
        time.sleep(0.2)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(sets, f, ensure_ascii=False, indent=1)
    print(len(sets), '套')


if __name__ == '__main__':
    main()
