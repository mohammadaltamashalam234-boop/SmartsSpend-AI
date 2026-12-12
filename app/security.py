import re
import uuid
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

from .config import get_settings

_PW_RE_LETTER = re.compile(r"[A-Za-z]")
_PW_RE_DIGIT = re.compile(r"\d")


def validate_password_strength(pw: str) -> str:
    if len(pw) < 8 or len(pw) > 72:
        raise ValueError("Password must be 8-72 characters long")
    if not (_PW_RE_LETTER.search(pw) and _PW_RE_DIGIT.search(pw)):
        raise ValueError("Password must contain at least one letter and one digit")
    return pw


def hash_password(pw: str) -> str:
    return bcrypt.hashpw(pw.encode(), bcrypt.gensalt()).decode()


def verify_password(pw: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(pw.encode(), hashed.encode())
    except ValueError:
        return False


def create_access_token(user_id: int) -> tuple[str, datetime]:
    s = get_settings()
    expires = datetime.now(timezone.utc) + timedelta(minutes=s.access_token_expire_minutes)
    payload = {"sub": str(user_id), "exp": expires, "jti": uuid.uuid4().hex, "iat": datetime.now(timezone.utc)}
    return jwt.encode(payload, s.secret_key, algorithm=s.jwt_algorithm), expires


def decode_token(token: str) -> dict:
    s = get_settings()
    return jwt.decode(token, s.secret_key, algorithms=[s.jwt_algorithm])
