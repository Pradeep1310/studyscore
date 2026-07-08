"""Refresh-token vault — AES-256-GCM authenticated encryption.

Refresh tokens for third-party integrations (Google Data Manager, Meta, etc.)
are stored in the isolated `integration_credentials` collection as ciphertext
only. The plaintext refresh token exists exclusively inside a local variable
in the worker or the /validate endpoint — it is never assigned to any object
that could be serialized, logged, or raised inside an exception.

Threat model addressed by this module:
    1. Database dump leak                 → keys live in the secret manager only
    2. Cross-tenant ciphertext copy       → AAD bound to f"{provider}:{tenant_id}"
    3. Nonce reuse (catastrophic in GCM)  → os.urandom(12) per encrypt call
    4. Key rotation                       → key_version stored beside ciphertext

Reference spec: §4 of Google Customer Match Sync Subsystem v1.0.
"""
from __future__ import annotations

import base64
import json
import logging
import os
from typing import Optional

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

logger = logging.getLogger("erp.integrations.vault")

NONCE_BYTES = 12         # GCM standard; MUST stay 12 to interop with future key rotations
AES_KEY_BYTES = 32       # AES-256


class VaultConfigError(RuntimeError):
    """Raised when required key material is missing or malformed."""


class VaultAuthenticationError(RuntimeError):
    """Raised when a ciphertext fails GCM authentication.

    This is the exception a cross-tenant copy attack triggers, because
    the AAD (f"{provider}:{tenant_id}") will not match. Callers must
    treat this as a hard security failure — never retry, never fall back.
    """


class TokenVault:
    """AES-256-GCM authenticated encryption with tenant-bound AAD.

    Keys are supplied as a version → 32-byte-key mapping, plus an
    integer marking which version to use for new encryptions.
    Decryption picks the key by `key_version` stored on the record,
    so key rotation is a rolling operation with zero downtime.
    """

    def __init__(self, keys: dict[int, bytes], active_version: int):
        if not keys:
            raise VaultConfigError("TokenVault requires at least one key.")
        if active_version not in keys:
            raise VaultConfigError(
                f"active_version={active_version} not present in keys map "
                f"(available: {sorted(keys.keys())})."
            )
        for v, k in keys.items():
            if not isinstance(k, (bytes, bytearray)) or len(k) != AES_KEY_BYTES:
                raise VaultConfigError(
                    f"Key version {v} must be exactly {AES_KEY_BYTES} bytes "
                    f"(got {len(k) if hasattr(k, '__len__') else 'n/a'})."
                )
        self._keys: dict[int, bytes] = {int(v): bytes(k) for v, k in keys.items()}
        self._active: int = int(active_version)

    # ---- AAD construction (tenant isolation happens here) ----------------

    @staticmethod
    def _aad(provider: str, tenant_id: str) -> bytes:
        """Additional Authenticated Data. Binds ciphertext to (provider, tenant).

        A ciphertext copied onto another tenant's credential record will fail
        GCM authentication on decrypt because the AAD reconstructed on the
        read side will not match the AAD sealed on the write side.
        """
        if not provider or not tenant_id:
            raise VaultConfigError("AAD requires non-empty provider and tenant_id.")
        return f"{provider}:{tenant_id}".encode("utf-8")

    # ---- Encrypt ---------------------------------------------------------

    def encrypt(self, plaintext: str, tenant_id: str, provider: str) -> dict:
        """Encrypt `plaintext` bound to (provider, tenant_id).

        Returns a dict shaped to persist directly into `integration_credentials`:
            {ciphertext: str, nonce: str, key_version: int}
        Both ciphertext and nonce are base64-encoded (URL-safe not required;
        MongoDB accepts standard base64 strings).
        """
        if not isinstance(plaintext, str) or not plaintext:
            raise VaultConfigError("plaintext must be a non-empty string.")

        aad = self._aad(provider, tenant_id)
        nonce = os.urandom(NONCE_BYTES)
        aead = AESGCM(self._keys[self._active])
        ct = aead.encrypt(nonce, plaintext.encode("utf-8"), aad)
        return {
            "ciphertext": base64.b64encode(ct).decode("ascii"),
            "nonce": base64.b64encode(nonce).decode("ascii"),
            "key_version": self._active,
        }

    # ---- Decrypt ---------------------------------------------------------

    def decrypt(self, record: dict, tenant_id: str, provider: str) -> str:
        """Decrypt a `integration_credentials` record. Fails hard on tampering.

        Raises:
            VaultAuthenticationError — GCM tag mismatch (cross-tenant copy,
                bit-flip, wrong key, wrong AAD). SECURITY CRITICAL: callers
                must not retry with a different tenant_id.
            VaultConfigError         — malformed record or unknown key version.
        """
        try:
            ciphertext_b64 = record["ciphertext"]
            nonce_b64 = record["nonce"]
            key_version = int(record["key_version"])
        except (KeyError, TypeError, ValueError) as exc:
            raise VaultConfigError(f"Malformed vault record: {exc}") from exc

        if key_version not in self._keys:
            raise VaultConfigError(
                f"Unknown key_version={key_version}. Deploy the older key "
                f"before decrypting records encrypted with it."
            )

        try:
            ciphertext = base64.b64decode(ciphertext_b64)
            nonce = base64.b64decode(nonce_b64)
        except (ValueError, TypeError) as exc:
            raise VaultConfigError(f"base64 decode failed: {exc}") from exc

        if len(nonce) != NONCE_BYTES:
            raise VaultConfigError(
                f"Nonce must be exactly {NONCE_BYTES} bytes (got {len(nonce)})."
            )

        aad = self._aad(provider, tenant_id)
        aead = AESGCM(self._keys[key_version])
        try:
            pt = aead.decrypt(nonce, ciphertext, aad)
        except InvalidTag as exc:
            # DO NOT include the tenant_id, provider, or record in the exception message —
            # error reporting could otherwise widen the surface. Log the fact only.
            logger.warning("Vault decrypt failed GCM authentication (tenant/provider mismatch or tampering).")
            raise VaultAuthenticationError(
                "Ciphertext failed authentication. Wrong tenant_id, wrong provider, "
                "wrong key, or record has been tampered with."
            ) from exc

        return pt.decode("utf-8")

    # ---- Key rotation helper --------------------------------------------

    def reencrypt(self, record: dict, tenant_id: str, provider: str) -> Optional[dict]:
        """Return a re-encrypted record using the CURRENT active version.

        Returns None when the record is already on the active version
        (caller can skip the DB write). Used by the key-rotation batch job.
        """
        current = int(record.get("key_version", -1))
        if current == self._active:
            return None
        plaintext = self.decrypt(record, tenant_id, provider)
        return self.encrypt(plaintext, tenant_id, provider)

    # ---- Factory --------------------------------------------------------

    @classmethod
    def from_env(cls) -> "TokenVault":
        """Construct a vault from process env vars.

            TOKEN_ENC_KEYS         JSON dict {"<version>": "<hex>"}. Values MUST be
                                   64-char hex (32 raw bytes AES-256).
            TOKEN_ENC_KEY_ACTIVE   Integer version marker for new encryptions.

        Never falls back to a hard-coded key. If the env is missing, this
        raises VaultConfigError — deliberately failing at startup rather than
        silently encrypting with a well-known key.
        """
        raw_keys = os.environ.get("TOKEN_ENC_KEYS")
        active_raw = os.environ.get("TOKEN_ENC_KEY_ACTIVE")
        if not raw_keys or not active_raw:
            raise VaultConfigError(
                "TOKEN_ENC_KEYS and TOKEN_ENC_KEY_ACTIVE env vars are required. "
                "Generate a v1 key with: python -c \"import os; print(os.urandom(32).hex())\" "
                "and set TOKEN_ENC_KEYS='{\"1\":\"<hex>\"}' TOKEN_ENC_KEY_ACTIVE=1"
            )
        try:
            keys_hex = json.loads(raw_keys)
        except json.JSONDecodeError as exc:
            raise VaultConfigError(f"TOKEN_ENC_KEYS is not valid JSON: {exc}") from exc

        keys: dict[int, bytes] = {}
        for v, hex_key in keys_hex.items():
            try:
                key_bytes = bytes.fromhex(hex_key)
            except ValueError as exc:
                raise VaultConfigError(f"Key version {v} is not valid hex: {exc}") from exc
            keys[int(v)] = key_bytes

        try:
            active = int(active_raw)
        except ValueError as exc:
            raise VaultConfigError(f"TOKEN_ENC_KEY_ACTIVE must be an integer: {exc}") from exc

        return cls(keys, active)
