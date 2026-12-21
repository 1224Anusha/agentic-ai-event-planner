"""User, OTP Challenge metadata, and Auth Audit models (no plaintext OTPs ever stored)."""

from datetime import datetime, timezone
from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from backend.extensions import db


def utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    full_name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(180), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(256), nullable=False)
    organization = db.Column(db.String(150), default="")
    phone = db.Column(db.String(30), default="", index=True)
    role = db.Column(db.String(50), default="Event Organizer")

    # Supabase Auth & Real Dual-Channel Verification State
    supabase_user_id = db.Column(db.String(120), default="", index=True)
    email_verified = db.Column(db.Boolean, default=False, nullable=False)
    phone_verified = db.Column(db.Boolean, default=False, nullable=False)
    is_verified = db.Column(db.Boolean, default=False, nullable=False)
    verification_method = db.Column(db.String(30), default="dual", nullable=False)  # email | mobile | dual
    account_status = db.Column(db.String(50), default="Pending Verification", nullable=False)
    pending_email = db.Column(db.String(180), default="")
    pending_phone = db.Column(db.String(30), default="")
    last_verified_at = db.Column(db.DateTime, nullable=True)

    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    events = db.relationship(
        "Event", backref="owner", lazy=True, cascade="all, delete-orphan"
    )
    notifications = db.relationship(
        "Notification", backref="user", lazy=True, cascade="all, delete-orphan"
    )
    reports = db.relationship(
        "Report", backref="user", lazy=True, cascade="all, delete-orphan"
    )
    otp_challenges = db.relationship(
        "OtpChallenge", backref="user", lazy=True, cascade="all, delete-orphan"
    )

    def set_password(self, password: str) -> None:
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)

    @property
    def has_real_email(self) -> bool:
        e = str(self.email or "").strip().lower()
        return bool(e and not e.endswith("@phone.agenticevent.local"))

    def sync_verification_flags(self) -> None:
        method = str(self.verification_method or "dual").strip().lower()
        if method == "email":
            self.is_verified = bool(self.email_verified)
            if self.is_verified:
                self.account_status = "Verified"
                if not self.last_verified_at:
                    self.last_verified_at = utcnow()
            else:
                self.account_status = "Pending Verification"
            return
        if method == "mobile":
            self.is_verified = bool(self.phone_verified)
            if self.is_verified:
                self.account_status = "Verified"
                if not self.last_verified_at:
                    self.last_verified_at = utcnow()
            else:
                self.account_status = "Pending Verification"
            return

        self.is_verified = bool(self.email_verified and self.phone_verified)
        if self.is_verified:
            self.account_status = "Verified"
            if not self.last_verified_at:
                self.last_verified_at = utcnow()
        elif self.email_verified and not self.phone_verified:
            self.account_status = "Email Verified - Mobile Pending"
        elif self.phone_verified and not self.email_verified:
            self.account_status = "Mobile Verified - Email Pending"
        else:
            self.account_status = "Pending Verification"

    @property
    def is_admin(self) -> bool:
        from flask import current_app
        if str(self.role or "").strip().lower() == "admin":
            return True
        raw_admins = str(current_app.config.get("ADMIN_EMAILS", "") or "")
        admin_set = {e.strip().lower() for e in raw_admins.split(",") if e.strip()}
        return str(self.email or "").strip().lower() in admin_set

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "full_name": self.full_name,
            "email": self.email if self.has_real_email else "",
            "organization": self.organization or "",
            "phone": self.phone or "",
            "role": self.role or "Event Organizer",
            "is_admin": self.is_admin,
            "supabase_user_id": self.supabase_user_id or "",
            "verification_method": self.verification_method or "dual",
            "email_verified": bool(self.email_verified),
            "phone_verified": bool(self.phone_verified),
            "is_verified": bool(self.is_verified),
            "account_status": self.account_status or "Pending Verification",
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "last_verified_at": self.last_verified_at.isoformat() if self.last_verified_at else None,
        }


class OtpChallenge(db.Model):
    """Tracks OTP lifecycle, expiry, resend cooldown, and attempts WITHOUT storing plaintext OTPs."""

    __tablename__ = "otp_challenges"

    id = db.Column(db.Integer, primary_key=True)
    challenge_uid = db.Column(db.String(64), unique=True, nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True, index=True)
    channel = db.Column(db.String(20), nullable=False)  # email | sms
    purpose = db.Column(db.String(40), nullable=False)  # registration | password_reset | email_change | mobile_change
    target = db.Column(db.String(180), nullable=False, index=True)
    provider = db.Column(db.String(40), default="supabase", nullable=False)
    provider_status = db.Column(db.String(60), default="accepted", nullable=False)
    provider_ref = db.Column(db.String(160), default="")
    attempts_used = db.Column(db.Integer, default=0, nullable=False)
    max_attempts = db.Column(db.Integer, default=5, nullable=False)
    status = db.Column(db.String(30), default="Active", nullable=False)  # Active | Verified | Expired | Locked | Superseded
    ip_address = db.Column(db.String(64), default="")
    resend_available_at = db.Column(db.DateTime, nullable=False)
    expires_at = db.Column(db.DateTime, nullable=False)
    verified_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    def to_dict(self) -> dict:
        now = utcnow()
        resend_in = max(0, int((self.resend_available_at - now).total_seconds())) if self.resend_available_at else 0
        expires_in = max(0, int((self.expires_at - now).total_seconds())) if self.expires_at else 0
        return {
            "challenge_uid": self.challenge_uid,
            "channel": self.channel,
            "purpose": self.purpose,
            "provider": self.provider,
            "provider_status": self.provider_status,
            "attempts_used": self.attempts_used,
            "max_attempts": self.max_attempts,
            "status": self.status,
            "resend_in_seconds": resend_in,
            "expires_in_seconds": expires_in,
            "resend_available_at": self.resend_available_at.isoformat() if self.resend_available_at else None,
            "expires_at": self.expires_at.isoformat() if self.expires_at else None,
        }


class AuthAuditLog(db.Model):
    """Security audit log for registration, OTP delivery, verification, resets, and blocks (never stores secrets or OTPs)."""

    __tablename__ = "auth_audit_logs"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, nullable=True, index=True)
    action = db.Column(db.String(80), nullable=False, index=True)
    channel = db.Column(db.String(20), default="")
    target_masked = db.Column(db.String(180), default="")
    ip_address = db.Column(db.String(64), default="", index=True)
    status = db.Column(db.String(40), nullable=False)
    detail = db.Column(db.String(255), default="")
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "action": self.action,
            "channel": self.channel,
            "target_masked": self.target_masked,
            "status": self.status,
            "detail": self.detail,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
