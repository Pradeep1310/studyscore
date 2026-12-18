"""Transactional email via SendGrid. No-op (logged) if unconfigured."""
from core.config import SENDGRID_KEY, SENDGRID_FROM
from core.logger import logger


def send_email(to: str, subject: str, body: str) -> bool:
    if not SENDGRID_KEY or not SENDGRID_FROM:
        logger.warning("email not sent (SendGrid unconfigured): %s", subject)
        return False
    try:
        from sendgrid import SendGridAPIClient
        from sendgrid.helpers.mail import Mail
        SendGridAPIClient(SENDGRID_KEY).send(
            Mail(from_email=SENDGRID_FROM, to_emails=to,
                 subject=subject, plain_text_content=body))
        return True
    except Exception:
        logger.exception("sendgrid send failed")
        return False
