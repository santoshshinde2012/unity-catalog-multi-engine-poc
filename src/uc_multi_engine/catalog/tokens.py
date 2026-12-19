"""RS512 JWT token issuer compatible with Unity Catalog OSS internal auth."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa


def generate_rsa_private_key_pem(destination: Path, key_size: int = 2048) -> Path:
    """Generate a PKCS#8 PEM RSA private key for local Unity Catalog token signing."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=key_size)
    pem_bytes = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    destination.write_bytes(pem_bytes)
    destination.chmod(0o600)
    return destination


class RsaJwtTokenIssuer:
    """Signs Unity Catalog OSS RS512 access and admin service tokens."""

    def __init__(self, private_key_path: Path, issuer: str = "internal") -> None:
        self._private_key_pem = private_key_path.read_text(encoding="utf-8")
        self._issuer = issuer

    def issue_admin_token(self) -> str:
        """Issue an internal admin SERVICE token accepted by Unity Catalog OSS."""
        now = datetime.now(tz=UTC)
        payload = {
            "iss": self._issuer,
            "sub": "admin",
            "iat": int(now.timestamp()),
            "jti": str(uuid.uuid4()),
            "type": "SERVICE",
        }
        return str(jwt.encode(payload, self._private_key_pem, algorithm="RS512"))

    def issue_access_token(self, principal_email: str, ttl_seconds: int = 3600) -> str:
        """Issue a short-lived ACCESS token for a provisioned UC user."""
        now = datetime.now(tz=UTC)
        expires = now + timedelta(seconds=ttl_seconds)
        payload = {
            "iss": self._issuer,
            "sub": principal_email,
            "iat": int(now.timestamp()),
            "exp": int(expires.timestamp()),
            "jti": str(uuid.uuid4()),
            "type": "ACCESS",
        }
        return str(jwt.encode(payload, self._private_key_pem, algorithm="RS512"))
