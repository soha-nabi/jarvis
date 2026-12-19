import base64
import hashlib
import os
from typing import Protocol

from cryptography.hazmat.primitives.ciphers.aead import AESGCM


class TokenEncryptor(Protocol):
    """Interface for encrypting/decrypting per-user OAuth tokens at rest."""

    def encrypt(self, plaintext: str) -> str: ...
    def decrypt(self, ciphertext: str) -> str: ...


class AesGcmTokenEncryptor:
    """AES-256-GCM token encryptor compatible with server-side oauth_connections."""

    def __init__(self, secret: str) -> None:
        if not secret.strip():
            raise ValueError("TOKEN_ENCRYPTION_KEY is required")
        self._key = hashlib.sha256(secret.encode("utf-8")).digest()
        self._aes = AESGCM(self._key)

    def encrypt(self, plaintext: str) -> str:
        nonce = os.urandom(12)
        cipher = self._aes.encrypt(nonce, plaintext.encode("utf-8"), None)
        return (
            f"{base64.b64encode(nonce).decode('ascii')}."
            f"{base64.b64encode(cipher).decode('ascii')}"
        )

    def decrypt(self, ciphertext: str) -> str:
        parts = ciphertext.split(".", 1)
        if len(parts) != 2:
            raise ValueError("Invalid encrypted token format")
        nonce = base64.b64decode(parts[0])
        cipher = base64.b64decode(parts[1])
        plain = self._aes.decrypt(nonce, cipher, None)
        return plain.decode("utf-8")
