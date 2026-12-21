"""PDF report generation and download REST API blueprint."""

import os
from datetime import datetime
from flask import Blueprint, current_app, jsonify, request, send_file
from flask_login import current_user, login_required

from backend.extensions import db
from backend.models.event import Event
from backend.models.planning import (
    BudgetPlan,
    EventPlan,
    EventSchedule,
    Payment,
    Report,
    ResourcePlan,
    VenueRecommendation,
)
from backend.reports.pdf_generator import generate_pdf_report
from backend.services.notification_service import create_notification

report_bp = Blueprint("reports", __name__, url_prefix="/api/reports")


@report_bp.get("")
@login_required
def list_reports():
    reports = Report.query.filter_by(user_id=current_user.id).order_by(Report.created_at.desc()).all()
    return jsonify({"reports": [r.to_dict() for r in reports]}), 200


@report_bp.post("/generate/<int:event_id>")
@login_required
def generate_report(event_id: int):
    event = Event.query.filter_by(id=event_id, user_id=current_user.id).first()
    if not event:
        return jsonify({"error": "Event not found."}), 404

    data = request.get_json(silent=True) or {}
    report_type = str(data.get("report_type", "complete")).lower()
    if report_type not in ("proposal", "budget", "resources", "receipt", "complete"):
        return jsonify({"error": "Invalid report_type. Choose proposal, budget, resources, receipt, or complete."}), 400

    version = event.current_version or 1
    budget = BudgetPlan.query.filter_by(event_id=event.id).order_by(BudgetPlan.version.desc(), BudgetPlan.id.desc()).first()
    resources = ResourcePlan.query.filter_by(event_id=event.id).order_by(ResourcePlan.version.desc(), ResourcePlan.id.desc()).first()
    schedule = EventSchedule.query.filter_by(event_id=event.id).order_by(EventSchedule.version.desc(), EventSchedule.id.desc()).first()
    plan = EventPlan.query.filter_by(event_id=event.id).order_by(EventPlan.version.desc(), EventPlan.id.desc()).first()
    selected_venue = VenueRecommendation.query.filter_by(event_id=event.id, selected=True).order_by(VenueRecommendation.version.desc(), VenueRecommendation.id.desc()).first()
    latest_payment = (
        Payment.query.filter(
            Payment.event_id == event.id,
            Payment.status.in_(["Fully Paid", "Paid", "Verified"]),
        )
        .order_by(Payment.verified_at.desc(), Payment.created_at.desc())
        .first()
    )

    if report_type == "receipt" and not latest_payment:
        return jsonify({"error": "Payment has not been verified and marked Fully Paid by admin yet."}), 400
    if report_type in ("proposal", "budget", "resources", "complete") and not budget and not resources and not plan:
        return jsonify({"error": "Please run the AI Agents on this event before generating a PDF report."}), 400

    safe_slug = "".join(c if c.isalnum() else "_" for c in event.title)[:40].strip("_") or "event"
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    file_name = f"{safe_slug}_{report_type}_v{version}_{timestamp}.pdf"
    reports_dir = current_app.config["GENERATED_REPORTS_DIR"]
    os.makedirs(reports_dir, exist_ok=True)
    file_path = os.path.join(reports_dir, file_name)

    generate_pdf_report(
        output_path=file_path,
        report_type=report_type,
        event=event.to_dict(include_requirements=False),
        budget=budget.to_dict() if budget else {},
        resources=resources.to_dict() if resources else {},
        schedule=schedule.to_dict() if schedule else {},
        proposal=plan.to_dict() if plan else {},
        selected_venue=selected_venue.to_dict() if selected_venue else None,
        payment=latest_payment.to_dict() if latest_payment else None,
    )

    title_map = {
        "proposal": f"{event.title} — AI Proposal (v{version})",
        "budget": f"{event.title} — Budget Report (v{version})",
        "resources": f"{event.title} — Resource Plan (v{version})",
        "receipt": f"{event.title} — Official Payment Receipt ({latest_payment.transaction_ref if latest_payment else 'Fully Paid'})",
        "complete": f"{event.title} — Complete Event Report (v{version})",
    }
    report = Report(
        user_id=current_user.id,
        event_id=event.id,
        version=version,
        report_type=report_type,
        title=title_map[report_type],
        file_name=file_name,
        file_path=file_path,
    )
    db.session.add(report)
    db.session.commit()

    create_notification(
        user_id=current_user.id,
        event_id=event.id,
        title=f"PDF Report Ready: {report.title}",
        message=f"Generated downloadable {report_type} PDF ({file_name}).",
        category="report",
    )

    return jsonify({"message": "Report generated successfully.", "report": report.to_dict()}), 201


@report_bp.get("/<int:report_id>/download")
@login_required
def download_report(report_id: int):
    report = Report.query.filter_by(id=report_id, user_id=current_user.id).first()
    if not report:
        return jsonify({"error": "Report not found."}), 404
    if not os.path.exists(report.file_path):
        return jsonify({"error": "Report file is missing on disk."}), 404

    return send_file(
        report.file_path,
        mimetype="application/pdf",
        as_attachment=True,
        download_name=report.file_name,
    )
