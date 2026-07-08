"""Unit tests for the AES-256-GCM token vault.

Run:  cd /app/backend && pytest tests/test_token_vault.py -v
"""
import json
import os

import pytest

from integrations.security.token_vault import (
    TokenVault,
    VaultAuthenticationError,
    VaultConfigError,
)

# 32-byte AES-256 keys, two versions to exercise rotation
KEY_V1 = bytes.fromhex("aa" * 32)
KEY_V2 = bytes.fromhex("bb" * 32)


@pytest.fixture
def vault_v1():
    return TokenVault({1: KEY_V1}, active_version=1)


@pytest.fixture
def vault_v1_v2():
    return TokenVault({1: KEY_V1, 2: KEY_V2}, active_version=2)


# ---------------------- Happy path ----------------------

def test_encrypt_decrypt_roundtrip(vault_v1):
    rec = vault_v1.encrypt("refresh-token-xyz", tenant_id="tenant-A", provider="google_ads")
    # persisted shape
    assert set(rec.keys()) == {"ciphertext", "nonce", "key_version"}
    assert rec["key_version"] == 1
    assert isinstance(rec["ciphertext"], str) and isinstance(rec["nonce"], str)

    plaintext = vault_v1.decrypt(rec, tenant_id="tenant-A", provider="google_ads")
    assert plaintext == "refresh-token-xyz"


def test_nonce_is_unique_per_encrypt(vault_v1):
    """Nonce reuse under GCM is catastrophic — verify fresh nonce every call."""
    r1 = vault_v1.encrypt("same-plaintext", "tenant-A", "google_ads")
    r2 = vault_v1.encrypt("same-plaintext", "tenant-A", "google_ads")
    assert r1["nonce"] != r2["nonce"]
    assert r1["ciphertext"] != r2["ciphertext"]


# ---------------------- Tenant isolation (THE KEY GUARANTEE) ----------------------

def test_cross_tenant_ciphertext_copy_fails_authentication(vault_v1):
    """Copying tenant A's ciphertext onto tenant B's row must fail on decrypt.

    This is the structural multi-tenant isolation the spec §4.1 requires:
    even if an attacker gets DB write access and swaps rows between tenants,
    they cannot make a stolen token decrypt on the wrong tenant.
    """
    rec_A = vault_v1.encrypt("secret-A", tenant_id="tenant-A", provider="google_ads")

    with pytest.raises(VaultAuthenticationError) as exc:
        vault_v1.decrypt(rec_A, tenant_id="tenant-B", provider="google_ads")
    # message must not leak the plaintext or the tenant identifiers
    assert "secret-A" not in str(exc.value)


def test_cross_provider_ciphertext_copy_fails_authentication(vault_v1):
    """Even same tenant, wrong provider AAD → auth failure."""
    rec = vault_v1.encrypt("secret", tenant_id="tenant-A", provider="google_ads")
    with pytest.raises(VaultAuthenticationError):
        vault_v1.decrypt(rec, tenant_id="tenant-A", provider="meta_ads")


def test_bit_flip_in_ciphertext_fails_authentication(vault_v1):
    """GCM detects any single-bit modification to the ciphertext."""
    import base64
    rec = vault_v1.encrypt("secret", tenant_id="tenant-A", provider="google_ads")
    ct = bytearray(base64.b64decode(rec["ciphertext"]))
    ct[0] ^= 0x01
    rec["ciphertext"] = base64.b64encode(bytes(ct)).decode("ascii")
    with pytest.raises(VaultAuthenticationError):
        vault_v1.decrypt(rec, tenant_id="tenant-A", provider="google_ads")


# ---------------------- Key rotation ----------------------

def test_new_encryptions_use_active_key(vault_v1_v2):
    rec = vault_v1_v2.encrypt("secret", "tenant-A", "google_ads")
    assert rec["key_version"] == 2


def test_can_decrypt_records_encrypted_with_older_key(vault_v1_v2):
    """A vault holding both v1 and v2 must decrypt v1-era ciphertext."""
    v1_only = TokenVault({1: KEY_V1}, active_version=1)
    rec_v1 = v1_only.encrypt("secret-v1", "tenant-A", "google_ads")
    assert rec_v1["key_version"] == 1

    plaintext = vault_v1_v2.decrypt(rec_v1, "tenant-A", "google_ads")
    assert plaintext == "secret-v1"


def test_unknown_key_version_raises_config_error(vault_v1):
    rec = {"ciphertext": "AAAA", "nonce": "AAAAAAAAAAAAAAAA", "key_version": 99}
    with pytest.raises(VaultConfigError):
        vault_v1.decrypt(rec, "tenant-A", "google_ads")


def test_reencrypt_upgrades_to_active_version(vault_v1_v2):
    """Key rotation helper: v1-era record → v2 record with new nonce."""
    v1_only = TokenVault({1: KEY_V1}, active_version=1)
    rec_v1 = v1_only.encrypt("secret", "tenant-A", "google_ads")

    new_rec = vault_v1_v2.reencrypt(rec_v1, "tenant-A", "google_ads")
    assert new_rec is not None
    assert new_rec["key_version"] == 2
    assert new_rec["nonce"] != rec_v1["nonce"]
    assert vault_v1_v2.decrypt(new_rec, "tenant-A", "google_ads") == "secret"


def test_reencrypt_is_noop_when_already_on_active(vault_v1_v2):
    rec = vault_v1_v2.encrypt("secret", "tenant-A", "google_ads")
    assert vault_v1_v2.reencrypt(rec, "tenant-A", "google_ads") is None


# ---------------------- Construction guards ----------------------

def test_vault_rejects_wrong_key_length():
    with pytest.raises(VaultConfigError):
        TokenVault({1: b"too-short"}, active_version=1)


def test_vault_rejects_missing_active_version():
    with pytest.raises(VaultConfigError):
        TokenVault({1: KEY_V1}, active_version=99)


def test_vault_rejects_empty_keys_map():
    with pytest.raises(VaultConfigError):
        TokenVault({}, active_version=1)


def test_encrypt_rejects_empty_tenant_id(vault_v1):
    with pytest.raises(VaultConfigError):
        vault_v1.encrypt("secret", tenant_id="", provider="google_ads")


def test_encrypt_rejects_empty_plaintext(vault_v1):
    with pytest.raises(VaultConfigError):
        vault_v1.encrypt("", tenant_id="tenant-A", provider="google_ads")


# ---------------------- from_env() factory ----------------------

def test_from_env_missing_raises(monkeypatch):
    monkeypatch.delenv("TOKEN_ENC_KEYS", raising=False)
    monkeypatch.delenv("TOKEN_ENC_KEY_ACTIVE", raising=False)
    with pytest.raises(VaultConfigError):
        TokenVault.from_env()


def test_from_env_happy(monkeypatch):
    monkeypatch.setenv("TOKEN_ENC_KEYS", json.dumps({"1": "aa" * 32}))
    monkeypatch.setenv("TOKEN_ENC_KEY_ACTIVE", "1")
    v = TokenVault.from_env()
    rec = v.encrypt("hello", "t1", "google_ads")
    assert v.decrypt(rec, "t1", "google_ads") == "hello"


def test_from_env_rejects_bad_hex(monkeypatch):
    monkeypatch.setenv("TOKEN_ENC_KEYS", json.dumps({"1": "nothex"}))
    monkeypatch.setenv("TOKEN_ENC_KEY_ACTIVE", "1")
    with pytest.raises(VaultConfigError):
        TokenVault.from_env()
