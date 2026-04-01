"""
Credential encryption using Fernet symmetric encryption.
Key MUST come from CREDENTIAL_ENCRYPTION_KEY env var — never hardcoded, never committed.
"""
import os
import logging
from cryptography.fernet import Fernet, InvalidToken

logger = logging.getLogger(__name__)

_key = os.environ.get("CREDENTIAL_ENCRYPTION_KEY", "")
if not _key:
    logger.warning("CREDENTIAL_ENCRYPTION_KEY not set — credential encryption will fail at runtime")
    _fernet = None
else:
    _fernet = Fernet(_key.encode())


def encrypt_password(plaintext: str) -> str:
    """Encrypt a plaintext password. Returns base64 Fernet ciphertext."""
    if not _fernet:
        raise RuntimeError("CREDENTIAL_ENCRYPTION_KEY not configured")
    return _fernet.encrypt(plaintext.encode()).decode()


def decrypt_password(ciphertext: str) -> str:
    """Decrypt a Fernet ciphertext. Only for internal use by workers — never expose via API."""
    if not _fernet:
        raise RuntimeError("CREDENTIAL_ENCRYPTION_KEY not configured")
    return _fernet.decrypt(ciphertext.encode()).decode()


def is_fernet_token(value: str) -> bool:
    """Check if a string looks like a valid Fernet token (for migration detection)."""
    if not _fernet or not value:
        return False
    try:
        _fernet.decrypt(value.encode())
        return True
    except (InvalidToken, Exception):
        return False
