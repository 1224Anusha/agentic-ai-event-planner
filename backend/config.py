"""Application configuration for Agentic AI Event Planner."""

import os
from datetime import timedelta
from dotenv import load_dotenv

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
load_dotenv(os.path.join(BASE_DIR, ".env"))


class Config:
    """Base configuration loaded from environment variables with safe defaults."""

    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-agentic-ai-event-planner-secret-key-2026")
    INSTANCE_DIR = os.path.join(BASE_DIR, "instance")
    os.makedirs(INSTANCE_DIR, exist_ok=True)

    _default_db = f"sqlite:///{os.path.join(INSTANCE_DIR, 'event_planner.db')}"
    SQLALCHEMY_DATABASE_URI = os.environ.get("DATABASE_URL", _default_db)
    if SQLALCHEMY_DATABASE_URI.startswith("sqlite:///") and not os.path.isabs(
        SQLALCHEMY_DATABASE_URI.replace("sqlite:///", "", 1)
    ):
        db_name = SQLALCHEMY_DATABASE_URI.replace("sqlite:///", "", 1)
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{os.path.join(INSTANCE_DIR, db_name)}"

    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Session & Cookie Security
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    PERMANENT_SESSION_LIFETIME = timedelta(days=7)

    # AI Service Layer Config
    AI_PROVIDER = os.environ.get("AI_PROVIDER", "auto").lower()
    GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
    GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash").strip()
    OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "").strip()
    OPENAI_MODEL = os.environ.get("OPENAI_MODEL", "gpt-4o-mini").strip()
    OPENROUTER_API_KEY = os.environ.get("OPENROUTER_API_KEY", "").strip()
    OPENROUTER_MODEL = os.environ.get("OPENROUTER_MODEL", "openai/gpt-4o-mini").strip()
    OPENROUTER_BASE_URL = os.environ.get("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1").strip().rstrip("/")
    EXTERNAL_SEARCH_API_KEY = os.environ.get("EXTERNAL_SEARCH_API_KEY", "").strip()

    # Optional SMTP Config
    SMTP_HOST = os.environ.get("SMTP_HOST", "").strip()
    SMTP_PORT = int(os.environ.get("SMTP_PORT", "587") or 587)
    SMTP_USERNAME = os.environ.get("SMTP_USERNAME", "").strip()
    SMTP_PASSWORD = os.environ.get("SMTP_PASSWORD", "").strip()
    SMTP_FROM_EMAIL = os.environ.get("SMTP_FROM_EMAIL", "noreply@agenticeventplanner.local").strip()
    SMTP_USE_TLS = os.environ.get("SMTP_USE_TLS", "True").lower() in ("true", "1", "yes")

    # Supabase Auth & Profile Storage Config
    _raw_supa = os.environ.get("SUPABASE_URL", "").strip().rstrip("/")
    for _suffix in ("/rest/v1", "/auth/v1"):
        if _raw_supa.endswith(_suffix):
            _raw_supa = _raw_supa[: -len(_suffix)].rstrip("/")
    SUPABASE_URL = _raw_supa
    SUPABASE_ANON_KEY = os.environ.get("SUPABASE_ANON_KEY", "").strip()
    SUPABASE_SERVICE_ROLE_KEY = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()

    # Twilio SMS Provider Config (paired with Supabase Phone Auth)
    TWILIO_ACCOUNT_SID = os.environ.get("TWILIO_ACCOUNT_SID", "").strip()
    TWILIO_AUTH_TOKEN = os.environ.get("TWILIO_AUTH_TOKEN", "").strip()
    TWILIO_FROM_NUMBER = os.environ.get("TWILIO_FROM_NUMBER", "").strip()
    TWILIO_MESSAGING_SERVICE_SID = os.environ.get("TWILIO_MESSAGING_SERVICE_SID", "").strip()
    TWILIO_VERIFY_SERVICE_SID = os.environ.get("TWILIO_VERIFY_SERVICE_SID", "").strip()

    # OTP Security & Rate Limiting Policy
    OTP_EXPIRY_SECONDS = int(os.environ.get("OTP_EXPIRY_SECONDS", "300") or 300)
    OTP_RESEND_COOLDOWN_SECONDS = int(os.environ.get("OTP_RESEND_COOLDOWN_SECONDS", "60") or 60)
    OTP_MAX_ATTEMPTS = int(os.environ.get("OTP_MAX_ATTEMPTS", "5") or 5)
    OTP_RATE_LIMIT_PER_HOUR = int(os.environ.get("OTP_RATE_LIMIT_PER_HOUR", "10") or 10)

    # Manual UPI QR Code Payment & Admin Verification Config (100% Full Payment in One Transaction)
    MERCHANT_UPI_ID = os.environ.get("MERCHANT_UPI_ID", "").strip()
    UPI_QR_IMAGE_PATH = os.environ.get("UPI_QR_IMAGE_PATH", "").strip()
    ADMIN_EMAILS = os.environ.get("ADMIN_EMAILS", "").strip()
    PAYMENT_UPLOAD_DIR = os.path.join(INSTANCE_DIR, "payment_screenshots")
    os.makedirs(PAYMENT_UPLOAD_DIR, exist_ok=True)

    # Paths
    FRONTEND_DIR = os.path.join(BASE_DIR, "frontend")
    STATIC_DIR = os.path.join(BASE_DIR, "static")
    FAQ_KNOWLEDGE_BASE_PATH = os.path.join(BASE_DIR, "docs", "PROJECT_FAQ_KNOWLEDGE_BASE.md")
    GENERATED_REPORTS_DIR = os.path.join(BASE_DIR, "backend", "reports", "generated")
    os.makedirs(GENERATED_REPORTS_DIR, exist_ok=True)


class TestConfig(Config):
    """Configuration for automated test suite (isolated from local .env external secrets)."""

    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    WTF_CSRF_ENABLED = False
    AI_PROVIDER = "fallback"
    GEMINI_API_KEY = ""
    OPENAI_API_KEY = ""
    OPENROUTER_API_KEY = ""
    EXTERNAL_SEARCH_API_KEY = ""
    SUPABASE_URL = ""
    SUPABASE_ANON_KEY = ""
    SUPABASE_SERVICE_ROLE_KEY = ""
    SMTP_HOST = ""
    SMTP_USERNAME = ""
    SMTP_PASSWORD = ""
    TWILIO_ACCOUNT_SID = ""
    TWILIO_AUTH_TOKEN = ""
    TWILIO_FROM_NUMBER = ""
    TWILIO_MESSAGING_SERVICE_SID = ""
    TWILIO_VERIFY_SERVICE_SID = ""
    MERCHANT_UPI_ID = ""
    UPI_QR_IMAGE_PATH = ""
    ADMIN_EMAILS = ""
