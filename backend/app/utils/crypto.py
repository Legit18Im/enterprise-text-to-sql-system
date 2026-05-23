from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException, status

from app.core.config import settings

_fernet: Fernet | None = None


def _get_fernet() -> Fernet:
    global _fernet
    if _fernet is None:
        key = settings.DB_ENCRYPTION_KEY
        _fernet = Fernet(key.encode() if isinstance(key, str) else key)
    return _fernet


def encrypt_secret(plain: str) -> str:
    """Encrypt a plaintext secret (e.g. DB password) and return a base64 string."""
    return _get_fernet().encrypt(plain.encode()).decode()


def decrypt_secret(cipher: str) -> str:
    """
    Decrypt a previously encrypted secret.
    Raises HTTP 500 if the ciphertext is tampered or the key has changed.
    """
    try:
        return _get_fernet().decrypt(cipher.encode()).decode()
    except InvalidToken:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to decrypt stored credential. "
                   "Verify DB_ENCRYPTION_KEY has not changed.",
        )
