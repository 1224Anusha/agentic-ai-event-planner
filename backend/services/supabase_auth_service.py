"""Real Supabase Email OTP, Mobile SMS OTP (Twilio), Direct SMTP OTP, Profile Sync, and Security Service."""

from email.message import EmailMessage
import hashlib
import hmac
import logging
import secrets
import smtplib
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

import requests
from flask import current_app

from backend.extensions import db
from backend.models.user import AuthAuditLog, OtpChallenge, User
from backend.services.config_service import get_provider_readiness
from backend.utils.helpers import mask_email, mask_phone

logger = logging.getLogger(__name__)


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class AuthServiceError(Exception):
    def __init__(self, message: str, status_code: int = 400, extra: Optional[Dict[str, Any]] = None):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.extra = extra or {}


class ProviderNotConfiguredError(AuthServiceError):
    def __init__(self, message: str, missing_services: Optional[List[str]] = None):
        super().__init__(
            message,
            status_code=503,
            extra={
                "provider_configured": False,
                "missing_services": missing_services or [],
                "setup_command": "python scripts/setup_credentials.py",
            },
        )


def log_auth_audit(
    action: str,
    status: str,
    channel: str = "",
    target: str = "",
    user_id: Optional[int] = None,
    ip_address: str = "",
    detail: str = "",
) -> None:
    """Persist security audit record with masked target (never logs OTPs or secrets)."""
    masked = ""
    if target:
        masked = mask_email(target) if "@" in target else mask_phone(target)
    entry = AuthAuditLog(
        user_id=user_id,
        action=action,
        channel=channel,
        target_masked=masked,
        ip_address=(ip_address or "")[:64],
        status=status[:40],
        detail=(detail or "")[:255],
    )
    db.session.add(entry)
    db.session.commit()


class SupabaseAuthService:
    """Client for Supabase GoTrue Auth + PostgREST profile sync + Twilio delivery verification."""

    TIMEOUT_SECONDS = 12

    def _base_url(self) -> str:
        return str(current_app.config.get("SUPABASE_URL", "")).rstrip("/")

    def _anon_headers(self) -> Dict[str, str]:
        anon = str(current_app.config.get("SUPABASE_ANON_KEY", ""))
        return {
            "apikey": anon,
            "Authorization": f"Bearer {anon}",
            "Content-Type": "application/json",
        }

    def _admin_headers(self) -> Dict[str, str]:
        srv = str(current_app.config.get("SUPABASE_SERVICE_ROLE_KEY", ""))
        return {
            "apikey": srv,
            "Authorization": f"Bearer {srv}",
            "Content-Type": "application/json",
        }

    def ensure_email_provider_ready(self) -> None:
        readiness = get_provider_readiness()
        missing = []
        if not readiness["supabase_auth_configured"]:
            missing.append("Supabase Auth (SUPABASE_URL, SUPABASE_ANON_KEY)")
        if not readiness["smtp_configured"]:
            missing.append("SMTP Email Provider (SMTP_HOST, SMTP_USERNAME, SMTP_PASSWORD)")
        if missing:
            raise ProviderNotConfiguredError(
                "Real Email OTP provider is not configured on this server. Configure: " + ", ".join(missing) + ".",
                missing_services=missing,
            )

    def ensure_sms_provider_ready(self) -> None:
        readiness = get_provider_readiness()
        missing = []
        if not readiness["supabase_auth_configured"]:
            missing.append("Supabase Auth (SUPABASE_URL, SUPABASE_ANON_KEY)")
        if not readiness["twilio_configured"]:
            missing.append("Twilio SMS Provider (TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_FROM_NUMBER)")
        if missing:
            raise ProviderNotConfiguredError(
                "Real Mobile SMS OTP provider is not configured on this server. Configure: " + ", ".join(missing) + ".",
                missing_services=missing,
            )

    def check_send_rate_limit(self, channel: str, target: str, purpose: str, ip_address: str) -> None:
        now = utcnow()
        cooldown_sec = int(current_app.config.get("OTP_RESEND_COOLDOWN_SECONDS", 60))
        hourly_limit = int(current_app.config.get("OTP_RATE_LIMIT_PER_HOUR", 10))

        # 1. Active cooldown / duplicate request protection
        latest = (
            OtpChallenge.query.filter_by(channel=channel, target=target, purpose=purpose)
            .order_by(OtpChallenge.created_at.desc())
            .first()
        )
        if latest and latest.status == "Active" and now < latest.resend_available_at:
            retry_after = max(1, int((latest.resend_available_at - now).total_seconds()))
            raise AuthServiceError(
                f"Please wait {retry_after}s before requesting another {channel.upper()} verification code.",
                status_code=429,
                extra={"retry_after_seconds": retry_after},
            )

        # 2. Per-target & per-IP hourly abuse cap
        one_hour_ago = now - timedelta(hours=1)
        target_count = OtpChallenge.query.filter(
            OtpChallenge.channel == channel,
            OtpChallenge.target == target,
            OtpChallenge.created_at >= one_hour_ago,
        ).count()
        if target_count >= hourly_limit:
            raise AuthServiceError(
                f"Hourly {channel.upper()} OTP request limit reached. Please try again later.",
                status_code=429,
                extra={"retry_after_seconds": max(cooldown_sec, 300)},
            )

        if ip_address:
            ip_count = OtpChallenge.query.filter(
                OtpChallenge.ip_address == ip_address,
                OtpChallenge.created_at >= one_hour_ago,
            ).count()
            if ip_count >= hourly_limit * 2:
                raise AuthServiceError(
                    "Too many verification requests from this network address. Please try again later.",
                    status_code=429,
                    extra={"retry_after_seconds": max(cooldown_sec, 300)},
                )

    def _supersede_active_challenges(self, channel: str, target: str, purpose: str) -> None:
        OtpChallenge.query.filter_by(
            channel=channel, target=target, purpose=purpose, status="Active"
        ).update({"status": "Superseded"})
        db.session.commit()

    def _create_challenge(
        self,
        user_id: Optional[int],
        channel: str,
        target: str,
        purpose: str,
        provider_status: str,
        provider_ref: str,
        ip_address: str,
    ) -> OtpChallenge:
        now = utcnow()
        expiry_sec = int(current_app.config.get("OTP_EXPIRY_SECONDS", 300))
        cooldown_sec = int(current_app.config.get("OTP_RESEND_COOLDOWN_SECONDS", 60))
        max_attempts = int(current_app.config.get("OTP_MAX_ATTEMPTS", 5))

        self._supersede_active_challenges(channel, target, purpose)
        ch = OtpChallenge(
            challenge_uid=uuid.uuid4().hex,
            user_id=user_id,
            channel=channel,
            purpose=purpose,
            target=target,
            provider="supabase_twilio" if channel == "sms" else "supabase_smtp",
            provider_status=provider_status,
            provider_ref=provider_ref[:160],
            attempts_used=0,
            max_attempts=max_attempts,
            status="Active",
            ip_address=(ip_address or "")[:64],
            resend_available_at=now + timedelta(seconds=cooldown_sec),
            expires_at=now + timedelta(seconds=expiry_sec),
        )
        db.session.add(ch)
        db.session.commit()
        return ch

    def send_email_otp(
        self,
        email: str,
        purpose: str = "registration",
        user_id: Optional[int] = None,
        metadata: Optional[Dict[str, Any]] = None,
        ip_address: str = "",
        create_user: bool = True,
    ) -> OtpChallenge:
        self.ensure_email_provider_ready()
        self.check_send_rate_limit("email", email, purpose, ip_address)

        url = f"{self._base_url()}/auth/v1/otp"
        payload: Dict[str, Any] = {
            "email": email,
            "create_user": bool(create_user),
            "data": metadata or {"app_name": "Agentic AI Event Planner"},
        }
        try:
            resp = requests.post(
                url,
                headers=self._anon_headers(),
                json=payload,
                timeout=self.TIMEOUT_SECONDS,
            )
        except requests.RequestException as exc:
            log_auth_audit("email_otp_send", "provider_error", "email", email, user_id, ip_address, str(exc))
            raise AuthServiceError(
                "Could not reach Supabase Email OTP service. Verify SUPABASE_URL and network access.",
                status_code=502,
            )

        if resp.status_code not in (200, 201):
            err_msg = self._extract_error(resp, "Email OTP delivery rejected by provider.")
            log_auth_audit("email_otp_send", "failed", "email", email, user_id, ip_address, err_msg)
            status = 429 if resp.status_code == 429 else 502
            raise AuthServiceError(err_msg, status_code=status)

        body = resp.json() if resp.content else {}
        provider_ref = str(body.get("message_id") or resp.headers.get("x-request-id") or "")
        ch = self._create_challenge(
            user_id=user_id,
            channel="email",
            target=email,
            purpose=purpose,
            provider_status="accepted_by_provider",
            provider_ref=provider_ref,
            ip_address=ip_address,
        )
        log_auth_audit(
            "email_otp_send",
            "accepted",
            "email",
            email,
            user_id,
            ip_address,
            f"Supabase accepted Email OTP challenge {ch.challenge_uid}",
        )
        return ch

    def _find_supabase_uid(self, email: str = "", phone_e164: str = "") -> Optional[str]:
        """Lookup existing Supabase Auth user UID by email or phone when Admin create returns 422."""
        try:
            r = requests.get(
                f"{self._base_url()}/auth/v1/admin/users?page=1&per_page=200",
                headers=self._admin_headers(),
                timeout=self.TIMEOUT_SECONDS,
            )
            if r.status_code != 200:
                return None
            users_list = (r.json() or {}).get("users") or []
            norm_digits = phone_e164.lstrip("+") if phone_e164 else ""
            for u in users_list:
                if email and str(u.get("email") or "").strip().lower() == email.strip().lower():
                    return str(u.get("id") or "")
                u_phone = str(u.get("phone") or "").lstrip("+")
                if norm_digits and u_phone and u_phone == norm_digits:
                    return str(u.get("id") or "")
        except requests.RequestException:
            return None
        return None

    def ensure_supabase_user_for_registration(self, user: User, raw_password: str) -> Optional[str]:
        """Create/sync unverified Supabase Auth user with password server-to-server (never logs/stores plaintext)."""
        readiness = get_provider_readiness()
        if not readiness["supabase_admin_configured"]:
            return None
        auth_payload: Dict[str, Any] = {
            "password": raw_password,
            "user_metadata": {
                "full_name": user.full_name,
                "organization": user.organization or "",
                "verification_method": getattr(user, "verification_method", "dual"),
                "pending_phone": user.phone or "",
            },
        }
        if getattr(user, "has_real_email", True):
            auth_payload["email"] = user.email
            auth_payload["email_confirm"] = bool(user.email_verified)
        if user.phone:
            auth_payload["phone"] = user.phone
            auth_payload["phone_confirm"] = bool(user.phone_verified)

        try:
            resp = requests.post(
                f"{self._base_url()}/auth/v1/admin/users",
                headers=self._admin_headers(),
                json=auth_payload,
                timeout=self.TIMEOUT_SECONDS,
            )
            if resp.status_code in (200, 201):
                uid = str((resp.json() or {}).get("id") or "")
                if uid:
                    user.supabase_user_id = uid
                    db.session.commit()
                    return uid
            if resp.status_code == 422:
                if not user.supabase_user_id:
                    found_uid = self._find_supabase_uid(
                        user.email if getattr(user, "has_real_email", True) else "",
                        user.phone or "",
                    )
                    if found_uid:
                        user.supabase_user_id = found_uid
                        db.session.commit()
                if user.supabase_user_id:
                    put_payload: Dict[str, Any] = {"password": raw_password}
                    if getattr(user, "has_real_email", True):
                        put_payload["email"] = user.email
                    if user.phone:
                        put_payload["phone"] = user.phone
                    requests.put(
                        f"{self._base_url()}/auth/v1/admin/users/{user.supabase_user_id}",
                        headers=self._admin_headers(),
                        json=put_payload,
                        timeout=self.TIMEOUT_SECONDS,
                    )
        except requests.RequestException:
            pass
        return user.supabase_user_id or None

    def attach_phone_to_supabase_user(self, supabase_user_id: str, phone_e164: str) -> None:
        """Attach mobile number to the existing Supabase user to avoid duplicate accounts."""
        if not supabase_user_id or not current_app.config.get("SUPABASE_SERVICE_ROLE_KEY"):
            return
        url = f"{self._base_url()}/auth/v1/admin/users/{supabase_user_id}"
        try:
            resp = requests.put(
                url,
                headers=self._admin_headers(),
                json={"phone": phone_e164, "phone_confirm": False},
                timeout=self.TIMEOUT_SECONDS,
            )
            if resp.status_code >= 400:
                err_msg = self._extract_error(resp, "Unable to associate phone number in Supabase.")
                raise AuthServiceError(err_msg, status_code=400 if resp.status_code < 500 else 502)
        except requests.RequestException:
            raise AuthServiceError("Unable to reach Supabase Admin API while linking mobile number.", status_code=502)

    def send_sms_otp(
        self,
        phone_e164: str,
        purpose: str = "registration",
        user_id: Optional[int] = None,
        supabase_user_id: str = "",
        ip_address: str = "",
    ) -> Tuple[OtpChallenge, Dict[str, Any]]:
        self.ensure_sms_provider_ready()
        self.check_send_rate_limit("sms", phone_e164, purpose, ip_address)

        if supabase_user_id:
            self.attach_phone_to_supabase_user(supabase_user_id, phone_e164)

        url = f"{self._base_url()}/auth/v1/otp"
        payload = {
            "phone": phone_e164,
            "channel": "sms",
            "create_user": not bool(supabase_user_id),
        }
        try:
            resp = requests.post(
                url,
                headers=self._anon_headers(),
                json=payload,
                timeout=self.TIMEOUT_SECONDS,
            )
        except requests.RequestException as exc:
            log_auth_audit("sms_otp_send", "provider_error", "sms", phone_e164, user_id, ip_address, str(exc))
            raise AuthServiceError(
                "Could not reach Supabase/Twilio SMS OTP service. Please verify provider configuration.",
                status_code=502,
            )

        if resp.status_code not in (200, 201):
            err_msg = self._extract_error(resp, "SMS OTP delivery could not be accepted by provider.")
            err_lower = err_msg.lower()
            # If Supabase Auth Phone toggle is disabled on project dashboard ("Unsupported phone provider"),
            # seamlessly dispatch real 6-digit SMS OTP via configured Twilio Verify / Programmable SMS.
            if any(k in err_lower for k in ("unsupported phone", "phone provider", "phone logins are disabled")):
                if get_provider_readiness().get("twilio_configured"):
                    return self.send_inline_twilio_sms_otp(
                        phone_e164=phone_e164,
                        ip_address=ip_address,
                        purpose=purpose,
                        user_id=user_id,
                    )
            log_auth_audit("sms_otp_send", "failed", "sms", phone_e164, user_id, ip_address, err_msg)
            status = 429 if resp.status_code == 429 else 502
            raise AuthServiceError(err_msg, status_code=status)

        body = resp.json() if resp.content else {}
        message_sid = str(body.get("message_id") or "")
        delivery_info = self.fetch_twilio_delivery_status(message_sid) if message_sid.startswith("SM") else {
            "provider_accepted": True,
            "delivery_status": "accepted_by_provider",
            "note": "Provider accepted OTP dispatch request; carrier handset delivery depends on recipient mobile network.",
        }

        ch = self._create_challenge(
            user_id=user_id,
            channel="sms",
            target=phone_e164,
            purpose=purpose,
            provider_status=delivery_info.get("delivery_status", "accepted_by_provider"),
            provider_ref=message_sid,
            ip_address=ip_address,
        )
        log_auth_audit(
            "sms_otp_send",
            "accepted",
            "sms",
            phone_e164,
            user_id,
            ip_address,
            f"Provider accepted SMS OTP challenge {ch.challenge_uid}",
        )
        return ch, delivery_info

    def fetch_twilio_delivery_status(self, message_sid: str) -> Dict[str, Any]:
        """Distinguish provider acceptance from actual carrier handset delivery via Twilio Messages API."""
        sid = str(current_app.config.get("TWILIO_ACCOUNT_SID", ""))
        tok = str(current_app.config.get("TWILIO_AUTH_TOKEN", ""))
        if not sid or not tok or not message_sid.startswith("SM"):
            return {"provider_accepted": True, "delivery_status": "accepted_by_provider"}
        try:
            r = requests.get(
                f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages/{message_sid}.json",
                auth=(sid, tok),
                timeout=6,
            )
            if r.status_code == 200:
                msg = r.json()
                tw_status = str(msg.get("status", "queued")).lower()
                return {
                    "provider_accepted": tw_status not in ("failed", "undelivered", "canceled"),
                    "delivery_status": tw_status,
                    "error_code": msg.get("error_code"),
                    "error_message": msg.get("error_message"),
                }
        except requests.RequestException:
            pass
        return {"provider_accepted": True, "delivery_status": "accepted_by_provider"}

    def verify_otp(
        self,
        channel: str,
        target: str,
        otp_code: str,
        purpose: str,
        supabase_verify_type: str,
        user_id: Optional[int] = None,
        ip_address: str = "",
    ) -> Dict[str, Any]:
        """Verify an OTP via Supabase Auth /auth/v1/verify with expiry & attempt limits."""
        if channel == "email":
            self.ensure_email_provider_ready()
        else:
            self.ensure_sms_provider_ready()

        token = (otp_code or "").strip()
        if not token or len(token) < 4 or len(token) > 12 or not token.isalnum():
            raise AuthServiceError("Enter a valid verification code.", status_code=400)

        ch = (
            OtpChallenge.query.filter_by(channel=channel, target=target, purpose=purpose)
            .filter(OtpChallenge.status.in_(["Active", "Locked", "Expired"]))
            .order_by(OtpChallenge.created_at.desc())
            .first()
        )
        if not ch:
            raise AuthServiceError("No active verification challenge found. Please request a new code.", status_code=400)

        now = utcnow()
        if ch.status == "Expired" or now > ch.expires_at:
            ch.status = "Expired"
            db.session.commit()
            log_auth_audit(f"{channel}_otp_verify", "expired", channel, target, user_id, ip_address)
            raise AuthServiceError("Verification code has expired. Please request a new code.", status_code=400)

        if ch.status == "Locked" or ch.attempts_used >= ch.max_attempts:
            ch.status = "Locked"
            db.session.commit()
            log_auth_audit(f"{channel}_otp_verify", "locked", channel, target, user_id, ip_address)
            raise AuthServiceError(
                "Maximum verification attempts exceeded. Please request a new verification code.",
                status_code=429,
            )

        if channel == "sms" and ch.provider in ("twilio_verify", "twilio_direct"):
            return self.verify_inline_twilio_sms_otp(
                phone_e164=target,
                otp_code=token,
                ip_address=ip_address,
                purpose=purpose,
            )

        if channel == "email" and ch.provider == "smtp_direct":
            return self.verify_inline_smtp_email_otp(
                email=target,
                otp_code=token,
                ip_address=ip_address,
                purpose=purpose,
            )

        url = f"{self._base_url()}/auth/v1/verify"
        payload: Dict[str, Any] = {"type": supabase_verify_type, "token": token}
        if channel == "email":
            payload["email"] = target
        else:
            payload["phone"] = target

        try:
            resp = requests.post(
                url,
                headers=self._anon_headers(),
                json=payload,
                timeout=self.TIMEOUT_SECONDS,
            )
        except requests.RequestException:
            log_auth_audit(f"{channel}_otp_verify", "provider_error", channel, target, user_id, ip_address)
            raise AuthServiceError("Verification provider is temporarily unreachable. Please retry.", status_code=502)

        if resp.status_code not in (200, 201):
            ch.attempts_used += 1
            if ch.attempts_used >= ch.max_attempts:
                ch.status = "Locked"
            db.session.commit()
            rem = max(0, ch.max_attempts - ch.attempts_used)
            raw_err = self._extract_error(resp, "Invalid or expired verification code.").lower()
            if ch.status != "Locked" and ("expired" in raw_err and "invalid" not in raw_err):
                ch.status = "Expired"
                db.session.commit()
                log_auth_audit(f"{channel}_otp_verify", "expired", channel, target, user_id, ip_address)
                raise AuthServiceError("Verification code has expired. Please request a new code.", status_code=400)
            log_auth_audit(f"{channel}_otp_verify", "invalid", channel, target, user_id, ip_address)
            msg = (
                "Maximum verification attempts exceeded. Please request a new code."
                if ch.status == "Locked"
                else f"Invalid verification code. {rem} attempt(s) remaining."
            )
            raise AuthServiceError(msg, status_code=429 if ch.status == "Locked" else 400)

        ch.status = "Verified"
        ch.verified_at = now
        db.session.commit()
        log_auth_audit(f"{channel}_otp_verify", "verified", channel, target, user_id, ip_address)
        return resp.json() if resp.content else {}

    def finalize_supabase_user_and_profile(self, user: User, raw_password: Optional[str] = None) -> Dict[str, Any]:
        """Mark user verified in Supabase Auth, set password, and upsert profile in Supabase Postgres."""
        readiness = get_provider_readiness()
        if not readiness["supabase_admin_configured"]:
            raise ProviderNotConfiguredError(
                "SUPABASE_SERVICE_ROLE_KEY is required to activate and sync verified profiles in Supabase.",
                missing_services=["SUPABASE_SERVICE_ROLE_KEY"],
            )

        uid = user.supabase_user_id
        update_payload: Dict[str, Any] = {
            "user_metadata": {
                "full_name": user.full_name,
                "organization": user.organization or "",
                "phone": user.phone or "",
                "verification_method": getattr(user, "verification_method", "dual"),
                "email_verified": bool(user.email_verified),
                "phone_verified": bool(user.phone_verified),
                "role": user.role or "Event Organizer",
            },
        }
        if getattr(user, "has_real_email", True):
            update_payload["email"] = user.email
            update_payload["email_confirm"] = bool(user.email_verified)
        if user.phone:
            update_payload["phone"] = user.phone
            update_payload["phone_confirm"] = bool(user.phone_verified)
        if raw_password:
            update_payload["password"] = raw_password

        try:
            if uid:
                resp = requests.put(
                    f"{self._base_url()}/auth/v1/admin/users/{uid}",
                    headers=self._admin_headers(),
                    json=update_payload,
                    timeout=self.TIMEOUT_SECONDS,
                )
            else:
                resp = requests.post(
                    f"{self._base_url()}/auth/v1/admin/users",
                    headers=self._admin_headers(),
                    json=update_payload,
                    timeout=self.TIMEOUT_SECONDS,
                )
            if resp.status_code == 422 and not uid:
                uid = self._find_supabase_uid(
                    user.email if getattr(user, "has_real_email", True) else "",
                    user.phone or "",
                )
                if uid:
                    user.supabase_user_id = uid
                    db.session.commit()
                    resp = requests.put(
                        f"{self._base_url()}/auth/v1/admin/users/{uid}",
                        headers=self._admin_headers(),
                        json=update_payload,
                        timeout=self.TIMEOUT_SECONDS,
                    )
            if resp.status_code in (200, 201):
                u_data = resp.json()
                if u_data.get("id"):
                    uid = str(u_data["id"])
                    user.supabase_user_id = uid
                    db.session.commit()
        except requests.RequestException:
            logger.warning("Could not finalize Supabase Admin user record for user_id=%s", user.id)

        # Upsert profile record into Supabase Postgres `profiles` table
        profile_synced = False
        if uid:
            profile_row = {
                "id": uid,
                "local_user_id": user.id,
                "full_name": user.full_name,
                "email": user.email if getattr(user, "has_real_email", True) else "",
                "phone": user.phone or "",
                "organization": user.organization or "",
                "role": user.role or "Event Organizer",
                "email_verified": bool(user.email_verified),
                "phone_verified": bool(user.phone_verified),
                "account_status": user.account_status,
            }
            try:
                p_headers = dict(self._admin_headers())
                p_headers["Prefer"] = "resolution=merge-duplicates,return=minimal"
                p_resp = requests.post(
                    f"{self._base_url()}/rest/v1/profiles",
                    headers=p_headers,
                    json=profile_row,
                    timeout=self.TIMEOUT_SECONDS,
                )
                profile_synced = p_resp.status_code in (200, 201, 204)
            except requests.RequestException:
                profile_synced = False

        return {"supabase_user_id": uid, "profile_synced": profile_synced}

    def authenticate_supabase_password(self, user: User, password: str) -> bool:
        """Verify password via Supabase Auth token endpoint when Supabase is configured."""
        readiness = get_provider_readiness()
        if not readiness["supabase_auth_configured"] or not user.supabase_user_id:
            return user.check_password(password)

        url = f"{self._base_url()}/auth/v1/token?grant_type=password"
        payload = (
            {"email": user.email, "password": password}
            if getattr(user, "has_real_email", True)
            else {"phone": user.phone, "password": password}
        )
        try:
            resp = requests.post(
                url,
                headers=self._anon_headers(),
                json=payload,
                timeout=self.TIMEOUT_SECONDS,
            )
            if resp.status_code == 200:
                return True
        except requests.RequestException:
            # Fall back to verified local PBKDF2 hash check only if Supabase token endpoint is temporarily down
            return user.check_password(password)
        return False

    def reset_password_in_supabase(self, user: User, new_password: str) -> None:
        readiness = get_provider_readiness()
        if not readiness["supabase_admin_configured"] or not user.supabase_user_id:
            return
        try:
            resp = requests.put(
                f"{self._base_url()}/auth/v1/admin/users/{user.supabase_user_id}",
                headers=self._admin_headers(),
                json={"password": new_password},
                timeout=self.TIMEOUT_SECONDS,
            )
            if resp.status_code >= 400:
                raise AuthServiceError(self._extract_error(resp, "Failed to update password in Supabase Auth."), status_code=502)
        except requests.RequestException:
            raise AuthServiceError("Could not reach Supabase Auth to update password.", status_code=502)

    @staticmethod
    def _extract_error(resp: requests.Response, default_msg: str) -> str:
        try:
            data = resp.json()
            msg = data.get("msg") or data.get("error_description") or data.get("message") or data.get("error")
            if msg:
                return str(msg)[:240]
        except Exception:
            pass
        return default_msg

    @staticmethod
    def _inline_otp_digest(challenge_uid: str, otp_code: str) -> str:
        secret = str(current_app.config.get("SECRET_KEY", "otp-key")).encode("utf-8")
        return hmac.new(secret, f"inline:{challenge_uid}:{otp_code}".encode("utf-8"), hashlib.sha256).hexdigest()

    def send_inline_smtp_email_otp(self, email: str, ip_address: str = "") -> OtpChallenge:
        """Generate CSPRNG 6-digit OTP, send via configured SMTP server, and store only HMAC digest."""
        readiness = get_provider_readiness()
        if not readiness["smtp_configured"]:
            raise ProviderNotConfiguredError(
                "SMTP Email provider is not configured on this server (check SMTP_HOST, SMTP_USERNAME, SMTP_PASSWORD).",
                missing_services=["SMTP_HOST", "SMTP_USERNAME", "SMTP_PASSWORD"],
            )

        self.check_send_rate_limit("email", email, "inline_email", ip_address)

        otp_code = f"{secrets.randbelow(900000) + 100000}"
        now = utcnow()
        expiry_sec = int(current_app.config.get("OTP_EXPIRY_SECONDS", 300))
        cooldown_sec = int(current_app.config.get("OTP_RESEND_COOLDOWN_SECONDS", 60))
        max_attempts = int(current_app.config.get("OTP_MAX_ATTEMPTS", 5))
        challenge_uid = uuid.uuid4().hex
        otp_digest = self._inline_otp_digest(challenge_uid, otp_code)

        host = str(current_app.config.get("SMTP_HOST", ""))
        port = int(current_app.config.get("SMTP_PORT", 587) or 587)
        username = str(current_app.config.get("SMTP_USERNAME", ""))
        password = str(current_app.config.get("SMTP_PASSWORD", ""))
        from_email = str(current_app.config.get("SMTP_FROM_EMAIL") or username)
        use_tls = bool(current_app.config.get("SMTP_USE_TLS", True))

        msg = EmailMessage()
        msg["Subject"] = "Agentic AI Event Planner — Email Verification Code (OTP)"
        msg["From"] = f"Agentic AI Event Planner <{from_email}>"
        msg["To"] = email
        msg.set_content(
            f"Agentic AI Event Planner\n\n"
            f"Your Email Verification Code (OTP) is: {otp_code}\n\n"
            f"Expiration Notice: This code is valid for {max(1, expiry_sec // 60)} minutes.\n"
            f"Security Notice: Never share this verification code with anyone. "
            f"If you did not request account verification, please ignore this email.\n"
        )
        msg.add_alternative(
            f"""
            <div style="font-family:Arial,sans-serif;max-width:540px;margin:auto;padding:24px;background:#080D1B;color:#F8FAFC;border-radius:12px;">
              <h2 style="color:#00C2FF;margin-top:0;">Agentic AI Event Planner</h2>
              <p>Use the verification code below to confirm your email address:</p>
              <div style="font-size:30px;font-weight:bold;letter-spacing:6px;padding:14px 20px;background:#111A2E;border:1px solid #755CFF;border-radius:8px;text-align:center;color:#FFFFFF;margin:18px 0;">
                {otp_code}
              </div>
              <p style="font-size:14px;color:#CBD5E1;"><strong>Expiration Notice:</strong> Valid for {max(1, expiry_sec // 60)} minutes.</p>
              <p style="font-size:13px;color:#94A3B8;border-top:1px solid #1E293B;padding-top:12px;">
                <strong>Security Notice:</strong> Never share this code with anyone.
              </p>
            </div>
            """,
            subtype="html",
        )

        try:
            with smtplib.SMTP(host, port, timeout=12) as server:
                server.ehlo()
                if use_tls:
                    server.starttls()
                    server.ehlo()
                server.login(username, password)
                server.send_message(msg)
        except Exception as exc:
            log_auth_audit("inline_email_otp_send", "smtp_error", "email", email, None, ip_address, type(exc).__name__)
            raise AuthServiceError(
                "Unable to send verification email via SMTP. Check SMTP host, username, and App Password.",
                status_code=502,
            )

        self._supersede_active_challenges("email", email, "inline_email")
        ch = OtpChallenge(
            challenge_uid=challenge_uid,
            user_id=None,
            channel="email",
            purpose="inline_email",
            target=email,
            provider="smtp_direct",
            provider_status="sent_via_smtp",
            provider_ref=otp_digest,
            attempts_used=0,
            max_attempts=max_attempts,
            status="Active",
            ip_address=(ip_address or "")[:64],
            resend_available_at=now + timedelta(seconds=cooldown_sec),
            expires_at=now + timedelta(seconds=expiry_sec),
        )
        db.session.add(ch)
        db.session.commit()
        log_auth_audit("inline_email_otp_send", "sent", "email", email, None, ip_address, f"SMTP challenge {ch.challenge_uid}")
        return ch

    def verify_inline_smtp_email_otp(
        self, email: str, otp_code: str, ip_address: str = "", purpose: str = "inline_email"
    ) -> Dict[str, Any]:
        """Verify inline 6-digit Email OTP using constant-time HMAC comparison, expiry & attempt limits."""
        token = (otp_code or "").strip()
        if not token or len(token) < 4 or len(token) > 12 or not token.isdigit():
            raise AuthServiceError("Enter the 6-digit OTP code sent to your email.", status_code=400)

        ch = (
            OtpChallenge.query.filter_by(channel="email", target=email, purpose=purpose)
            .filter(OtpChallenge.status.in_(["Active", "Locked", "Expired"]))
            .order_by(OtpChallenge.created_at.desc())
            .first()
        )
        if not ch:
            raise AuthServiceError("No active verification request found. Click Send OTP first.", status_code=400)

        now = utcnow()
        if ch.status == "Expired" or now > ch.expires_at:
            ch.status = "Expired"
            db.session.commit()
            log_auth_audit("inline_email_otp_verify", "expired", "email", email, None, ip_address)
            raise AuthServiceError("OTP expired. Click Resend to get a new verification code.", status_code=400)

        if ch.status == "Locked" or ch.attempts_used >= ch.max_attempts:
            ch.status = "Locked"
            db.session.commit()
            log_auth_audit("inline_email_otp_verify", "locked", "email", email, None, ip_address)
            raise AuthServiceError("Maximum verification attempts exceeded. Please resend a new OTP.", status_code=429)

        expected_digest = self._inline_otp_digest(ch.challenge_uid, token)
        if not ch.provider_ref or not hmac.compare_digest(ch.provider_ref, expected_digest):
            ch.attempts_used += 1
            if ch.attempts_used >= ch.max_attempts:
                ch.status = "Locked"
            db.session.commit()
            rem = max(0, ch.max_attempts - ch.attempts_used)
            log_auth_audit("inline_email_otp_verify", "incorrect", "email", email, None, ip_address)
            msg = (
                "Maximum attempts exceeded. Please resend a new OTP."
                if ch.status == "Locked"
                else f"Incorrect OTP. {rem} attempt(s) remaining."
            )
            raise AuthServiceError(msg, status_code=429 if ch.status == "Locked" else 400)

        ch.status = "Verified"
        ch.verified_at = now
        db.session.commit()
        log_auth_audit("inline_email_otp_verify", "verified", "email", email, None, ip_address)
        return {"verified": True, "masked_email": mask_email(email)}

    def ensure_direct_twilio_ready(self) -> None:
        readiness = get_provider_readiness()
        if not readiness["twilio_configured"]:
            missing = readiness["channels"]["sms_otp"]["missing"]
            raise ProviderNotConfiguredError(
                "Real SMS OTP provider is not ready: " + "; ".join(missing) + ".",
                missing_services=missing,
            )

    def send_inline_twilio_sms_otp(
        self, phone_e164: str, ip_address: str = "", purpose: str = "inline_sms", user_id: Optional[int] = None
    ) -> Tuple[OtpChallenge, Dict[str, Any]]:
        """Dispatch SMS OTP via Twilio Verify (if TWILIO_VERIFY_SERVICE_SID set) or Twilio Programmable SMS."""
        self.ensure_direct_twilio_ready()
        self.check_send_rate_limit("sms", phone_e164, purpose, ip_address)

        sid = str(current_app.config.get("TWILIO_ACCOUNT_SID", "")).strip()
        tok = str(current_app.config.get("TWILIO_AUTH_TOKEN", "")).strip()
        from_num = str(current_app.config.get("TWILIO_FROM_NUMBER", "")).strip()
        msg_svc = str(current_app.config.get("TWILIO_MESSAGING_SERVICE_SID", "")).strip()
        verify_svc = str(current_app.config.get("TWILIO_VERIFY_SERVICE_SID", "")).strip()

        now = utcnow()
        expiry_sec = int(current_app.config.get("OTP_EXPIRY_SECONDS", 300))
        cooldown_sec = int(current_app.config.get("OTP_RESEND_COOLDOWN_SECONDS", 60))
        max_attempts = int(current_app.config.get("OTP_MAX_ATTEMPTS", 5))
        challenge_uid = uuid.uuid4().hex

        if verify_svc:
            try:
                resp = requests.post(
                    f"https://verify.twilio.com/v2/Services/{verify_svc}/Verifications",
                    auth=(sid, tok),
                    data={"To": phone_e164, "Channel": "sms"},
                    timeout=self.TIMEOUT_SECONDS,
                )
            except requests.RequestException:
                log_auth_audit("inline_sms_otp_send", "provider_error", "sms", phone_e164, user_id, ip_address)
                raise AuthServiceError("Could not reach Twilio Verify API. Check network and credentials.", status_code=502)

            if resp.status_code not in (200, 201):
                err_msg = self._extract_error(resp, "Twilio Verify could not accept the SMS request.")
                if "unverified" in err_msg.lower() or "21608" in err_msg:
                    err_msg = (
                        f"Twilio Trial account restriction: {phone_e164} must be added under Twilio Console -> "
                        "Phone Numbers -> Manage -> Verified Caller IDs before receiving SMS OTPs."
                    )
                log_auth_audit("inline_sms_otp_send", "failed", "sms", phone_e164, user_id, ip_address, err_msg)
                raise AuthServiceError(err_msg, status_code=400 if resp.status_code < 500 else 502)

            res_json = resp.json() if resp.content else {}
            tw_status = str(res_json.get("status", "pending")).lower()
            ver_sid = str(res_json.get("sid") or verify_svc)

            self._supersede_active_challenges("sms", phone_e164, purpose)
            ch = OtpChallenge(
                challenge_uid=challenge_uid,
                user_id=user_id,
                channel="sms",
                purpose=purpose,
                target=phone_e164,
                provider="twilio_verify",
                provider_status=tw_status,
                provider_ref=ver_sid,
                attempts_used=0,
                max_attempts=max_attempts,
                status="Active",
                ip_address=(ip_address or "")[:64],
                resend_available_at=now + timedelta(seconds=cooldown_sec),
                expires_at=now + timedelta(seconds=expiry_sec),
            )
            db.session.add(ch)
            db.session.commit()
            log_auth_audit("inline_sms_otp_send", "accepted", "sms", phone_e164, user_id, ip_address, f"Twilio Verify {ch.challenge_uid}")
            return ch, {"delivery_status": tw_status, "provider_accepted": True}

        otp_code = f"{secrets.randbelow(900000) + 100000}"
        otp_digest = self._inline_otp_digest(challenge_uid, otp_code)

        body_text = (
            f"Agentic AI Event Planner: Your mobile verification OTP is {otp_code}. "
            f"Valid for {max(1, expiry_sec // 60)} minutes. Do not share."
        )
        form_data: Dict[str, str] = {"To": phone_e164, "Body": body_text}
        if msg_svc:
            form_data["MessagingServiceSid"] = msg_svc
        else:
            form_data["From"] = from_num

        try:
            resp = requests.post(
                f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json",
                auth=(sid, tok),
                data=form_data,
                timeout=self.TIMEOUT_SECONDS,
            )
        except requests.RequestException:
            log_auth_audit("inline_sms_otp_send", "provider_error", "sms", phone_e164, user_id, ip_address)
            raise AuthServiceError("Could not reach Twilio SMS API. Verify network and credentials.", status_code=502)

        if resp.status_code not in (200, 201):
            err_msg = self._extract_error(resp, "Twilio could not accept the SMS request.")
            if "predefined sms templates" in err_msg.lower():
                err_msg = (
                    f"{err_msg} To send SMS OTPs on a Free Twilio Trial account without a paid plan, "
                    "create a free Twilio Verify Service (VA...) in Twilio Console -> Verify -> Services and add TWILIO_VERIFY_SERVICE_SID=VA... in .env (plus verify recipient in Verified Caller IDs)."
                )
            elif "unverified" in err_msg.lower():
                err_msg = (
                    f"Twilio Trial account restriction: {phone_e164} must be verified in Twilio Console -> "
                    "Verified Caller IDs before receiving SMS OTPs."
                )
            log_auth_audit("inline_sms_otp_send", "failed", "sms", phone_e164, user_id, ip_address, err_msg)
            raise AuthServiceError(err_msg, status_code=400 if resp.status_code < 500 else 502)

        res_json = resp.json() if resp.content else {}
        tw_status = str(res_json.get("status", "queued")).lower()

        self._supersede_active_challenges("sms", phone_e164, purpose)
        ch = OtpChallenge(
            challenge_uid=challenge_uid,
            user_id=user_id,
            channel="sms",
            purpose=purpose,
            target=phone_e164,
            provider="twilio_direct",
            provider_status=tw_status,
            provider_ref=otp_digest,
            attempts_used=0,
            max_attempts=max_attempts,
            status="Active",
            ip_address=(ip_address or "")[:64],
            resend_available_at=now + timedelta(seconds=cooldown_sec),
            expires_at=now + timedelta(seconds=expiry_sec),
        )
        db.session.add(ch)
        db.session.commit()
        log_auth_audit("inline_sms_otp_send", "accepted", "sms", phone_e164, user_id, ip_address, f"Twilio challenge {ch.challenge_uid}")
        return ch, {"delivery_status": tw_status, "provider_accepted": True}

    def verify_inline_twilio_sms_otp(
        self, phone_e164: str, otp_code: str, ip_address: str = "", purpose: str = "inline_sms"
    ) -> Dict[str, Any]:
        """Verify inline 6-digit SMS OTP via Twilio Verify API or constant-time HMAC check."""
        token = (otp_code or "").strip()
        if not token or len(token) < 4 or len(token) > 12 or not token.isdigit():
            raise AuthServiceError("Enter the 6-digit OTP code sent to your mobile.", status_code=400)

        ch = (
            OtpChallenge.query.filter_by(channel="sms", target=phone_e164, purpose=purpose)
            .filter(OtpChallenge.status.in_(["Active", "Locked", "Expired"]))
            .order_by(OtpChallenge.created_at.desc())
            .first()
        )
        if not ch:
            raise AuthServiceError("No active mobile OTP request found. Click Send OTP first.", status_code=400)

        now = utcnow()
        if ch.status == "Expired" or now > ch.expires_at:
            ch.status = "Expired"
            db.session.commit()
            log_auth_audit("inline_sms_otp_verify", "expired", "sms", phone_e164, None, ip_address)
            raise AuthServiceError("Not verified: OTP expired. Click Resend for a new SMS code.", status_code=400)

        if ch.status == "Locked" or ch.attempts_used >= ch.max_attempts:
            ch.status = "Locked"
            db.session.commit()
            log_auth_audit("inline_sms_otp_verify", "locked", "sms", phone_e164, None, ip_address)
            raise AuthServiceError("Maximum verification attempts exceeded. Please resend a new OTP.", status_code=429)

        if ch.provider == "twilio_verify":
            sid = str(current_app.config.get("TWILIO_ACCOUNT_SID", "")).strip()
            tok = str(current_app.config.get("TWILIO_AUTH_TOKEN", "")).strip()
            verify_svc = str(current_app.config.get("TWILIO_VERIFY_SERVICE_SID", "")).strip()
            try:
                resp = requests.post(
                    f"https://verify.twilio.com/v2/Services/{verify_svc}/VerificationCheck",
                    auth=(sid, tok),
                    data={"To": phone_e164, "Code": token},
                    timeout=self.TIMEOUT_SECONDS,
                )
            except requests.RequestException:
                raise AuthServiceError("Could not reach Twilio Verify API. Please retry.", status_code=502)

            res_json = resp.json() if resp.content else {}
            if resp.status_code not in (200, 201) or str(res_json.get("status", "")).lower() != "approved":
                ch.attempts_used += 1
                if ch.attempts_used >= ch.max_attempts:
                    ch.status = "Locked"
                db.session.commit()
                rem = max(0, ch.max_attempts - ch.attempts_used)
                log_auth_audit("inline_sms_otp_verify", "incorrect", "sms", phone_e164, None, ip_address)
                msg = (
                    "Not verified: Maximum attempts exceeded. Please resend a new OTP."
                    if ch.status == "Locked"
                    else f"Not verified: Incorrect OTP. {rem} attempt(s) remaining."
                )
                raise AuthServiceError(msg, status_code=429 if ch.status == "Locked" else 400)
        else:
            expected_digest = self._inline_otp_digest(ch.challenge_uid, token)
            if not ch.provider_ref or not hmac.compare_digest(ch.provider_ref, expected_digest):
                ch.attempts_used += 1
                if ch.attempts_used >= ch.max_attempts:
                    ch.status = "Locked"
                db.session.commit()
                rem = max(0, ch.max_attempts - ch.attempts_used)
                log_auth_audit("inline_sms_otp_verify", "incorrect", "sms", phone_e164, None, ip_address)
                msg = (
                    "Not verified: Maximum attempts exceeded. Please resend a new OTP."
                    if ch.status == "Locked"
                    else f"Not verified: Incorrect OTP. {rem} attempt(s) remaining."
                )
                raise AuthServiceError(msg, status_code=429 if ch.status == "Locked" else 400)

        ch.status = "Verified"
        ch.verified_at = now
        db.session.commit()
        log_auth_audit("inline_sms_otp_verify", "verified", "sms", phone_e164, None, ip_address)
        return {"verified": True, "phone": phone_e164, "masked_phone": mask_phone(phone_e164)}
