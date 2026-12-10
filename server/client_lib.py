"""工具端要用的部分：產生裝置金鑰、簽章、計算量證明。測試也用這個。

之後工具的上傳功能直接引用（或複製）這個檔案；規則見 規格.md 1.1、2。
"""
import base64
import hashlib
import json
import os
import secrets
import subprocess
import sys
import time
from datetime import datetime, timezone

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey


def b64e(b):
    return base64.urlsafe_b64encode(b).rstrip(b'=').decode()


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False).encode('utf-8')


class DeviceKey:
    def __init__(self, raw_private=None):
        self.key = Ed25519PrivateKey.from_private_bytes(raw_private) if raw_private else Ed25519PrivateKey.generate()
        pub = self.key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        self.pub_raw, self.device = pub, b64e(pub)

    def private_bytes(self):
        """存檔用（只存在本機）。"""
        return self.key.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw,
                                      serialization.NoEncryption())

    def sign(self, body, now=None):
        """加上 device、ts、nonce 並簽章，回傳要送出的 dict。"""
        b = dict(body)
        b['device'] = self.device
        b['ts'] = (now or datetime.now(timezone.utc)).strftime('%Y-%m-%dT%H:%M:%SZ')
        b['nonce'] = b64e(secrets.token_bytes(16))
        b.pop('sig', None)
        b['sig'] = b64e(self.key.sign(canonical(b)))
        return b

    def sign_bytes(self, msg):
        """直接簽一段 bytes（本地紀錄防改用，見 rules.observation）。"""
        return b64e(self.key.sign(msg))

    def proof_of_work(self, bits, workers=None):
        """找一個 pow，使 sha256(公鑰 ‖ pow) 開頭有 bits 個 0 位元。
        2026-12-10：分給幾個子程序一起算（每個從不同起點、間隔 workers 個），不跟工具其他執行緒搶 GIL；
        子程序開不起來就在這裡算。之前在工具裡算偶爾要 40 秒（平常 1～8 秒）。"""
        n = workers or min(4, os.cpu_count() or 1)
        if n > 1 and bits >= 16:          # 位元少（測試）時開子程序反而比較慢
            try:
                return b64e(pow_parallel(self.pub_raw, bits, n).to_bytes(8, 'big'))
            except Exception:
                pass
        return b64e(pow_search(self.pub_raw, bits).to_bytes(8, 'big'))


def pow_search(pub_raw, bits, start=0, step=1):
    """從 start 起、每次加 step，回傳第一個使 sha256(pub_raw ‖ 8 位元組計數) 開頭有 bits 個 0 位元的計數。"""
    h0 = hashlib.sha256(pub_raw)
    full, rem = divmod(bits, 8)
    zero, limit = bytes(full), 1 << (8 - rem)
    i = start
    while True:
        h = h0.copy()
        h.update(i.to_bytes(8, 'big'))
        d = h.digest()
        if d[:full] == zero and (rem == 0 or d[full] < limit):
            return i
        i += step


def pow_parallel(pub_raw, bits, n, timeout=300):
    """開 n 個子程序（python.exe，不開視窗）各算一份，用最先算出來的。"""
    exe = sys.executable
    if os.path.basename(exe).lower() == 'pythonw.exe' and os.path.exists(os.path.join(os.path.dirname(exe), 'python.exe')):
        exe = os.path.join(os.path.dirname(exe), 'python.exe')
    here = os.path.dirname(os.path.abspath(__file__))
    flags = 0x08000000 if os.name == 'nt' else 0          # CREATE_NO_WINDOW
    procs = []
    try:
        for k in range(n):
            code = (f'import sys; sys.path.insert(0, {here!r}); import client_lib; '
                    f'print(client_lib.pow_search(bytes.fromhex({pub_raw.hex()!r}), {bits}, {k}, {n}))')
            procs.append(subprocess.Popen([exe, '-I', '-c', code], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                          stdin=subprocess.DEVNULL, creationflags=flags))
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            for p in procs:
                if p.poll() is not None:
                    out = p.stdout.read().strip()
                    if p.returncode == 0 and out.isdigit():
                        return int(out)
                    raise RuntimeError('計算量證明的子程序失敗')
            time.sleep(0.05)
        raise TimeoutError('計算量證明逾時')
    finally:
        for p in procs:
            if p.poll() is None:
                p.kill()
