"""Each user's own model API key: encrypted at rest, never logged, never sent back to the browser.

The key is encrypted with Fernet (AES-128-CBC with HMAC-SHA256) under a key derived from the server secret
``KEY_ENCRYPTION_SECRET`` (an environment variable, never in code). Without that secret, key storage is off:
nobody can save a key and every visitor gets demo mode. The browser only ever sees the provider, the model and
the last four characters. A user's runs use only that user's key; there is no server key to fall back to.

Called by: app.api.account (save, read, delete), app.agents.llm (client_for_user).
"""

from __future__ import annotations

import base64
import hashlib
import logging
from dataclasses import dataclass
from typing import Any

from cryptography.fernet import Fernet, InvalidToken
from sqlmodel import Session, select

from app.config import get_settings
from app.models import UserApiKey, utcnow

log = logging.getLogger(__name__)

MIN_SECRET_CHARS = 32


class KeyStorageNotConfiguredError(RuntimeError):
    pass


@dataclass(frozen=True)
class StoredKey:
    provider: str
    model: str
    api_key: str


def _fernet() -> Fernet | None:
    secret = get_settings().key_encryption_secret or ""
    if len(secret) < MIN_SECRET_CHARS:
        return None
    # Any long random string works as the secret: its SHA-256 is the 32-byte Fernet key.
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(secret.encode()).digest()))


def storage_configured() -> bool:
    return _fernet() is not None


def last4(api_key: str) -> str:
    return api_key[-4:] if len(api_key) >= 12 else ""


def _decrypt(row: UserApiKey) -> str | None:
    """The key in ``row``, or None when storage is off or the current secret cannot open it."""
    fernet = _fernet()
    if fernet is None:
        return None
    try:
        return fernet.decrypt(row.ciphertext.encode()).decode()
    except InvalidToken:
        # The secret changed since the key was saved: treat it as no key (the user saves it again).
        log.warning("The saved API key of user %s cannot be decrypted with the current secret", row.user_id)
        return None


def public_view(row: UserApiKey | None) -> dict[str, Any] | None:
    """What the browser may see about a saved key: never the key itself.

    ``usable`` is False when the server cannot decrypt the saved key (its secret changed or is unset): runs
    then replay recordings, and the page asks the user to save the key again."""
    if row is None:
        return None
    return {
        "provider": row.provider,
        "model": row.model,
        "last4": row.last4,
        "usable": _decrypt(row) is not None,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def get_row(session: Session, user_id: int | None) -> UserApiKey | None:
    if user_id is None:
        return None
    return session.exec(select(UserApiKey).where(UserApiKey.user_id == user_id)).first()


def save(session: Session, user_id: int, provider: str, model: str, api_key: str) -> UserApiKey:
    fernet = _fernet()
    if fernet is None:
        raise KeyStorageNotConfiguredError("Saving API keys is not configured on this server.")
    row = get_row(session, user_id) or UserApiKey(user_id=user_id, provider=provider, model=model)
    row.provider = provider
    row.model = model
    row.ciphertext = fernet.encrypt(api_key.encode()).decode()
    row.last4 = last4(api_key)
    row.updated_at = utcnow()
    session.add(row)
    session.commit()
    session.refresh(row)
    return row


def set_model(session: Session, row: UserApiKey, model: str) -> UserApiKey:
    row.model = model
    row.updated_at = utcnow()
    session.add(row)
    session.commit()
    session.refresh(row)
    return row


def delete(session: Session, user_id: int) -> bool:
    row = get_row(session, user_id)
    if row is None:
        return False
    session.delete(row)
    session.commit()
    return True


def load(session: Session, user_id: int | None) -> StoredKey | None:
    """The user's decrypted key, or None (no key, storage off, or a key the current secret cannot open)."""
    row = get_row(session, user_id)
    if row is None:
        return None
    api_key = _decrypt(row)
    if api_key is None:
        return None
    return StoredKey(provider=row.provider, model=row.model, api_key=api_key)


def has_key(session: Session, user_id: int | None) -> bool:
    return load(session, user_id) is not None
