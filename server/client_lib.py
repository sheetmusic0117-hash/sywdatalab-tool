"""工具端要用的部分：產生裝置金鑰、簽章、計算量證明。測試也用這個。

之後工具的上傳功能直接引用（或複製）這個檔案；規則見 規格.md 1.1、2。
"""
import base64
import hashlib
import json
import secrets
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

    def proof_of_work(self, bits):
        """找一個 pow，使 sha256(公鑰 ‖ pow) 開頭有 bits 個 0 位元。"""
        i = 0
        while True:
            p = i.to_bytes(8, 'big')
            if int.from_bytes(hashlib.sha256(self.pub_raw + p).digest(), 'big') >> (256 - bits) == 0:
                return b64e(p)
            i += 1
