"""Environment-driven configuration.

Loads /app/backend/.env once at import time. All other modules import
constants from here rather than reaching into os.environ directly.
"""
import os
from pathlib import Path
from dotenv import load_dotenv

ROOT_DIR = Path(__file__).parent.parent
load_dotenv(ROOT_DIR / ".env")

# Required — fail-fast on missing
MONGO_URL = os.environ["MONGO_URL"]
DB_NAME = os.environ["DB_NAME"]
JWT_SECRET = os.environ["JWT_SECRET"]
ANTHROPIC_API_KEY = os.environ["ANTHROPIC_API_KEY"]
AI_MODEL = os.environ.get("AI_MODEL", "claude-sonnet-4-5-20250929")
AI_MAX_TOKENS = int(os.environ.get("AI_MAX_TOKENS", "2048"))

# Optional
JWT_ALGO = os.environ.get("JWT_ALGORITHM", "HS256")
JWT_EXP_HOURS = int(os.environ.get("JWT_EXPIRE_HOURS", "24"))

TWILIO_SID = os.environ.get("TWILIO_ACCOUNT_SID", "")
TWILIO_TOKEN = os.environ.get("TWILIO_AUTH_TOKEN", "")
TWILIO_FROM = os.environ.get("TWILIO_WHATSAPP_FROM", "")
TWILIO_SMS_FROM = os.environ.get("TWILIO_SMS_FROM", "")

# Transactional email via Resend. EMAIL_FROM falls back to the legacy
# SENDGRID_FROM_EMAIL so existing Render env keeps working unchanged.
RESEND_KEY = os.environ.get("RESEND_API_KEY", "")
EMAIL_FROM = os.environ.get("EMAIL_FROM", "") or os.environ.get("SENDGRID_FROM_EMAIL", "")

ENABLE_DEV_OTP_PEEK = os.environ.get("ENABLE_DEV_OTP_PEEK", "").lower() == "true"

_DEFAULT_CORS = ["https://enrolpulse.com", "https://www.enrolpulse.com",
                 "http://localhost:3000", "http://127.0.0.1:3000"]
# Never wildcard with credentials: a literal "*" is dropped, safe default used.
CORS_ORIGINS = [o.strip().rstrip("/") for o in os.environ.get("CORS_ORIGINS", "").split(",")
                if o.strip() and o.strip() != "*"] or _DEFAULT_CORS
FRONTEND_ORIGIN = os.environ.get("FRONTEND_ORIGIN", "https://enrolpulse.com").rstrip("/")

# Dev-only escape hatch; production must leave unset (fail closed).
ALLOW_UNSIGNED_TWILIO_WEBHOOK = os.environ.get("ALLOW_UNSIGNED_TWILIO_WEBHOOK", "").lower() == "true"
