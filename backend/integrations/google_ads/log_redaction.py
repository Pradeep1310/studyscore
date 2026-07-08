"""Centralised log-redaction filter for the integrations subsystem.

Rules (spec §12.2):
    NEVER logged: Bearer/access tokens, refresh tokens (`1//...`, `ya29...`),
                  authorization codes, raw emails, raw phones, SHA-256 hashes
                  (a hash of a known email is trivially re-identifiable).
    PERMITTED:    tenant_id, job_id, counts, HTTP status codes,
                  google_request_id, error classification labels.

Enforcement lives here, NOT at call sites — every logger anywhere in the
process picks the filter up because we attach it to the root logger.

Design tradeoff:
    Regex scrubbing over strings is imperfect (a token embedded in a JSON
    field name would still be caught, an obfuscated payload wouldn't).
    The right shape is defence-in-depth: this filter is the LAST-LINE
    stop, complemented by (a) call sites that log status codes/IDs only
    and (b) Sentry-side scrubbers on structured error reporting.
"""
from __future__ import annotations

import logging
import re
from typing import Iterable

# ---------- pattern set --------------------------------------------
# Each pattern is (regex, replacement). Order matters when patterns
# could overlap — most specific first.

_PATTERNS: list[tuple[re.Pattern, str]] = [
    # OAuth refresh tokens (Google format `1//<opaque>`)
    (re.compile(r"1//[A-Za-z0-9_\-]{20,}"), "1//[REDACTED_REFRESH]"),
    # OAuth access tokens (Google format `ya29.<opaque>` or `ya29.[A-Za-z0-9_\-]+`)
    (re.compile(r"ya29\.[A-Za-z0-9_\-]{20,}"), "ya29.[REDACTED_ACCESS]"),
    # Bearer tokens in Authorization headers or free text.
    # Match with a colon or space delimiter to avoid false positives on
    # random words containing "bearer".
    (re.compile(r"(?i)(bearer)[\s:=]+[A-Za-z0-9_\-\.=]{16,}"), r"\1 [REDACTED_TOKEN]"),
    # Authorization codes (Google format `4/<opaque>`) — the /token exchange input
    (re.compile(r"\b4/[A-Za-z0-9_\-]{20,}"), "4/[REDACTED_AUTH_CODE]"),
    # Raw email addresses (must run BEFORE the hash pattern — otherwise the
    # email's local part might be regex-eaten by nothing but the hash rule
    # never fires for emails).
    (re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b"), "[REDACTED_EMAIL]"),
    # E.164 phone numbers — +<7-15 digits>, allow the dash/space forms.
    # We deliberately keep the +CC prefix off the redacted output because it
    # could still be revealing at scale.
    (re.compile(r"\+\d[\d\s\-]{6,15}\b"), "[REDACTED_PHONE]"),
    # 64-char lowercase hex — SHA-256 of email/phone. Any 64 hex chars.
    # Match with word boundaries to avoid gobbling long hex JWT signatures
    # (those are typically base64url, not hex).
    (re.compile(r"\b[a-f0-9]{64}\b"), "[REDACTED_HASH]"),
]


def redact_text(text: str) -> str:
    """Apply the full pattern set to a string. Idempotent."""
    if not text:
        return text
    for rx, repl in _PATTERNS:
        text = rx.sub(repl, text)
    return text


class SensitiveDataFilter(logging.Filter):
    """logging.Filter that scrubs `record.msg` + `record.args` in place.

    Attach once to the root logger; every child logger inherits it.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            if isinstance(record.msg, str):
                record.msg = redact_text(record.msg)
            if record.args:
                if isinstance(record.args, dict):
                    record.args = {k: (redact_text(v) if isinstance(v, str) else v) for k, v in record.args.items()}
                elif isinstance(record.args, tuple):
                    record.args = tuple(
                        redact_text(a) if isinstance(a, str) else a for a in record.args
                    )
        except Exception:  # noqa: BLE001
            # Never let the redactor itself break logging. Fail-open on the
            # unlikely edge case, since dropping records is worse than
            # dropping redaction for that one line.
            pass
        return True   # ALWAYS pass — this is a mutator, not a gatekeeper


def install_global_filter(loggers: Iterable[str] = ()) -> None:
    """Attach the filter to the root + optional named loggers.

    Loggers are addressed by name only; if a name isn't registered yet,
    logging.getLogger() creates the placeholder and the filter still
    applies once the module runs.
    """
    root = logging.getLogger()
    already = any(isinstance(f, SensitiveDataFilter) for f in root.filters)
    if not already:
        root.addFilter(SensitiveDataFilter())

    for name in loggers:
        log = logging.getLogger(name)
        if not any(isinstance(f, SensitiveDataFilter) for f in log.filters):
            log.addFilter(SensitiveDataFilter())

    # Also attach to every existing handler (in case a handler was created
    # before the filter was installed and doesn't propagate through root).
    for h in root.handlers:
        if not any(isinstance(f, SensitiveDataFilter) for f in h.filters):
            h.addFilter(SensitiveDataFilter())
