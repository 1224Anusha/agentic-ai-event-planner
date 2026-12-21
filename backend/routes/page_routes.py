"""Frontend HTML page serving and protected route guards."""

from flask import Blueprint, current_app, redirect, send_from_directory, url_for
from flask_login import current_user, login_required

pages_bp = Blueprint("pages", __name__)


def _serve_page(filename: str):
    return send_from_directory(current_app.config["FRONTEND_DIR"], filename)


@pages_bp.get("/")
def index_page():
    if not current_user.is_authenticated:
        return _serve_page("login.html")
    return _serve_page("index.html")


@pages_bp.get("/home")
def home_page():
    return _serve_page("index.html")


@pages_bp.get("/category/college-fests")
@pages_bp.get("/category_college.html")
def category_college_page():
    return _serve_page("category_college.html")


@pages_bp.get("/category/corporate-summits")
@pages_bp.get("/category_corporate.html")
def category_corporate_page():
    return _serve_page("category_corporate.html")


@pages_bp.get("/category/weddings")
@pages_bp.get("/category_wedding.html")
def category_wedding_page():
    return _serve_page("category_wedding.html")


@pages_bp.get("/category/music-concerts")
@pages_bp.get("/category_concert.html")
def category_concert_page():
    return _serve_page("category_concert.html")


@pages_bp.get("/category/birthday-galas")
@pages_bp.get("/category_birthday.html")
def category_birthday_page():
    return _serve_page("category_birthday.html")


@pages_bp.get("/category/catering-decor-venues")
@pages_bp.get("/category_services.html")
def category_services_page():
    return _serve_page("category_services.html")


@pages_bp.get("/login")
@pages_bp.get("/login.html")
def login_page():
    if current_user.is_authenticated and getattr(current_user, "is_verified", False):
        return redirect(url_for("pages.home_page"))
    return _serve_page("login.html")


@pages_bp.get("/register")
@pages_bp.get("/register.html")
def register_page():
    if current_user.is_authenticated and getattr(current_user, "is_verified", False):
        return redirect(url_for("pages.home_page"))
    return _serve_page("register.html")


@pages_bp.get("/verify-otp")
@pages_bp.get("/verify_otp.html")
def verify_otp_page():
    if current_user.is_authenticated and getattr(current_user, "is_verified", False):
        return redirect(url_for("pages.dashboard_page"))
    return _serve_page("verify_otp.html")


@pages_bp.get("/forgot-password")
@pages_bp.get("/forgot_password.html")
def forgot_password_page():
    return _serve_page("forgot_password.html")


@pages_bp.get("/payment")
@pages_bp.get("/payment.html")
@login_required
def payment_page():
    return _serve_page("payment.html")


@pages_bp.get("/admin/payments")
@pages_bp.get("/admin_payments.html")
@login_required
def admin_payments_page():
    if not current_user.is_admin:
        return "Admin access required to verify payments.", 403
    return _serve_page("admin_payments.html")


@pages_bp.get("/dashboard")
@pages_bp.get("/dashboard.html")
@login_required
def dashboard_page():
    return _serve_page("dashboard.html")


@pages_bp.get("/create-event")
@pages_bp.get("/create_event.html")
@pages_bp.get("/workflow")
@login_required
def create_event_page():
    return _serve_page("create_event.html")


@pages_bp.get("/my-events")
@pages_bp.get("/my_events.html")
@login_required
def my_events_page():
    return _serve_page("my_events.html")


@pages_bp.get("/agents")
@pages_bp.get("/agents.html")
@login_required
def agents_page():
    return _serve_page("agents.html")


@pages_bp.get("/budget")
@pages_bp.get("/budget.html")
@login_required
def budget_page():
    return _serve_page("budget.html")


@pages_bp.get("/resources")
@pages_bp.get("/resources.html")
@login_required
def resources_page():
    return _serve_page("resources.html")


@pages_bp.get("/schedule")
@pages_bp.get("/schedule.html")
@login_required
def schedule_page():
    return _serve_page("schedule.html")


@pages_bp.get("/proposals")
@pages_bp.get("/proposals.html")
@login_required
def proposals_page():
    return _serve_page("proposals.html")


@pages_bp.get("/reports")
@pages_bp.get("/reports.html")
@login_required
def reports_page():
    return _serve_page("reports.html")


@pages_bp.get("/notifications")
@pages_bp.get("/notifications.html")
@login_required
def notifications_page():
    return _serve_page("notifications.html")


@pages_bp.get("/profile")
@pages_bp.get("/profile.html")
@pages_bp.get("/settings")
@login_required
def profile_page():
    return _serve_page("profile.html")


@pages_bp.get("/ai-planner")
@pages_bp.get("/ai_planner.html")
@login_required
def ai_planner_page():
    return _serve_page("ai_planner.html")


@pages_bp.get("/assistant")
@pages_bp.get("/assistant.html")
@login_required
def assistant_page():
    return _serve_page("assistant.html")
