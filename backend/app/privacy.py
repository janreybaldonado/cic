import os

from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException


def _fernet() -> Fernet:
    key = os.getenv("PII_ENCRYPTION_KEY")
    if not key:
        raise HTTPException(status_code=503, detail="PII encryption is not configured; contact data cannot be stored")
    try:
        return Fernet(key.encode("ascii"))
    except (ValueError, UnicodeEncodeError) as exc:
        raise HTTPException(status_code=503, detail="PII_ENCRYPTION_KEY must be a valid Fernet key") from exc


def encrypt_contact(value: str | None) -> str | None:
    if not value:
        return None
    return _fernet().encrypt(value.encode("utf-8")).decode("ascii")


def decrypt_contact(value: str | None) -> str | None:
    if not value:
        return None
    try:
        return _fernet().decrypt(value.encode("ascii")).decode("utf-8")
    except (InvalidToken, UnicodeEncodeError) as exc:
        raise HTTPException(status_code=503, detail="Stored contact data cannot be decrypted; verify PII_ENCRYPTION_KEY") from exc
