"""Log-redaction filter tests.

Must catch every category from spec §12.2:
    Bearer / access / refresh tokens · authorization codes ·
    raw emails · raw phones · 64-char hex SHA-256 hashes.
"""
import logging

from integrations.google_ads.log_redaction import (
    SensitiveDataFilter,
    install_global_filter,
    redact_text,
)


def test_redacts_refresh_token():
    out = redact_text("stored 1//abcdefghijklmnopqrstuvwx for later use")
    assert "1//abcdefghijklmnopqrstuvwx" not in out
    assert "[REDACTED_REFRESH]" in out


def test_redacts_access_token():
    out = redact_text("using ya29.abcdefghijklmnop_123456 now")
    assert "ya29.abcdefghijklmnop_123456" not in out
    assert "[REDACTED_ACCESS]" in out


def test_redacts_bearer_header():
    out = redact_text("Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.abc.def")
    assert "eyJhbGciOiJIUzI1NiJ9" not in out
    assert "REDACTED_TOKEN" in out


def test_redacts_authorization_code():
    out = redact_text("code=4/0Adeu5BXabcdefghijklmn returned by callback")
    assert "4/0Adeu5BX" not in out
    assert "REDACTED_AUTH_CODE" in out


def test_redacts_raw_email():
    out = redact_text("failed for user pradeep@studyscore.in on tenant abc")
    assert "pradeep@studyscore.in" not in out
    assert "REDACTED_EMAIL" in out


def test_redacts_raw_phone():
    out = redact_text("SMS to +919876543210 delivered")
    assert "+919876543210" not in out
    assert "REDACTED_PHONE" in out


def test_redacts_sha256_hex():
    h = "a" * 64
    out = redact_text(f"member hash={h} inserted")
    assert h not in out
    assert "REDACTED_HASH" in out


def test_preserves_safe_metadata():
    """Tenant IDs, HTTP codes, request IDs must survive scrubbing."""
    text = "job=job-abc tenant=tenant-uuid-1234 status=200 request_id=xyz-req"
    out = redact_text(text)
    # Nothing on this list should be redacted
    assert "job-abc" in out
    assert "tenant-uuid-1234" in out
    assert "200" in out
    assert "xyz-req" in out


def test_filter_scrubs_log_message(caplog):
    """When attached to a logger, sensitive substrings never reach handlers."""
    logger = logging.getLogger("test.redaction")
    logger.setLevel(logging.INFO)
    logger.addFilter(SensitiveDataFilter())

    with caplog.at_level(logging.INFO, logger="test.redaction"):
        logger.info("refresh 1//SUPERSECRETABCDEFGHIJKLMNOP was minted")

    # Every emitted record must be scrubbed
    for rec in caplog.records:
        assert "SUPERSECRETABCDEFGHIJKLMNOP" not in rec.getMessage()


def test_filter_scrubs_format_args(caplog):
    """`%s` args are also redacted, not just the raw message template."""
    logger = logging.getLogger("test.redaction.args")
    logger.setLevel(logging.INFO)
    logger.addFilter(SensitiveDataFilter())

    with caplog.at_level(logging.INFO, logger="test.redaction.args"):
        logger.info("token=%s tenant=%s", "1//ABCDEFGHIJKLMNOPQRSTUVWX", "tenant-1")

    for rec in caplog.records:
        assert "1//ABCDEFGHIJKLMNOPQRSTUVWX" not in rec.getMessage()
        assert "tenant-1" in rec.getMessage()   # tenant survives


def test_install_global_filter_is_idempotent():
    install_global_filter(["some.logger"])
    install_global_filter(["some.logger"])  # second call must not add duplicate filter
    root = logging.getLogger()
    filters = [f for f in root.filters if isinstance(f, SensitiveDataFilter)]
    assert len(filters) == 1
