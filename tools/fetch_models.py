"""下載語言包要用的 OCR 辨識模型到 proto/lang/models/（不進 git；打包時 build_dist.py 放進執行環境）。

每個語言包的 ocr.rec_model 指定檔名，rec_model_url／rec_model_sha256 指定來源與雜湊（RapidOCR 官方轉好的 ONNX）。
簡中用 RapidOCR 內建的模型，不用下載。

用法：python tools/fetch_models.py           已有且雜湊相符的檔案略過
"""
import hashlib
import os
import sys
import urllib.request

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, os.path.join(ROOT, 'proto'))
import lang  # noqa: E402


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def main():
    os.makedirs(lang.MODEL_DIR, exist_ok=True)
    bad = 0
    for code, p in lang.PACKS.items():
        cfg = p.ocr_cfg
        name = cfg.get('rec_model')
        if not name:
            print(f'{code}：內建模型')
            continue
        dst = os.path.join(lang.MODEL_DIR, name)
        want = cfg.get('rec_model_sha256')
        if os.path.exists(dst) and (not want or sha256(dst) == want):
            print(f'{code}：{name} 已存在')
            continue
        print(f'{code}：下載 {cfg["rec_model_url"]}')
        tmp = dst + '.part'
        req = urllib.request.Request(cfg['rec_model_url'], headers={'User-Agent': 'artifact-stats-local-tool'})
        with urllib.request.urlopen(req, timeout=120) as r, open(tmp, 'wb') as f:
            while chunk := r.read(1 << 20):
                f.write(chunk)
        got = sha256(tmp)
        if want and got != want:
            os.remove(tmp)
            print(f'  雜湊不符：{got}（應為 {want}），已刪除')
            bad += 1
            continue
        os.replace(tmp, dst)
        print(f'  完成（{os.path.getsize(dst) / 1e6:.1f} MB）')
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
