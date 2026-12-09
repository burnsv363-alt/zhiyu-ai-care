"""JWT（RS256）令牌：私钥签发、公钥验签，和数据库会话并存。
私钥首次启动生成并落在 data/keys/jwt_private.pem，不进仓库、不打印、不写日志。"""
from __future__ import annotations

import base64
import json
import os
import secrets
import time
from pathlib import Path

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from core.config import ROOT

KEYS_DIR = Path(os.environ.get("JWT_KEY_DIR") or (ROOT / "data" / "keys"))
PRIVATE_PEM = KEYS_DIR / "jwt_private.pem"
PUBLIC_PEM = KEYS_DIR / "jwt_public.pem"
ISSUER = "zhiyu-api"
ALG = "RS256"
KID = "zhiyu-1"


class TokenError(ValueError):
    """令牌不合法：调用方按「未登录」处理，不把细节回给前端。"""


def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _b64d(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _load_or_create() -> tuple[object, object]:
    KEYS_DIR.mkdir(parents=True, exist_ok=True)
    if PRIVATE_PEM.exists():
        private_key = serialization.load_pem_private_key(PRIVATE_PEM.read_bytes(), password=None)
        return private_key, private_key.public_key()
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    PRIVATE_PEM.write_bytes(private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption()))
    PUBLIC_PEM.write_bytes(private_key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo))
    try:
        os.chmod(PRIVATE_PEM, 0o600)
    except OSError:
        pass
    return private_key, private_key.public_key()


_cache: dict[str, object] = {}


def _keys() -> tuple[object, object]:
    if "priv" not in _cache:
        priv, pub = _load_or_create()
        _cache["priv"] = priv
        _cache["pub"] = pub
    return _cache["priv"], _cache["pub"]


def public_jwk() -> dict:
    """公钥 JWK（供前端或其他服务验签；n/e 是公开材料，私钥不出进程）。"""
    _, pub = _keys()
    numbers = pub.public_numbers()
    return {"kty": "RSA", "alg": ALG, "use": "sig", "kid": KID,
            "n": _b64e(numbers.n.to_bytes((numbers.n.bit_length() + 7) // 8, "big")),
            "e": _b64e(numbers.e.to_bytes((numbers.e.bit_length() + 7) // 8, "big"))}


def issue(account: dict, ttl_seconds: int | None = None) -> str:
    priv, _ = _keys()
    ttl = int(ttl_seconds if ttl_seconds is not None else float(os.environ.get("JWT_TTL_SECONDS", "43200")))
    iat = int(time.time())
    header = {"alg": ALG, "typ": "JWT", "kid": KID}
    claims = {"iss": ISSUER, "sub": account["id"], "username": account["username"],
              "role": account["role"], "display_name": account.get("display_name") or "",
              "iat": iat, "nbf": iat, "exp": iat + ttl, "jti": secrets.token_urlsafe(12)}
    if account.get("sid"):
        claims["sid"] = account["sid"]
    head = _b64e(json.dumps(header, separators=(",", ":"), ensure_ascii=False).encode())
    body = _b64e(json.dumps(claims, separators=(",", ":"), ensure_ascii=False).encode())
    signing_input = f"{head}.{body}"
    signature = priv.sign(signing_input.encode(), padding.PKCS1v15(), hashes.SHA256())
    return f"{signing_input}.{_b64e(signature)}"


def verify(token: str) -> dict:
    _, pub = _keys()
    parts = (token or "").split(".")
    if len(parts) != 3:
        raise TokenError("令牌格式不对")
    head_b64, body_b64, sig_b64 = parts
    try:
        header = json.loads(_b64d(head_b64))
        claims = json.loads(_b64d(body_b64))
        signature = _b64d(sig_b64)
    except (ValueError, json.JSONDecodeError) as exc:
        raise TokenError("令牌内容损坏") from exc
    if header.get("alg") != ALG:
        raise TokenError("签名算法不符")
    try:
        pub.verify(signature, f"{head_b64}.{body_b64}".encode(), padding.PKCS1v15(), hashes.SHA256())
    except Exception as exc:  # 验签不过一律视为伪造，不区分原因
        raise TokenError("签名验证失败") from exc
    stamp = int(time.time())
    if claims.get("iss") != ISSUER:
        raise TokenError("签发方不符")
    if stamp + 5 < int(claims.get("nbf") or 0):
        raise TokenError("令牌尚未生效")
    if stamp >= int(claims.get("exp") or 0):
        raise TokenError("令牌已过期")
    return claims
