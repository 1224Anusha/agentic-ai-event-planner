"""Server-side external provider credential inspection & live Supabase channel probing (never exposes secrets)."""

import os
from typing import Any, Dict, List, Optional
from dotenv import dotenv_values
import requests
from flask import current_app
from backend.config import BASE_DIR


CREDENTIAL_SPECS = [
    ("SUPABASE_URL", "Supabase project URL (https://<ref>.supabase.co)", "Supabase Auth", False),
    ("SUPABASE_ANON_KEY", "Supabase anon / publishable key", "Supabase Auth", False),
    ("SUPABASE_SERVICE_ROLE_KEY", "Supabase service-role / secret key", "Supabase Admin & Profile Sync", True),
    ("SMTP_HOST", "SMTP host (e.g. smtp.gmail.com)", "Email OTP / SMTP", False),
    ("SMTP_PORT", "SMTP port (e.g. 587)", "Email OTP / SMTP", False),
    ("SMTP_USERNAME", "SMTP username", "Email OTP / SMTP", False),
    ("SMTP_PASSWORD", "SMTP password / app password", "Email OTP / SMTP", True),
    ("TWILIO_ACCOUNT_SID", "Twilio Account SID (AC...)", "SMS OTP / Twilio", False),
    ("TWILIO_AUTH_TOKEN", "Twilio Auth Token", "SMS OTP / Twilio", True),
    ("TWILIO_FROM_NUMBER", "Twilio Verify Service SID (VA...) or Twilio sender number (+...)", "SMS OTP / Twilio", False),
    ("GEMINI_API_KEY", "Gemini API key", "Generative AI", True),
    ("OPENAI_API_KEY", "OpenAI API key (optional if Gemini used)", "Generative AI", True),
    ("OPENROUTER_API_KEY", "OpenRouter API key (powers RAG + Live DB Chatbot)", "RAG Chatbot LLM", True),
    ("EXTERNAL_SEARCH_API_KEY", "External Search API key", "Live Venue Search", True),
    ("MERCHANT_UPI_ID", "Merchant UPI ID (optional; Copy button shown when set)", "UPI QR Payment", False),
    ("ADMIN_EMAILS", "Comma-separated admin email addresses for payment verification", "Admin Access", False),
]


def sync_env_to_config() -> None:
    """Reload .env values into Flask config cleanly in non-test environments so edits apply immediately."""
    if current_app.config.get("TESTING"):
        return
    env_path = os.path.join(BASE_DIR, ".env")
    if not os.path.exists(env_path):
        return
    vals = dotenv_values(env_path)
    for k, v in vals.items():
        if v is None:
            continue
        cleaned = str(v).strip()
        if k == "SUPABASE_URL":
            cleaned = cleaned.rstrip("/")
            for suf in ("/rest/v1", "/auth/v1"):
                if cleaned.endswith(suf):
                    cleaned = cleaned[: -len(suf)].rstrip("/")
        if k == "SMTP_PORT" and cleaned.isdigit():
            current_app.config[k] = int(cleaned)
        elif k in ("SMTP_USE_TLS",):
            current_app.config[k] = cleaned.lower() in ("true", "1", "yes")
        else:
            current_app.config[k] = cleaned


def _cfg(key: str) -> str:
    return str(current_app.config.get(key, "") or "").strip()


def probe_supabase_auth_settings(supabase_url: str, anon_key: str) -> Optional[Dict[str, Any]]:
    """Query Supabase public /auth/v1/settings to verify whether Email & Phone auth are active."""
    if not supabase_url or not anon_key:
        return None
    try:
        resp = requests.get(
            f"{supabase_url.rstrip('/')}/auth/v1/settings",
            headers={"apikey": anon_key},
            timeout=5,
        )
        if resp.status_code == 200:
            data = resp.json() or {}
            ext = data.get("external") or {}
            return {
                "reachable": True,
                "email_enabled": bool(ext.get("email", True)),
                "phone_enabled": bool(ext.get("phone", False)),
                "disable_signup": bool(data.get("disable_signup", False)),
            }
        return {"reachable": False, "status_code": resp.status_code}
    except requests.RequestException:
        return {"reachable": False}


def get_provider_readiness(probe_live: bool = False) -> Dict[str, Any]:
    """Return boolean readiness flags, per-channel details, and missing key names without exposing secrets."""
    sync_env_to_config()
    supabase_url = _cfg("SUPABASE_URL")
    supabase_anon = _cfg("SUPABASE_ANON_KEY")
    supabase_srv = _cfg("SUPABASE_SERVICE_ROLE_KEY")

    smtp_host = _cfg("SMTP_HOST")
    smtp_user = _cfg("SMTP_USERNAME")
    smtp_pass = _cfg("SMTP_PASSWORD")

    tw_sid = _cfg("TWILIO_ACCOUNT_SID")
    tw_tok = _cfg("TWILIO_AUTH_TOKEN")
    tw_num = _cfg("TWILIO_FROM_NUMBER")
    tw_msid = _cfg("TWILIO_MESSAGING_SERVICE_SID")
    tw_verify = _cfg("TWILIO_VERIFY_SERVICE_SID")
    tw_sender = tw_verify or tw_msid or tw_num
    tw_tok_valid = bool(tw_tok and tw_tok != tw_sid and not tw_tok.startswith("AC"))

    supabase_auth_ready = bool(supabase_url and supabase_anon)
    supabase_admin_ready = bool(supabase_auth_ready and supabase_srv)
    smtp_ready = bool(smtp_host and smtp_user and smtp_pass)
    twilio_ready = bool(tw_sid and tw_tok_valid and tw_sender)

    live_settings = probe_supabase_auth_settings(supabase_url, supabase_anon) if (probe_live and supabase_auth_ready) else None

    email_missing: List[str] = []
    if not supabase_url:
        email_missing.append("SUPABASE_URL")
    if not supabase_anon:
        email_missing.append("SUPABASE_ANON_KEY")
    if not smtp_host:
        email_missing.append("SMTP_HOST")
    if not smtp_user:
        email_missing.append("SMTP_USERNAME")
    if not smtp_pass:
        email_missing.append("SMTP_PASSWORD")

    sms_missing: List[str] = []
    if not tw_sid:
        sms_missing.append("TWILIO_ACCOUNT_SID")
    if not tw_tok_valid:
        sms_missing.append("TWILIO_AUTH_TOKEN (must be your Twilio secret Auth Token, not Account SID)")
    if not tw_sender:
        sms_missing.append("TWILIO_VERIFY_SERVICE_SID (VA...) or TWILIO_FROM_NUMBER / TWILIO_MESSAGING_SERVICE_SID")

    email_otp_ready = bool(smtp_ready and (supabase_auth_ready or True))
    sms_otp_ready = bool(twilio_ready)

    supa_missing: List[str] = []
    if not supabase_url:
        supa_missing.append("SUPABASE_URL")
    if not supabase_anon:
        supa_missing.append("SUPABASE_ANON_KEY")
    if not supabase_srv:
        supa_missing.append("SUPABASE_SERVICE_ROLE_KEY")

    missing_keys: List[str] = []
    for env_key, _, _, _ in CREDENTIAL_SPECS:
        if env_key == "TWILIO_FROM_NUMBER":
            if not tw_sender:
                missing_keys.append("TWILIO_FROM_NUMBER / TWILIO_MESSAGING_SERVICE_SID")
        elif not _cfg(env_key):
            missing_keys.append(env_key)

    return {
        "supabase_auth_configured": supabase_auth_ready,
        "supabase_admin_configured": supabase_admin_ready,
        "smtp_configured": smtp_ready,
        "twilio_configured": twilio_ready,
        "email_otp_ready": email_otp_ready,
        "sms_otp_ready": sms_otp_ready,
        "supabase_live_settings": live_settings,
        "channels": {
            "supabase": {
                "ready": supabase_admin_ready,
                "label": "Connected" if supabase_admin_ready else ("Anon Only (Missing Service Role)" if supabase_auth_ready else "Not Configured"),
                "missing": supa_missing,
            },
            "email_otp": {
                "ready": email_otp_ready,
                "label": "Ready (Supabase + SMTP)" if email_otp_ready else "Missing Configuration",
                "missing": email_missing,
            },
            "sms_otp": {
                "ready": sms_otp_ready,
                "label": (
                    "Ready (Twilio Verify Active)"
                    if tw_verify
                    else ("Ready (Supabase + Twilio)" if sms_otp_ready else "Missing Configuration")
                ),
                "missing": sms_missing,
            },
        },
        "gemini_configured": bool(_cfg("GEMINI_API_KEY")),
        "openai_configured": bool(_cfg("OPENAI_API_KEY")),
        "external_search_configured": bool(_cfg("EXTERNAL_SEARCH_API_KEY")),
        "missing_credentials": missing_keys,
        "setup_hint": "Run 'python scripts/setup_credentials.py' on the server terminal to configure missing .env secrets.",
    }
