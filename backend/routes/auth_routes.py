"""Authentication, Real Email OTP, Mobile SMS OTP, Password Reset, and Profile Verification REST APIs."""

import re
from flask import Blueprint, jsonify, request, session
from flask_login import current_user, login_required, login_user, logout_user

from backend.extensions import db
from backend.models.user import AuthAuditLog, OtpChallenge, User
from backend.services.config_service import get_provider_readiness
from backend.services.notification_service import create_notification
from backend.services.supabase_auth_service import (
    AuthServiceError,
    SupabaseAuthService,
    log_auth_audit,
)
from backend.utils.helpers import mask_email, mask_phone, normalize_e164_phone

auth_bp = Blueprint("auth", __name__, url_prefix="/api/auth")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _client_ip() -> str:
    forwarded = request.headers.get("X-Forwarded-For", "").split(",")[0].strip()
    return forwarded or (request.remote_addr or "")


def _pending_user() -> User | None:
    if current_user.is_authenticated and not current_user.is_verified:
        return current_user
    uid = session.get("pending_verification_user_id")
    if not uid:
        return None
    return db.session.get(User, int(uid))


def _auth_err_response(err: AuthServiceError):
    payload = {"error": err.message}
    payload.update(err.extra or {})
    return jsonify(payload), err.status_code


@auth_bp.get("/provider-status")
def provider_status():
    """Return non-secret boolean & per-channel status of configured external providers."""
    probe_live = str(request.args.get("live", "")).lower() in ("1", "true", "yes")
    return jsonify(get_provider_readiness(probe_live=probe_live)), 200


@auth_bp.post("/register")
def register():
    """Validate registration fields, enforce Email or Mobile OTP verification (or dual), save to Supabase & log in."""
    data = request.get_json(silent=True) or {}
    verification_method = str(data.get("verification_method") or "dual").strip().lower()
    if verification_method not in ("email", "mobile", "dual"):
        verification_method = "dual"

    full_name = str(data.get("full_name", "")).strip()
    raw_email = str(data.get("email", "")).strip().lower()
    raw_phone = str(data.get("phone", "") or data.get("mobile", "")).strip()
    password = str(data.get("password", ""))
    confirm_password = str(data.get("confirm_password", ""))
    organization = str(data.get("organization", "")).strip()
    ip = _client_ip()

    if len(full_name) < 2:
        return jsonify({"error": "Full name must be at least 2 characters."}), 400
    if len(password) < 8:
        return jsonify({"error": "Password must be at least 8 characters for account security."}), 400
    if not confirm_password or password != confirm_password:
        return jsonify({"error": "Password and Confirm Password must match."}), 400

    email = raw_email
    phone_e164 = ""
    if verification_method == "email":
        if not EMAIL_RE.match(email):
            return jsonify({"error": "Please enter a valid email address."}), 400
        if raw_phone:
            phone_e164, phone_err = normalize_e164_phone(raw_phone)
            if phone_err or not phone_e164:
                return jsonify({"error": phone_err or "Valid mobile number is required."}), 400
    elif verification_method == "mobile":
        phone_e164, phone_err = normalize_e164_phone(raw_phone)
        if phone_err or not phone_e164:
            return jsonify({"error": phone_err or "Valid mobile number (+91...) is required."}), 400
        if email:
            if not EMAIL_RE.match(email):
                return jsonify({"error": "Please enter a valid email address."}), 400
        else:
            email = f"mobile.{phone_e164.lstrip('+')}@phone.agenticevent.local"
    else:
        if not EMAIL_RE.match(email):
            return jsonify({"error": "Please enter a valid email address."}), 400
        phone_e164, phone_err = normalize_e164_phone(raw_phone)
        if phone_err or not phone_e164:
            return jsonify({"error": phone_err or "Valid mobile number is required."}), 400

    # Prevent duplicate verified email or verified mobile accounts
    existing_email = User.query.filter_by(email=email).first()
    if existing_email and existing_email.is_verified:
        return jsonify({"error": "An account with this email address is already registered and verified."}), 409

    existing_phone = User.query.filter_by(phone=phone_e164).first() if phone_e164 else None
    if existing_phone and existing_phone.is_verified:
        return jsonify({"error": "An account with this mobile number is already registered and verified."}), 409
    if existing_phone and existing_email and existing_phone.id != existing_email.id:
        return jsonify({"error": "This mobile number is already linked to another registration."}), 409
    if existing_phone and not existing_email:
        if verification_method == "mobile":
            if existing_phone.has_real_email and not raw_email:
                # Detach phone from an incomplete unverified email draft instead of overwriting its identity
                existing_phone.phone = ""
                db.session.commit()
            else:
                existing_email = existing_phone
        else:
            return jsonify({"error": "This mobile number is already linked to an active registration."}), 409

    supa = SupabaseAuthService()
    from datetime import timedelta
    from backend.services.supabase_auth_service import utcnow

    inline_verified = bool(raw_email and session.get("inline_verified_email") == raw_email)
    inline_phone_verified = bool(phone_e164 and session.get("inline_verified_phone") == phone_e164)

    verified_email_ch = None
    verified_sms_ch = None
    recent_cutoff = utcnow() - timedelta(minutes=15)
    if not inline_verified and raw_email:
        verified_email_ch = (
            OtpChallenge.query.filter_by(channel="email", target=raw_email, purpose="inline_email", status="Verified")
            .filter(OtpChallenge.verified_at >= recent_cutoff)
            .order_by(OtpChallenge.verified_at.desc())
            .first()
        )
        if verified_email_ch:
            inline_verified = True

    if not inline_phone_verified and phone_e164:
        verified_sms_ch = (
            OtpChallenge.query.filter_by(channel="sms", target=phone_e164, purpose="inline_sms", status="Verified")
            .filter(OtpChallenge.verified_at >= recent_cutoff)
            .order_by(OtpChallenge.verified_at.desc())
            .first()
        )
        if verified_sms_ch:
            inline_phone_verified = True

    if verification_method == "email" and not inline_verified:
        return jsonify({"error": "Please verify your email address with OTP before creating your account."}), 400
    if verification_method == "mobile" and not inline_phone_verified:
        return jsonify({"error": "Please verify your mobile number with SMS OTP before creating your account."}), 400

    if verification_method == "dual":
        try:
            if not inline_verified:
                supa.ensure_email_provider_ready()
            if not inline_phone_verified:
                supa.ensure_sms_provider_ready()
        except AuthServiceError as exc:
            log_auth_audit("register_init", "provider_unconfigured", "email", email, None, ip, exc.message)
            return _auth_err_response(exc)

    verified_now = (
        inline_verified
        if verification_method == "email"
        else (inline_phone_verified if verification_method == "mobile" else bool(inline_verified and inline_phone_verified))
    )
    initial_status = (
        "Verified"
        if verified_now
        else ("Email Verified - Mobile Pending" if inline_verified else "Pending Verification")
    )

    user = existing_email
    if not user:
        user = User(
            full_name=full_name,
            email=email,
            organization=organization,
            phone=phone_e164,
            verification_method=verification_method,
            email_verified=bool(inline_verified),
            phone_verified=bool(inline_phone_verified),
            is_verified=verified_now,
            account_status=initial_status,
        )
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
    else:
        user.full_name = full_name
        user.organization = organization
        user.email = email
        user.phone = phone_e164
        user.verification_method = verification_method
        user.email_verified = bool(inline_verified)
        user.phone_verified = bool(inline_phone_verified)
        user.sync_verification_flags()
        user.set_password(password)
        db.session.commit()

    if verified_email_ch:
        verified_email_ch.status = "Consumed"
    if verified_sms_ch:
        verified_sms_ch.status = "Consumed"
    if verified_email_ch or verified_sms_ch:
        db.session.commit()

    supa.ensure_supabase_user_for_registration(user, password)

    if verified_now:
        sync_info = {}
        try:
            if get_provider_readiness()["supabase_admin_configured"]:
                sync_info = supa.finalize_supabase_user_and_profile(user, raw_password=password)
        except AuthServiceError:
            sync_info = {"profile_synced": False}
        session.pop("inline_verified_email", None)
        session.pop("inline_verified_phone", None)
        session.pop("pending_verification_user_id", None)
        next_url = str(data.get("next") or "/dashboard")
        if not next_url.startswith("/") or next_url.startswith("//"):
            next_url = "/dashboard"
        login_user(user, remember=True)
        create_notification(
            user_id=user.id,
            title="Account Verified & Created",
            message=f"Welcome {user.full_name}! Your account has been verified and activated.",
            category="success",
        )
        return jsonify(
            {
                "message": "Account created and verified successfully!",
                "requires_verification": False,
                "verified": True,
                "redirect_url": next_url,
                "user": user.to_dict(),
                "supabase_sync": sync_info,
            }
        ), 201

    if inline_verified:
        try:
            sms_ch, sms_info = supa.send_sms_otp(
                phone_e164=user.phone,
                purpose="registration",
                user_id=user.id,
                supabase_user_id=user.supabase_user_id,
                ip_address=ip,
            )
        except AuthServiceError as exc:
            return _auth_err_response(exc)
        session["pending_verification_user_id"] = user.id
        session["pending_verification_next"] = str(data.get("next") or "/dashboard")
        session.pop("inline_verified_email", None)
        return jsonify(
            {
                "message": f"Email verified. SMS OTP sent to {mask_phone(user.phone)} to complete registration.",
                "requires_verification": True,
                "next_step": "verify_mobile_otp",
                "redirect_url": "/verify-otp",
                "user": user.to_dict(),
                "masked_email": mask_email(user.email),
                "masked_phone": mask_phone(user.phone),
                "challenge": sms_ch.to_dict(),
                "sms_delivery_info": sms_info,
            }
        ), 201

    try:
        challenge = supa.send_email_otp(
            email=email,
            purpose="registration",
            user_id=user.id,
            metadata={"full_name": full_name, "phone": phone_e164, "app_name": "Agentic AI Event Planner"},
            ip_address=ip,
            create_user=not bool(user.supabase_user_id),
        )
    except AuthServiceError as exc:
        return _auth_err_response(exc)

    session["pending_verification_user_id"] = user.id
    session["pending_verification_next"] = str(data.get("next") or "/dashboard")

    return jsonify(
        {
            "message": f"Verification code accepted by email provider for {mask_email(email)}. Verify your email OTP to continue.",
            "requires_verification": True,
            "next_step": "verify_email_otp",
            "redirect_url": "/verify-otp",
            "user": user.to_dict(),
            "masked_email": mask_email(user.email),
            "masked_phone": mask_phone(user.phone),
            "challenge": challenge.to_dict(),
        }
    ), 201


@auth_bp.post("/otp/email/send-inline")
def send_inline_email_otp():
    """Send real 6-digit Email OTP directly via SMTP when user clicks Verify next to Email Address."""
    data = request.get_json(silent=True) or {}
    email = str(data.get("email", "")).strip().lower()
    if not EMAIL_RE.match(email):
        return jsonify({"error": "Please enter a valid email address first."}), 400

    existing = User.query.filter_by(email=email, is_verified=True).first()
    if existing:
        return jsonify({"error": "This email is already registered and verified. Please sign in instead."}), 409

    supa = SupabaseAuthService()
    try:
        ch = supa.send_inline_smtp_email_otp(email=email, ip_address=_client_ip())
    except AuthServiceError as exc:
        return _auth_err_response(exc)

    session.pop("inline_verified_email", None)
    return jsonify(
        {
            "message": f"OTP sent to {mask_email(email)}. Check your inbox (valid for 5 minutes).",
            "masked_email": mask_email(email),
            "challenge": ch.to_dict(),
        }
    ), 200


@auth_bp.post("/otp/email/verify-inline")
def verify_inline_email_otp():
    """Verify inline 6-digit Email OTP submitted on the registration form."""
    data = request.get_json(silent=True) or {}
    email = str(data.get("email", "")).strip().lower()
    otp_code = str(data.get("otp", "") or data.get("code", "")).strip()
    if not EMAIL_RE.match(email):
        return jsonify({"error": "Valid email address is required."}), 400

    supa = SupabaseAuthService()
    try:
        res = supa.verify_inline_smtp_email_otp(email=email, otp_code=otp_code, ip_address=_client_ip())
    except AuthServiceError as exc:
        return _auth_err_response(exc)

    session["inline_verified_email"] = email
    return jsonify(
        {
            "message": "Email Verified Successfully",
            "verified": True,
            "email": email,
            **res,
        }
    ), 200


@auth_bp.post("/otp/sms/send-inline")
def send_inline_sms_otp():
    """Send real 6-digit SMS OTP via Twilio directly to the user's entered mobile number."""
    data = request.get_json(silent=True) or {}
    phone_e164, phone_err = normalize_e164_phone(str(data.get("phone", "") or data.get("mobile", "")).strip())
    if phone_err or not phone_e164:
        return jsonify({"error": phone_err or "Please enter a valid mobile number first."}), 400

    existing = User.query.filter_by(phone=phone_e164, is_verified=True).first()
    if existing:
        return jsonify({"error": "This mobile number is already registered and verified. Please sign in instead."}), 409

    supa = SupabaseAuthService()
    try:
        ch, info = supa.send_inline_twilio_sms_otp(phone_e164=phone_e164, ip_address=_client_ip())
    except AuthServiceError as exc:
        return _auth_err_response(exc)

    session.pop("inline_verified_phone", None)
    return jsonify(
        {
            "message": f"SMS OTP sent to {mask_phone(phone_e164)}. Check your mobile messages.",
            "phone": phone_e164,
            "masked_phone": mask_phone(phone_e164),
            "challenge": ch.to_dict(),
            "delivery_info": info,
        }
    ), 200


@auth_bp.post("/otp/sms/verify-inline")
def verify_inline_sms_otp():
    """Verify inline 6-digit Mobile SMS OTP submitted on the registration form."""
    data = request.get_json(silent=True) or {}
    phone_e164, phone_err = normalize_e164_phone(str(data.get("phone", "") or data.get("mobile", "")).strip())
    otp_code = str(data.get("otp", "") or data.get("code", "")).strip()
    if phone_err or not phone_e164:
        return jsonify({"error": phone_err or "Valid mobile number is required."}), 400

    supa = SupabaseAuthService()
    try:
        res = supa.verify_inline_twilio_sms_otp(phone_e164=phone_e164, otp_code=otp_code, ip_address=_client_ip())
    except AuthServiceError as exc:
        return _auth_err_response(exc)

    session["inline_verified_phone"] = phone_e164
    return jsonify(
        {
            "message": "Mobile Number Verified Successfully",
            **res,
        }
    ), 200


@auth_bp.get("/verification/status")
def verification_status():
    """Return pending verification state (masked) for /verify-otp screen."""
    user = _pending_user()
    if not user:
        if current_user.is_authenticated and current_user.is_verified:
            return jsonify({"verified": True, "user": current_user.to_dict(), "redirect_url": "/dashboard"}), 200
        return jsonify({"error": "No pending registration found. Please register or log in."}), 404

    email_ch = (
        OtpChallenge.query.filter_by(user_id=user.id, channel="email", purpose="registration")
        .order_by(OtpChallenge.created_at.desc())
        .first()
    )
    sms_ch = (
        OtpChallenge.query.filter_by(user_id=user.id, channel="sms", purpose="registration")
        .order_by(OtpChallenge.created_at.desc())
        .first()
    )
    return jsonify(
        {
            "verified": bool(user.is_verified),
            "email_verified": bool(user.email_verified),
            "phone_verified": bool(user.phone_verified),
            "account_status": user.account_status,
            "masked_email": mask_email(user.email),
            "masked_phone": mask_phone(user.phone),
            "email_challenge": email_ch.to_dict() if email_ch else None,
            "sms_challenge": sms_ch.to_dict() if sms_ch else None,
            "provider_status": get_provider_readiness(),
            "next_url": session.get("pending_verification_next") or "/dashboard",
        }
    ), 200


@auth_bp.post("/otp/email/verify")
def verify_email_otp():
    """Verify Email OTP via Supabase Auth, then automatically trigger Mobile SMS OTP."""
    user = _pending_user()
    data = request.get_json(silent=True) or {}
    if not user and data.get("email"):
        user = User.query.filter_by(email=str(data.get("email", "")).strip().lower()).first()
    if not user:
        return jsonify({"error": "No pending registration found."}), 404

    otp_code = str(data.get("otp", "") or data.get("code", "")).strip()
    ip = _client_ip()
    supa = SupabaseAuthService()
    try:
        res = supa.verify_otp(
            channel="email",
            target=user.email,
            otp_code=otp_code,
            purpose="registration",
            supabase_verify_type="email",
            user_id=user.id,
            ip_address=ip,
        )
    except AuthServiceError as exc:
        return _auth_err_response(exc)

    sb_user = res.get("user") or {}
    if sb_user.get("id") and not user.supabase_user_id:
        user.supabase_user_id = str(sb_user["id"])

    user.email_verified = True
    user.sync_verification_flags()
    db.session.commit()

    # Automatically dispatch Mobile SMS OTP once email succeeds
    sms_info = {}
    sms_challenge_dict = None
    sms_error = None
    try:
        sms_ch, sms_info = supa.send_sms_otp(
            phone_e164=user.phone,
            purpose="registration",
            user_id=user.id,
            supabase_user_id=user.supabase_user_id,
            ip_address=ip,
        )
        sms_challenge_dict = sms_ch.to_dict()
    except AuthServiceError as exc:
        sms_error = exc.message

    return jsonify(
        {
            "message": "Email verified successfully. Proceed with Mobile SMS verification.",
            "email_verified": True,
            "phone_verified": bool(user.phone_verified),
            "next_step": "verify_mobile_otp",
            "masked_phone": mask_phone(user.phone),
            "sms_challenge": sms_challenge_dict,
            "sms_delivery_info": sms_info,
            "sms_dispatch_error": sms_error,
        }
    ), 200


@auth_bp.post("/otp/email/resend")
def resend_email_otp():
    user = _pending_user()
    if not user:
        return jsonify({"error": "No pending registration session found."}), 404
    if user.email_verified:
        return jsonify({"message": "Email is already verified.", "email_verified": True}), 200

    supa = SupabaseAuthService()
    try:
        ch = supa.send_email_otp(
            email=user.email,
            purpose="registration",
            user_id=user.id,
            metadata={"full_name": user.full_name, "phone": user.phone, "app_name": "Agentic AI Event Planner"},
            ip_address=_client_ip(),
            create_user=not bool(user.supabase_user_id),
        )
    except AuthServiceError as exc:
        return _auth_err_response(exc)

    return jsonify(
        {
            "message": f"New verification code accepted for {mask_email(user.email)}.",
            "challenge": ch.to_dict(),
        }
    ), 200


@auth_bp.post("/otp/sms/send")
@auth_bp.post("/otp/sms/resend")
def send_or_resend_sms_otp():
    user = _pending_user()
    if not user:
        return jsonify({"error": "No pending registration session found."}), 404
    if not user.email_verified:
        return jsonify({"error": "Please verify your email OTP before requesting mobile SMS OTP."}), 400
    if user.phone_verified:
        return jsonify({"message": "Mobile number is already verified.", "phone_verified": True}), 200

    supa = SupabaseAuthService()
    try:
        ch, info = supa.send_sms_otp(
            phone_e164=user.phone,
            purpose="registration",
            user_id=user.id,
            supabase_user_id=user.supabase_user_id,
            ip_address=_client_ip(),
        )
    except AuthServiceError as exc:
        return _auth_err_response(exc)

    return jsonify(
        {
            "message": f"SMS OTP request accepted by provider for {mask_phone(user.phone)}.",
            "challenge": ch.to_dict(),
            "delivery_info": info,
        }
    ), 200


@auth_bp.post("/otp/sms/verify")
def verify_sms_otp():
    """Verify Mobile SMS OTP via Supabase Auth, activate user, sync Supabase profile, and log in."""
    user = _pending_user()
    data = request.get_json(silent=True) or {}
    if not user and data.get("email"):
        user = User.query.filter_by(email=str(data.get("email", "")).strip().lower()).first()
    if not user:
        return jsonify({"error": "No pending registration session found."}), 404
    if not user.email_verified:
        return jsonify({"error": "Verify your email address first."}), 400

    otp_code = str(data.get("otp", "") or data.get("code", "")).strip()
    ip = _client_ip()
    supa = SupabaseAuthService()
    try:
        res = supa.verify_otp(
            channel="sms",
            target=user.phone,
            otp_code=otp_code,
            purpose="registration",
            supabase_verify_type="sms",
            user_id=user.id,
            ip_address=ip,
        )
    except AuthServiceError as exc:
        return _auth_err_response(exc)

    sb_user = res.get("user") or {}
    if sb_user.get("id") and not user.supabase_user_id:
        user.supabase_user_id = str(sb_user["id"])

    user.phone_verified = True
    user.sync_verification_flags()
    db.session.commit()

    sync_info = {}
    try:
        sync_info = supa.finalize_supabase_user_and_profile(user)
    except AuthServiceError as exc:
        sync_info = {"profile_synced": False, "warning": exc.message}

    session.pop("pending_verification_user_id", None)
    next_url = session.pop("pending_verification_next", None) or "/dashboard"
    if not str(next_url).startswith("/") or str(next_url).startswith("//"):
        next_url = "/dashboard"

    login_user(user, remember=True)
    create_notification(
        user_id=user.id,
        title="Account Verified & Activated",
        message=f"Welcome {user.full_name}! Your email and mobile number are verified. Your AI workspace is ready.",
        category="success",
    )
    return jsonify(
        {
            "message": "Email and mobile verification completed. Welcome to Agentic AI Event Planner!",
            "user": user.to_dict(),
            "supabase_sync": sync_info,
            "redirect_url": next_url,
        }
    ), 200


@auth_bp.post("/login")
def login():
    """Authenticate verified user using email or E.164 mobile number + password."""
    data = request.get_json(silent=True) or {}
    identifier = str(data.get("identifier") or data.get("email") or data.get("phone") or "").strip()
    password = str(data.get("password", ""))
    ip = _client_ip()

    if not identifier or not password:
        return jsonify({"error": "Email or mobile number and password are required."}), 400

    user = None
    if "@" in identifier:
        user = User.query.filter_by(email=identifier.lower()).first()
    else:
        norm_phone, _ = normalize_e164_phone(identifier)
        if norm_phone:
            user = User.query.filter_by(phone=norm_phone).first()

    if not user or not user.check_password(password):
        log_auth_audit("login", "failed_invalid_credentials", "", identifier, None, ip)
        return jsonify({"error": "Invalid login credentials."}), 401

    if not user.is_verified:
        session["pending_verification_user_id"] = user.id
        log_auth_audit("login", "blocked_unverified", "", user.email, user.id, ip)
        return jsonify(
            {
                "error": "Account verification is incomplete. Complete email and mobile OTP verification before accessing your workspace.",
                "requires_verification": True,
                "redirect_url": "/verify-otp",
                "email_verified": bool(user.email_verified),
                "phone_verified": bool(user.phone_verified),
            }
        ), 403

    supa = SupabaseAuthService()
    if get_provider_readiness()["supabase_auth_configured"]:
        if not supa.authenticate_supabase_password(user, password):
            log_auth_audit("login", "failed_supabase_auth", "", user.email, user.id, ip)
            return jsonify({"error": "Invalid login credentials."}), 401

    login_user(user, remember=True)
    log_auth_audit("login", "success", "", user.email, user.id, ip)
    return jsonify({"message": "Login successful.", "user": user.to_dict()}), 200


@auth_bp.post("/password/forgot")
def forgot_password():
    """Send verification OTP to a verified email for secure password reset."""
    data = request.get_json(silent=True) or {}
    email = str(data.get("email", "")).strip().lower()
    ip = _client_ip()
    if not EMAIL_RE.match(email):
        return jsonify({"error": "Enter a valid email address."}), 400

    supa = SupabaseAuthService()
    try:
        supa.ensure_email_provider_ready()
    except AuthServiceError as exc:
        return _auth_err_response(exc)

    user = User.query.filter_by(email=email).first()
    if not user or not user.email_verified:
        # Rate-limit / audit without leaking account existence Details
        log_auth_audit("password_reset_request", "ignored_unverified_or_unknown", "email", email, None, ip)
        return jsonify(
            {
                "message": f"If {mask_email(email)} is a verified account, a password reset verification code has been requested.",
                "masked_email": mask_email(email),
            }
        ), 200

    try:
        ch = supa.send_email_otp(
            email=user.email,
            purpose="password_reset",
            user_id=user.id,
            metadata={"purpose": "password_reset", "app_name": "Agentic AI Event Planner"},
            ip_address=ip,
            create_user=False,
        )
    except AuthServiceError as exc:
        return _auth_err_response(exc)

    return jsonify(
        {
            "message": f"Password reset code sent to {mask_email(user.email)}.",
            "masked_email": mask_email(user.email),
            "challenge": ch.to_dict(),
        }
    ), 200


@auth_bp.post("/password/reset/verify")
def verify_password_reset():
    """Verify recovery OTP and update user password securely in local DB + Supabase."""
    data = request.get_json(silent=True) or {}
    email = str(data.get("email", "")).strip().lower()
    otp_code = str(data.get("otp", "") or data.get("code", "")).strip()
    new_password = str(data.get("new_password", ""))
    confirm_password = str(data.get("confirm_password", ""))
    ip = _client_ip()

    if not EMAIL_RE.match(email):
        return jsonify({"error": "Valid email address is required."}), 400
    if len(new_password) < 8:
        return jsonify({"error": "New password must be at least 8 characters."}), 400
    if confirm_password and new_password != confirm_password:
        return jsonify({"error": "Passwords do not match."}), 400

    user = User.query.filter_by(email=email, email_verified=True).first()
    if not user:
        return jsonify({"error": "Invalid verification details."}), 400

    supa = SupabaseAuthService()
    try:
        supa.verify_otp(
            channel="email",
            target=user.email,
            otp_code=otp_code,
            purpose="password_reset",
            supabase_verify_type="email",
            user_id=user.id,
            ip_address=ip,
        )
        supa.reset_password_in_supabase(user, new_password)
    except AuthServiceError as exc:
        return _auth_err_response(exc)

    user.set_password(new_password)
    db.session.commit()
    log_auth_audit("password_reset_complete", "success", "email", user.email, user.id, ip)
    return jsonify({"message": "Password reset successfully. You can now sign in with your new password."}), 200


@auth_bp.post("/logout")
@login_required
def logout():
    log_auth_audit("logout", "success", "", current_user.email, current_user.id, _client_ip())
    logout_user()
    return jsonify({"message": "Logged out successfully."}), 200


@auth_bp.get("/status")
def auth_status():
    if current_user.is_authenticated and current_user.is_verified:
        return jsonify({"authenticated": True, "verified": True, "user": current_user.to_dict()}), 200
    if current_user.is_authenticated and not current_user.is_verified:
        return jsonify(
            {
                "authenticated": False,
                "verified": False,
                "requires_verification": True,
                "user": None,
            }
        ), 200
    return jsonify({"authenticated": False, "verified": False, "user": None}), 200


@auth_bp.get("/profile")
@login_required
def get_profile():
    return jsonify({"user": current_user.to_dict(), "provider_status": get_provider_readiness()}), 200


@auth_bp.put("/profile")
@login_required
def update_profile():
    data = request.get_json(silent=True) or {}
    full_name = str(data.get("full_name", current_user.full_name)).strip()
    if len(full_name) < 2:
        return jsonify({"error": "Full name must be at least 2 characters."}), 400

    # Prevent silent unverified overwrites of email or mobile
    if data.get("email") and str(data["email"]).strip().lower() != current_user.email:
        return jsonify({"error": "Email updates require OTP verification via /api/auth/profile/email/initiate."}), 400
    if data.get("phone") and str(data["phone"]).strip() != (current_user.phone or ""):
        return jsonify({"error": "Mobile number updates require SMS OTP verification via /api/auth/profile/mobile/initiate."}), 400

    current_user.full_name = full_name
    current_user.organization = str(data.get("organization", current_user.organization or "")).strip()
    current_user.role = str(data.get("role", current_user.role or "Event Organizer")).strip()

    new_password = str(data.get("new_password", ""))
    if new_password:
        if len(new_password) < 8:
            return jsonify({"error": "New password must be at least 8 characters."}), 400
        try:
            SupabaseAuthService().reset_password_in_supabase(current_user, new_password)
        except AuthServiceError as exc:
            return _auth_err_response(exc)
        current_user.set_password(new_password)

    db.session.commit()
    try:
        if get_provider_readiness()["supabase_admin_configured"]:
            SupabaseAuthService().finalize_supabase_user_and_profile(current_user)
    except Exception:
        pass
    return jsonify({"message": "Profile updated successfully.", "user": current_user.to_dict()}), 200


@auth_bp.post("/profile/email/initiate")
@login_required
def initiate_email_change():
    data = request.get_json(silent=True) or {}
    new_email = str(data.get("new_email", "")).strip().lower()
    if not EMAIL_RE.match(new_email):
        return jsonify({"error": "Enter a valid new email address."}), 400
    if new_email == current_user.email:
        return jsonify({"error": "New email must differ from your current email address."}), 400
    if User.query.filter(User.email == new_email, User.id != current_user.id).first():
        return jsonify({"error": "This email address is already registered to another account."}), 409

    supa = SupabaseAuthService()
    try:
        ch = supa.send_email_otp(
            email=new_email,
            purpose="email_change",
            user_id=current_user.id,
            metadata={"purpose": "email_change", "user_id": current_user.id},
            ip_address=_client_ip(),
            create_user=False,
        )
    except AuthServiceError as exc:
        return _auth_err_response(exc)

    current_user.pending_email = new_email
    db.session.commit()
    return jsonify({"message": f"Verification code sent to {mask_email(new_email)}.", "challenge": ch.to_dict()}), 200


@auth_bp.post("/profile/email/verify")
@login_required
def verify_email_change():
    data = request.get_json(silent=True) or {}
    target_email = str(data.get("new_email") or current_user.pending_email or "").strip().lower()
    otp_code = str(data.get("otp", "") or data.get("code", "")).strip()
    if not target_email:
        return jsonify({"error": "No pending email change request."}), 400

    supa = SupabaseAuthService()
    try:
        supa.verify_otp(
            channel="email",
            target=target_email,
            otp_code=otp_code,
            purpose="email_change",
            supabase_verify_type="email",
            user_id=current_user.id,
            ip_address=_client_ip(),
        )
    except AuthServiceError as exc:
        return _auth_err_response(exc)

    current_user.email = target_email
    current_user.pending_email = ""
    current_user.email_verified = True
    current_user.sync_verification_flags()
    db.session.commit()
    try:
        if get_provider_readiness()["supabase_admin_configured"]:
            supa.finalize_supabase_user_and_profile(current_user)
    except AuthServiceError:
        pass

    log_auth_audit("email_change_verified", "success", "email", current_user.email, current_user.id, _client_ip())
    return jsonify({"message": "Email address verified and updated.", "user": current_user.to_dict()}), 200


@auth_bp.post("/profile/mobile/initiate")
@login_required
def initiate_mobile_change():
    data = request.get_json(silent=True) or {}
    new_phone, err = normalize_e164_phone(str(data.get("new_phone", "")).strip())
    if err or not new_phone:
        return jsonify({"error": err or "Valid mobile number required."}), 400
    if new_phone == current_user.phone:
        return jsonify({"error": "New mobile number matches your current verified number."}), 400
    if User.query.filter(User.phone == new_phone, User.id != current_user.id).first():
        return jsonify({"error": "This mobile number is already registered to another account."}), 409

    supa = SupabaseAuthService()
    try:
        ch, info = supa.send_sms_otp(
            phone_e164=new_phone,
            purpose="mobile_change",
            user_id=current_user.id,
            supabase_user_id=current_user.supabase_user_id,
            ip_address=_client_ip(),
        )
    except AuthServiceError as exc:
        return _auth_err_response(exc)

    current_user.pending_phone = new_phone
    db.session.commit()
    return jsonify(
        {
            "message": f"SMS OTP sent to {mask_phone(new_phone)}.",
            "challenge": ch.to_dict(),
            "delivery_info": info,
        }
    ), 200


@auth_bp.post("/profile/mobile/verify")
@login_required
def verify_mobile_change():
    data = request.get_json(silent=True) or {}
    target_phone = current_user.pending_phone
    if data.get("new_phone"):
        norm, err = normalize_e164_phone(str(data["new_phone"]))
        if err:
            return jsonify({"error": err}), 400
        target_phone = norm
    if not target_phone:
        return jsonify({"error": "No pending mobile number update."}), 400

    otp_code = str(data.get("otp", "") or data.get("code", "")).strip()
    supa = SupabaseAuthService()
    try:
        supa.verify_otp(
            channel="sms",
            target=target_phone,
            otp_code=otp_code,
            purpose="mobile_change",
            supabase_verify_type="sms",
            user_id=current_user.id,
            ip_address=_client_ip(),
        )
    except AuthServiceError as exc:
        return _auth_err_response(exc)

    current_user.phone = target_phone
    current_user.pending_phone = ""
    current_user.phone_verified = True
    current_user.sync_verification_flags()
    db.session.commit()
    try:
        if get_provider_readiness()["supabase_admin_configured"]:
            supa.finalize_supabase_user_and_profile(current_user)
    except AuthServiceError:
        pass

    log_auth_audit("mobile_change_verified", "success", "sms", current_user.phone, current_user.id, _client_ip())
    return jsonify({"message": "Mobile number verified and updated.", "user": current_user.to_dict()}), 200


@auth_bp.get("/audit-logs")
@login_required
def list_audit_logs():
    logs = (
        AuthAuditLog.query.filter_by(user_id=current_user.id)
        .order_by(AuthAuditLog.created_at.desc())
        .limit(20)
        .all()
    )
    return jsonify({"audit_logs": [l.to_dict() for l in logs]}), 200
