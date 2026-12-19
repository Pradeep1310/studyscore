"""Transactional email via Resend. No-op (logged) if unconfigured.

Single send path for every email the product sends: password reset,
team invites, and counsellor-to-student email all come through here.
"""
import httpx

from core.config import RESEND_KEY, EMAIL_FROM
from core.logger import logger

RESEND_URL = "https://api.resend.com/emails"


def email_configured() -> bool:
    return bool(RESEND_KEY and EMAIL_FROM)


def send_email_detailed(to: str, subject: str, body: str) -> tuple[bool, str | None]:
    """Send one plain-text email. Returns (sent, error_message_or_None)."""
    if not email_configured():
        logger.warning("email not sent (Resend unconfigured): %s", subject)
        return False, "not_configured"
    try:
        resp = httpx.post(
            RESEND_URL,
            headers={"Authorization": f"Bearer {RESEND_KEY}"},
            json={"from": EMAIL_FROM, "to": [to], "subject": subject, "text": body},
            timeout=15,
        )
        if 200 <= resp.status_code < 300:
            return True, None
        logger.error("resend send failed: HTTP %s %s", resp.status_code, resp.text[:240])
        return False, f"resend_http_{resp.status_code}"
    except Exception as e:
        logger.exception("resend send failed")
        return False, str(e)[:240]


def send_email(to: str, subject: str, body: str) -> bool:
    sent, _ = send_email_detailed(to, subject, body)
    return sent
