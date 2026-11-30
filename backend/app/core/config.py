"""Read application settings from environment variables. Secrets belong in a local .env file."""

from functools import lru_cache
from pathlib import Path
from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url

BACKEND_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ENV_FILE = BACKEND_ROOT / '.env'
MAX_SAFE_UPLOAD_MB = 50
MAX_SAFE_EXTRACTED_CHARS = 5_000_000

class Settings(BaseSettings):
    DATABASE_URL: str
    JWT_SECRET_KEY: str
    DEEPSEEK_API_KEY: str = ''
    DEEPSEEK_MODEL: str = 'deepseek-flash'
    HELP_MODEL: str = 'deepseek-flash'
    LANGUAGE_MODEL: str = 'deepseek-flash'
    HELP_DAILY_USER_LIMIT: int = Field(default=50, ge=1, le=10000)
    HELP_DAILY_IP_LIMIT: int = Field(default=200, ge=1, le=100000)
    FRONTEND_ORIGIN: str = Field(
        default='https://docuai-ljxe.vercel.app',
        validation_alias=AliasChoices('FRONTEND_ORIGIN', 'FRONTEND_URL'),
    )
    FRONTEND_ORIGINS: str = ''
    MAX_UPLOAD_MB: int = Field(
        default=10,
        validation_alias=AliasChoices('MAX_UPLOAD_MB', 'MAX_UPLOAD_SIZE_MB'),
    )
    MAX_EXTRACTED_CHARS: int = Field(default=MAX_SAFE_EXTRACTED_CHARS, gt=0)
    CLOUDINARY_CLOUD_NAME: str = ''
    CLOUDINARY_API_KEY: str = ''
    CLOUDINARY_API_SECRET: str = ''
    MPESA_ENVIRONMENT: str = 'sandbox'
    MPESA_CONSUMER_KEY: str = ''
    MPESA_CONSUMER_SECRET: str = ''
    MPESA_SHORTCODE: str = ''
    MPESA_PASSKEY: str = ''
    MPESA_CALLBACK_BASE_URL: str = ''
    MPESA_TRANSACTION_TYPE: str = 'CustomerPayBillOnline'
    SUBSCRIPTIONS_ENFORCED: bool = False
    ADMIN_BOOTSTRAP_CODE: str = ''
    GOOGLE_CLIENT_ID: str = ''
    AUTH_COOKIE_SECURE: bool = True
    TERMS_VERSION: str = '2026-11-28'
    PRIVACY_POLICY_VERSION: str = '2026-11-28'
    POLICIES_REVIEWED: str = 'false'
    PRIVACY_EXPORT_MAX_MB: int = Field(default=500, ge=10, le=2000)
    BIRD_API_KEY: str = ''
    BIRD_WORKSPACE_ID: str = ''
    BIRD_WHATSAPP_NUMBER_ID: str = ''
    BIRD_WEBHOOK_SECRET: str = ''
    BIRD_WHATSAPP_REMINDER_TEMPLATE_SLUG: str = ''
    BIRD_WHATSAPP_NOTIFICATION_TEMPLATE_SLUG: str = ''
    BIRD_WHATSAPP_OTP_TEMPLATE_SLUG: str = 'bird_otp'
    API_V1_PREFIX: str = '/api/v1'
    INBOUND_EMAIL_MAX_BODY_BYTES: int = Field(default=15_000_000, ge=1024, le=30_000_000)
    WHATSAPP_WEBHOOK_MAX_BODY_BYTES: int = Field(default=1_000_000, ge=1024, le=5_000_000)
    INBOUND_EMAIL_RATE_PER_MINUTE: int = Field(default=30, ge=1, le=10_000)
    WHATSAPP_WEBHOOK_RATE_PER_MINUTE: int = Field(default=120, ge=1, le=10_000)
    UPLOAD_USER_RATE_PER_HOUR: int = Field(default=20, ge=1, le=10_000)
    UPLOAD_IP_RATE_PER_HOUR: int = Field(default=60, ge=1, le=100_000)
    SECURITY_COUNTER_RETENTION_DAYS: int = Field(default=90, ge=1, le=3650)
    FINISHED_JOB_RETENTION_DAYS: int = Field(default=90, ge=1, le=3650)
    AUDIT_EVENT_RETENTION_DAYS: int = Field(default=2555, ge=1, le=7300)
    INBOUND_EMAIL_DOMAIN: str = ''
    INBOUND_EMAIL_WEBHOOK_SECRET: str = ''
    CLAMAV_HOST: str = ''
    CLAMAV_PORT: int = Field(default=3310, ge=1, le=65535)
    DEEPSEEK_COST_PER_1K_TOKENS_KES: float = Field(default=0.10, ge=0)
    OCR_COST_PER_PAGE_KES: float = Field(default=0.50, ge=0)
    WHATSAPP_COST_PER_MESSAGE_KES: float = Field(default=0.25, ge=0)
    LOG_LEVEL: str = 'INFO'
    JOB_POLL_SECONDS: int = Field(default=3, ge=1, le=300)
    SMTP_HOST: str = ''
    SMTP_PORT: int = Field(default=587, ge=1, le=65535)
    SMTP_USER: str = ''
    SMTP_PASSWORD: str = ''
    SMTP_FROM: str = ''
    SMTP_STARTTLS: bool = True
    SENTRY_DSN: str = ''
    SENTRY_ENVIRONMENT: str = 'production'
    SENTRY_TRACES_SAMPLE_RATE: float = Field(default=0.0, ge=0, le=1)
    WORKER_HEARTBEAT_STALE_SECONDS: int = Field(default=180, ge=30, le=3600)
    QUEUE_BACKLOG_ALERT_SECONDS: int = Field(default=600, ge=60, le=86400)
    QUEUE_BACKLOG_ALERT_COUNT: int = Field(default=100, ge=1, le=100000)
    CLOUDINARY_RECONCILE_ALERT_COUNT: int = Field(default=1, ge=1, le=100000)
    model_config = SettingsConfigDict(
        env_file=BACKEND_ENV_FILE,
        extra='ignore',
        populate_by_name=True,
    )

@lru_cache
def get_settings():
    """Return cached application settings loaded from the environment."""
    return Settings()


def max_upload_mb() -> int:
    """Return the configured upload cap, bounded to a safe service maximum."""
    return max(1, min(get_settings().MAX_UPLOAD_MB, MAX_SAFE_UPLOAD_MB))


def max_extracted_chars() -> int:
    """Apply a bounded extracted-text cap to protect function memory and time."""
    return min(get_settings().MAX_EXTRACTED_CHARS, MAX_SAFE_EXTRACTED_CHARS)


def psycopg_database_url(database_url: str) -> str:
    """Select the installed Psycopg 3 driver regardless of SQLAlchemy version."""
    url = make_url(database_url)
    if url.drivername in {'postgres', 'postgresql'}:
        url = url.set(drivername='postgresql+psycopg')
    return url.render_as_string(hide_password=False)
