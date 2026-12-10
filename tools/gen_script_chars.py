"""產生語言包的 script_chars（判斷介面語言用：這個語言才有的字），寫回 proto/lang/*.json。

簡中、繁中：用 OpenCC 找出「簡體專用字」（轉繁體會變、轉簡體不變）與「繁體專用字」（反過來），
只留預設（簡中）辨識模型字表裡有的字——判斷語言用的是它讀出來的字（見 lang.probe）。
OpenCC 只是開發時產生字表用（pip install opencc），工具本身不需要。

日文、韓文、英文等以後加語言包時，script_chars 可以直接填假名、諺文、拉丁字母；
注意簡中模型讀不出假名與諺文，那種語言要改成用自己的模型讀字再判斷（見 實作計畫.md「遊戲介面語言包」）。

用法：python tools/gen_script_chars.py
"""
import json
import os
import sys

import opencc

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, os.path.join(ROOT, 'proto'))
import lang  # noqa: E402


def charset():
    ocr = lang.make_ocr(lang.DEFAULT)
    return {c for c in ocr.text_rec.postprocess_op.character if '一' <= c <= '鿿'}


def main():
    s2t, t2s = opencc.OpenCC('s2t'), opencc.OpenCC('t2s')
    cs = charset()
    simp = sorted(c for c in cs if s2t.convert(c) != c and t2s.convert(c) == c)
    trad = sorted(c for c in cs if t2s.convert(c) != c and s2t.convert(c) == c)
    for code, chars in (('zh-Hans', simp), ('zh-Hant', trad)):
        path = os.path.join(lang.HERE, f'{code}.json')
        with open(path, encoding='utf-8') as f:
            text = f.read()
        d = json.loads(text)
        d['script_chars'] = ''.join(chars)
        # 保留原本的排版：只換掉（或加在最後）script_chars 這一行
        line = f' "script_chars": {json.dumps(d["script_chars"], ensure_ascii=False)}'
        lines = text.rstrip().rstrip('}').rstrip().splitlines()
        lines = [x for x in lines if not x.startswith(' "script_chars"')]
        lines[-1] = lines[-1].rstrip(',') + ','
        with open(path, 'w', encoding='utf-8', newline='\n') as f:
            f.write('\n'.join(lines + [line, '}']) + '\n')
        json.load(open(path, encoding='utf-8'))
        print(f'{code}：{len(chars)} 字')


if __name__ == '__main__':
    main()
