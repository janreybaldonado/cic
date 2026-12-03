import hashlib
import hmac
import os
from datetime import datetime, timedelta, timezone

from jose import jwt

SECRET_KEY = os.getenv("SECRET_KEY", "development-change-this-secret")
if os.getenv("RENDER") and SECRET_KEY == "development-change-this-secret":
    raise RuntimeError("SECRET_KEY must be configured for Render deployments")
ALGORITHM = "HS256"


def hash_password(password: str) -> str:
    salt = os.urandom(16).hex()
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 120000).hex()
    return f"{salt}${digest}"


def verify_password(password: str, encoded: str) -> bool:
    try:
        salt, digest = encoded.split("$", 1)
        candidate = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 120000).hex()
        return hmac.compare_digest(candidate, digest)
    except (TypeError, ValueError):
        return False


def create_token(subject: str, role: str, institution_id: str | None) -> str:
    payload = {
        "sub": subject,
        "role": role,
        "institution_id": institution_id,
        "exp": datetime.now(timezone.utc) + timedelta(hours=8),
    }
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)
