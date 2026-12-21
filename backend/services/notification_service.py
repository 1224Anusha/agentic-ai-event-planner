"""In-app and optional SMTP notification service."""

import logging
import smtplib
from email.message import EmailMessage
from typing import Optional

from flask import current_app

from backend.extensions import db
from backend.models.planning import Notification

logger = logging.getLogger(__name__)


def send_smtp_email(to_email: str, subject: str, body: str) -> bool:
    """Send an email via SMTP when configured; returns True on success, False otherwise."""
    try:
        host = current_app.config.get("SMTP_HOST", "")
        port = int(current_app.config.get("SMTP_PORT", 587))
        username = current_app.config.get("SMTP_USERNAME", "")
        password = current_app.config.get("SMTP_PASSWORD", "")
        from_email = current_app.config.get("SMTP_FROM_EMAIL", "noreply@agenticeventplanner.local")
        use_tls = bool(current_app.config.get("SMTP_USE_TLS", True))
    except RuntimeError:
        return False

    if not host or not to_email:
        return False

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = from_email
    msg["To"] = to_email
    msg.set_content(body)

    try:
        with smtplib.SMTP(host, port, timeout=10) as server:
            if use_tls:
                server.starttls()
            if username and password:
                server.login(username, password)
            server.send_message(msg)
        return True
    except Exception as exc:
        logger.warning("SMTP email dispatch skipped/failed: %s", exc)
        return False


def create_notification(
    user_id: int,
    title: str,
    message: str,
    category: str = "info",
    event_id: Optional[int] = None,
    user_email: Optional[str] = None,
    send_email: bool = False,
) -> Notification:
    """Persist an in-app notification without creating duplicates for the same event/message."""
    existing = Notification.query.filter_by(
        user_id=user_id,
        event_id=event_id,
        title=title,
        message=message,
    ).first()
    if existing:
        existing.is_read = False
        existing.category = category
        db.session.commit()
        return existing

    email_sent = False
    if send_email and user_email:
        email_sent = send_smtp_email(user_email, f"[Agentic AI Event Planner] {title}", message)

    notif = Notification(
        user_id=user_id,
        event_id=event_id,
        title=title,
        message=message,
        category=category,
        is_read=False,
        email_sent=email_sent,
    )
    db.session.add(notif)
    db.session.commit()
    return notif
