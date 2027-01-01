"""Keeps service keys encrypted in the database. They are only read back to call the service."""

import base64
import hashlib
import json

from cryptography.fernet import Fernet, InvalidToken

from app.config import get_settings


class VaultError(Exception):
    """A saved key can't be stored or read. The message is safe to show."""


def _fernet() -> Fernet:
    key = get_settings().encryption_key
    if key is None:
        raise VaultError(
            "Saving service keys is turned off: set NEXUS_ENCRYPTION_KEY on the server first."
        )
    digest = hashlib.sha256(key.get_secret_value().encode()).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def ready() -> bool:
    return get_settings().encryption_key is not None


def seal(values: dict[str, str]) -> str:
    return _fernet().encrypt(json.dumps(values).encode()).decode()


def unseal(sealed: str) -> dict[str, str]:
    try:
        opened: dict[str, str] = json.loads(_fernet().decrypt(sealed.encode()))
    except InvalidToken as error:
        raise VaultError(
            "The saved key can't be read, because the encryption key changed. Connect again."
        ) from error
    return opened
