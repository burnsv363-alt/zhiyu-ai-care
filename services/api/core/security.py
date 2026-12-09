"""密码哈希（argon2id）、会话令牌与用户名规则。明文密码永不落库、不落日志。"""
import hashlib
import re
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

_ph = PasswordHasher()

PASSWORD_MIN = 8

# 用户名只认拉丁字母/数字/下划线/连字符；中文名请走「显示名」。
USERNAME_RE = re.compile(r"^[a-zA-Z0-9_-]{2,64}$")


def hash_password(password: str) -> str:
    return _ph.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _ph.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        # 损坏/占位哈希一律视为验证失败（fail-closed），不抛异常给登录链路。
        return False


def check_password_policy(password: str, username: str = "") -> None:
    if len(password) < PASSWORD_MIN:
        raise ValueError(f"密码至少 {PASSWORD_MIN} 位")
    if username and password == username:
        raise ValueError("密码不能与用户名相同")


def new_token() -> str:
    return secrets.token_urlsafe(32)


def token_id(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()