"""Planning, agent execution, schedule, versioning, notification, and report models."""

from datetime import datetime, timezone
from backend.extensions import db


def utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class AgentExecution(db.Model):
    __tablename__ = "agent_executions"

    id = db.Column(db.Integer, primary_key=True)
    event_id = db.Column(db.Integer, db.ForeignKey("events.id"), nullable=False, index=True)
    agent_name = db.Column(db.String(100), nullable=False)
    agent_key = db.Column(db.String(50), nullable=False)
    responsibility = db.Column(db.String(255), nullable=False)
    status = db.Column(db.String(30), nullable=False, default="Idle")
    mode = db.Column(db.String(20), nullable=False, default="fallback")
    output_json = db.Column(db.JSON, default=dict)
    summary = db.Column(db.Text, default="")
    error_message = db.Column(db.Text, default="")
    execution_time_ms = db.Column(db.Integer, default=0)
    version = db.Column(db.Integer, default=1, nullable=False)
    executed_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "event_id": self.event_id,
            "agent_name": self.agent_name,
            "agent_key": self.agent_key,
            "responsibility": self.responsibility,
            "status": self.status,
            "mode": self.mode,
            "output_json": self.output_json or {},
            "summary": self.summary or "",
            "error_message": self.error_message or "",
            "execution_time_ms": self.execution_time_ms or 0,
            "version": self.version,
            "executed_at": self.executed_at.isoformat() if self.executed_at else None,
        }


class BudgetPlan(db.Model):
    __tablename__ = "budget_plans"

    id = db.Column(db.Integer, primary_key=True)
    event_id = db.Column(db.Integer, db.ForeignKey("events.id"), nullable=False, index=True)
    version = db.Column(db.Integer, default=1, nullable=False)
    available_budget = db.Column(db.Float, nullable=False)
    total_estimated_cost = db.Column(db.Float, nullable=False)
    remaining_budget = db.Column(db.Float, nullable=False)
    is_over_budget = db.Column(db.Boolean, default=False, nullable=False)
    overrun_amount = db.Column(db.Float, default=0.0, nullable=False)
    currency = db.Column(db.String(10), default="INR", nullable=False)
    categories_json = db.Column(db.JSON, default=list)
    savings_opportunities_json = db.Column(db.JSON, default=list)
    optimization_suggestions_json = db.Column(db.JSON, default=list)
    notes = db.Column(db.Text, default="")
    mode = db.Column(db.String(20), default="fallback", nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    def to_dict(self) -> dict:
        from backend.utils.helpers import classify_budget_tier

        avail = float(self.available_budget or 0.0)
        est = float(self.total_estimated_cost or 0.0)
        util_pct = round((est / avail * 100.0), 1) if avail > 0 else 0.0
        return {
            "id": self.id,
            "event_id": self.event_id,
            "version": self.version,
            "available_budget": self.available_budget,
            "total_estimated_cost": self.total_estimated_cost,
            "remaining_budget": self.remaining_budget,
            "utilization_percent": util_pct,
            "budget_tier": classify_budget_tier(avail, self.currency),
            "is_over_budget": self.is_over_budget,
            "overrun_amount": self.overrun_amount,
            "currency": self.currency,
            "categories": self.categories_json or [],
            "savings_opportunities": self.savings_opportunities_json or [],
            "optimization_suggestions": self.optimization_suggestions_json or [],
            "notes": self.notes or "",
            "mode": self.mode,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class ResourcePlan(db.Model):
    __tablename__ = "resource_plans"

    id = db.Column(db.Integer, primary_key=True)
    event_id = db.Column(db.Integer, db.ForeignKey("events.id"), nullable=False, index=True)
    version = db.Column(db.Integer, default=1, nullable=False)
    items_json = db.Column(db.JSON, default=list)
    total_items_count = db.Column(db.Integer, default=0)
    summary = db.Column(db.Text, default="")
    mode = db.Column(db.String(20), default="fallback", nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "event_id": self.event_id,
            "version": self.version,
            "items": self.items_json or [],
            "total_items_count": self.total_items_count,
            "summary": self.summary or "",
            "mode": self.mode,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class EventSchedule(db.Model):
    __tablename__ = "event_schedules"

    id = db.Column(db.Integer, primary_key=True)
    event_id = db.Column(db.Integer, db.ForeignKey("events.id"), nullable=False, index=True)
    version = db.Column(db.Integer, default=1, nullable=False)
    schedule_date = db.Column(db.Date, nullable=False)
    items_json = db.Column(db.JSON, default=list)
    total_tasks = db.Column(db.Integer, default=0)
    summary = db.Column(db.Text, default="")
    mode = db.Column(db.String(20), default="fallback", nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "event_id": self.event_id,
            "version": self.version,
            "schedule_date": self.schedule_date.isoformat() if self.schedule_date else None,
            "items": self.items_json or [],
            "total_tasks": self.total_tasks,
            "summary": self.summary or "",
            "mode": self.mode,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class EventPlan(db.Model):
    __tablename__ = "event_plans"

    id = db.Column(db.Integer, primary_key=True)
    event_id = db.Column(db.Integer, db.ForeignKey("events.id"), nullable=False, index=True)
    version = db.Column(db.Integer, default=1, nullable=False)
    title = db.Column(db.String(255), nullable=False)
    overview = db.Column(db.Text, default="")
    objectives_json = db.Column(db.JSON, default=list)
    requirements_summary = db.Column(db.Text, default="")
    budget_summary_json = db.Column(db.JSON, default=dict)
    resource_summary_json = db.Column(db.JSON, default=dict)
    schedule_summary_json = db.Column(db.JSON, default=list)
    ai_recommendations_json = db.Column(db.JSON, default=list)
    conclusion = db.Column(db.Text, default="")
    proposal_markdown = db.Column(db.Text, default="")
    full_plan_json = db.Column(db.JSON, default=dict)
    generation_mode = db.Column(db.String(20), default="fallback", nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "event_id": self.event_id,
            "version": self.version,
            "title": self.title,
            "overview": self.overview,
            "objectives": self.objectives_json or [],
            "requirements_summary": self.requirements_summary,
            "budget_summary": self.budget_summary_json or {},
            "resource_summary": self.resource_summary_json or {},
            "schedule_summary": self.schedule_summary_json or [],
            "ai_recommendations": self.ai_recommendations_json or [],
            "conclusion": self.conclusion,
            "proposal_markdown": self.proposal_markdown,
            "full_plan": self.full_plan_json or {},
            "generation_mode": self.generation_mode,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class PlanVersion(db.Model):
    __tablename__ = "plan_versions"

    id = db.Column(db.Integer, primary_key=True)
    event_id = db.Column(db.Integer, db.ForeignKey("events.id"), nullable=False, index=True)
    version_number = db.Column(db.Integer, nullable=False)
    change_reason = db.Column(db.String(255), default="Initial AI planning run")
    changed_fields_json = db.Column(db.JSON, default=list)
    requirements_snapshot_json = db.Column(db.JSON, default=dict)
    plan_snapshot_json = db.Column(db.JSON, default=dict)
    comparison_summary_json = db.Column(db.JSON, default=dict)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "event_id": self.event_id,
            "version_number": self.version_number,
            "change_reason": self.change_reason,
            "changed_fields": self.changed_fields_json or [],
            "requirements_snapshot": self.requirements_snapshot_json or {},
            "plan_snapshot": self.plan_snapshot_json or {},
            "comparison_summary": self.comparison_summary_json or {},
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class Notification(db.Model):
    __tablename__ = "notifications"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    event_id = db.Column(db.Integer, db.ForeignKey("events.id"), nullable=True, index=True)
    title = db.Column(db.String(200), nullable=False)
    message = db.Column(db.Text, nullable=False)
    category = db.Column(db.String(40), default="info", nullable=False)
    is_read = db.Column(db.Boolean, default=False, nullable=False)
    email_sent = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "user_id": self.user_id,
            "event_id": self.event_id,
            "title": self.title,
            "message": self.message,
            "category": self.category,
            "is_read": self.is_read,
            "email_sent": self.email_sent,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class Report(db.Model):
    __tablename__ = "reports"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    event_id = db.Column(db.Integer, db.ForeignKey("events.id"), nullable=False, index=True)
    version = db.Column(db.Integer, default=1, nullable=False)
    report_type = db.Column(db.String(40), nullable=False, default="complete")
    title = db.Column(db.String(220), nullable=False)
    file_name = db.Column(db.String(255), nullable=False)
    file_path = db.Column(db.String(500), nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "user_id": self.user_id,
            "event_id": self.event_id,
            "version": self.version,
            "report_type": self.report_type,
            "title": self.title,
            "file_name": self.file_name,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "download_url": f"/api/reports/{self.id}/download",
        }


class Payment(db.Model):
    __tablename__ = "payments"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    event_id = db.Column(db.Integer, db.ForeignKey("events.id"), nullable=False, index=True)
    amount = db.Column(db.Float, nullable=False)
    total_estimated_budget = db.Column(db.Float, default=0.0, nullable=False)
    advance_percentage = db.Column(db.Float, default=100.0, nullable=False)
    remaining_amount = db.Column(db.Float, default=0.0, nullable=False)
    currency = db.Column(db.String(10), default="INR", nullable=False)
    payment_plan = db.Column(db.String(50), default="full_payment", nullable=False)
    domain_key = db.Column(db.String(60), default="full", nullable=False, index=True)
    domain_label = db.Column(db.String(120), default="Full Event Payment", nullable=False)
    payment_method = db.Column(db.String(50), default="UPI", nullable=False)
    payer_name = db.Column(db.String(140), default="", nullable=False)
    payer_email = db.Column(db.String(180), default="", nullable=False)
    transaction_ref = db.Column(db.String(80), unique=True, nullable=False)
    upi_transaction_id = db.Column(db.String(120), default="", index=True)
    screenshot_path = db.Column(db.String(500), default="")
    rejection_reason = db.Column(db.Text, default="")
    verified_by_user_id = db.Column(db.Integer, nullable=True)
    gateway_mode = db.Column(db.String(30), default="upi_qr", nullable=False)
    gateway_order_id = db.Column(db.String(120), default="", nullable=False)
    gateway_payment_id = db.Column(db.String(120), default="", nullable=False)
    status = db.Column(db.String(30), default="Awaiting Verification", nullable=False)
    verified_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    def to_dict(self) -> dict:
        norm_status = "Fully Paid" if (self.status or "").strip() in ("Paid", "Verified", "Fully Paid") else self.status
        pay_dt = self.verified_at or self.created_at
        return {
            "id": self.id,
            "user_id": self.user_id,
            "event_id": self.event_id,
            "amount": self.amount,
            "total_estimated_budget": self.total_estimated_budget,
            "currency": self.currency,
            "payment_plan": self.payment_plan or "full_payment",
            "domain_key": self.domain_key or "full",
            "domain_label": self.domain_label or "Full Event Payment",
            "payment_method": self.payment_method,
            "payer_name": self.payer_name,
            "payer_email": self.payer_email,
            "transaction_ref": self.transaction_ref,
            "upi_transaction_id": self.upi_transaction_id or "",
            "screenshot_url": f"/api/payments/{self.id}/screenshot" if self.screenshot_path else None,
            "rejection_reason": self.rejection_reason or "",
            "verified_by_user_id": self.verified_by_user_id,
            "gateway_mode": self.gateway_mode,
            "gateway_order_id": self.gateway_order_id,
            "gateway_payment_id": self.gateway_payment_id,
            "status": norm_status,
            "payment_date": pay_dt.isoformat() if pay_dt else None,
            "verified_at": self.verified_at.isoformat() if self.verified_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class PaymentSetting(db.Model):
    """Stores merchant UPI ID and user-provided exact QR code image path."""

    __tablename__ = "payment_settings"

    id = db.Column(db.Integer, primary_key=True)
    upi_id = db.Column(db.String(160), default="", nullable=False)
    qr_image_url = db.Column(db.String(300), default="", nullable=False)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    def to_dict(self) -> dict:
        return {
            "upi_id": self.upi_id or "",
            "qr_image_url": self.qr_image_url or "",
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class WorkflowStage(db.Model):
    __tablename__ = "workflow_stages"

    id = db.Column(db.Integer, primary_key=True)
    event_id = db.Column(db.Integer, db.ForeignKey("events.id"), nullable=False, index=True)
    stage_key = db.Column(db.String(50), nullable=False)
    stage_order = db.Column(db.Integer, nullable=False)
    stage_name = db.Column(db.String(120), nullable=False)
    status = db.Column(db.String(30), default="Not Started", nullable=False)
    output_json = db.Column(db.JSON, default=dict)
    error_message = db.Column(db.Text, default="")
    version = db.Column(db.Integer, default=1, nullable=False)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "event_id": self.event_id,
            "stage_key": self.stage_key,
            "stage_order": self.stage_order,
            "stage_name": self.stage_name,
            "status": self.status,
            "output_json": self.output_json or {},
            "error_message": self.error_message or "",
            "version": self.version,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class VenueRecommendation(db.Model):
    __tablename__ = "venue_recommendations"

    id = db.Column(db.Integer, primary_key=True)
    event_id = db.Column(db.Integer, db.ForeignKey("events.id"), nullable=False, index=True)
    version = db.Column(db.Integer, default=1, nullable=False)
    name = db.Column(db.String(180), nullable=False)
    location = db.Column(db.String(180), nullable=False)
    capacity = db.Column(db.Integer, default=200, nullable=False)
    facilities_json = db.Column(db.JSON, default=list)
    estimated_price = db.Column(db.Float, default=0.0, nullable=False)
    currency = db.Column(db.String(10), default="INR", nullable=False)
    availability_status = db.Column(db.String(80), default="Unverified (Demo Estimate)")
    recommendation_reason = db.Column(db.Text, default="")
    is_demo = db.Column(db.Boolean, default=True, nullable=False)
    status = db.Column(db.String(30), default="Recommended", nullable=False)
    selected = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "event_id": self.event_id,
            "version": self.version,
            "name": self.name,
            "location": self.location,
            "capacity": self.capacity,
            "facilities": self.facilities_json or [],
            "estimated_price": self.estimated_price,
            "currency": self.currency,
            "availability_status": self.availability_status,
            "recommendation_reason": self.recommendation_reason,
            "is_demo": self.is_demo,
            "status": self.status,
            "selected": self.selected,
        }


class ApprovalHistory(db.Model):
    __tablename__ = "approval_history"

    id = db.Column(db.Integer, primary_key=True)
    event_id = db.Column(db.Integer, db.ForeignKey("events.id"), nullable=False, index=True)
    stage_key = db.Column(db.String(50), nullable=False)
    action = db.Column(db.String(30), nullable=False)
    notes = db.Column(db.Text, default="")
    version = db.Column(db.Integer, default=1, nullable=False)
    snapshot_json = db.Column(db.JSON, default=dict)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "event_id": self.event_id,
            "stage_key": self.stage_key,
            "action": self.action,
            "notes": self.notes or "",
            "version": self.version,
            "snapshot": self.snapshot_json or {},
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class AIPlannerState(db.Model):
    """Stores persistent Natural-Language AI Planner customization state per event."""

    __tablename__ = "ai_planner_states"

    id = db.Column(db.Integer, primary_key=True)
    event_id = db.Column(db.Integer, db.ForeignKey("events.id"), nullable=False, unique=True, index=True)
    source_prompt = db.Column(db.Text, default="", nullable=False)
    extracted_summary = db.Column(db.JSON, default=dict)
    selected_services = db.Column(db.JSON, default=list)
    venue_data = db.Column(db.JSON, default=dict)
    food_data = db.Column(db.JSON, default=dict)
    decoration_data = db.Column(db.JSON, default=dict)
    music_data = db.Column(db.JSON, default=dict)
    photography_data = db.Column(db.JSON, default=dict)
    budget_summary = db.Column(db.JSON, default=dict)
    checklist = db.Column(db.JSON, default=list)
    is_saved = db.Column(db.Boolean, default=True, nullable=False)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "event_id": self.event_id,
            "source_prompt": self.source_prompt or "",
            "extracted_summary": self.extracted_summary or {},
            "selected_services": self.selected_services or [],
            "venue_data": self.venue_data or {},
            "food_data": self.food_data or {},
            "decoration_data": self.decoration_data or {},
            "music_data": self.music_data or {},
            "photography_data": self.photography_data or {},
            "budget_summary": self.budget_summary or {},
            "checklist": self.checklist or [],
            "is_saved": bool(self.is_saved),
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class EventExpense(db.Model):
    """Real recorded expenses per service for an event (kept strictly separate from AI estimates)."""

    __tablename__ = "event_expenses"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    event_id = db.Column(db.Integer, db.ForeignKey("events.id"), nullable=False, index=True)
    service_key = db.Column(db.String(60), nullable=False)
    service_name = db.Column(db.String(120), nullable=False)
    vendor_name = db.Column(db.String(180), default="", nullable=False)
    amount = db.Column(db.Float, nullable=False)
    status = db.Column(db.String(30), default="Paid", nullable=False)
    notes = db.Column(db.Text, default="")
    expense_date = db.Column(db.DateTime, default=utcnow, nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "user_id": self.user_id,
            "event_id": self.event_id,
            "service_key": self.service_key,
            "service_name": self.service_name,
            "vendor_name": self.vendor_name or "",
            "amount": round(float(self.amount or 0.0), 2),
            "status": self.status or "Paid",
            "notes": self.notes or "",
            "expense_date": self.expense_date.isoformat() if self.expense_date else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "source": "expense",
        }
