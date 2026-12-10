"""產生 fixtures/expected.draft.json（之後改名成 expected.json）（每張畫面用它的語言模型讀一次）。結果要對照畫面人工確認後才留下。
用法：python tests/gen_expected.py"""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import screens  # noqa: E402
import lang  # noqa: E402

ocrs = {}
out = {}
for code, name, path in screens.fixtures():
    if code not in ocrs:
        ocrs[code] = lang.make_ocr(code, intra_op_num_threads=4, inter_op_num_threads=1)
    got, text = screens.read(ocrs[code], name, screens.load(path))
    out[f'{code}/{name}'] = got
    print(code, name, json.dumps(got, ensure_ascii=False), flush=True)
with open(os.path.join(screens.FIX, 'expected.draft.json'), 'w', encoding='utf-8') as f:
    json.dump(out, f, ensure_ascii=False, indent=1)
