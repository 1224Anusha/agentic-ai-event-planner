"""Event and EventRequirement models."""

from datetime import datetime, timezone
from backend.extensions import db


def utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Event(db.Model):
    __tablename__ = "events"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    title = db.Column(db.String(200), nullable=False)
    event_type = db.Column(db.String(100), nullable=False)
    description = db.Column(db.Text, nullable=False)
    event_date = db.Column(db.Date, nullable=False)
    event_time = db.Column(db.String(20), default="09:30 AM")
    location = db.Column(db.String(200), nullable=False)
    attendees = db.Column(db.Integer, nullable=False)
    duration_hours = db.Column(db.Float, nullable=False, default=4.0)
    budget = db.Column(db.Float, nullable=False)
    currency = db.Column(db.String(10), nullable=False, default="INR")
    status = db.Column(db.String(40), nullable=False, default="draft")
    order_status = db.Column(db.String(40), nullable=False, default="Unpaid")
    current_version = db.Column(db.Integer, nullable=False, default=1)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    requirements = db.relationship(
        "EventRequirement",
        backref="event",
        uselist=False,
        cascade="all, delete-orphan",
    )
    agent_executions = db.relationship(
        "AgentExecution", backref="event", lazy=True, cascade="all, delete-orphan"
    )
    budget_plans = db.relationship(
        "BudgetPlan", backref="event", lazy=True, cascade="all, delete-orphan"
    )
    resource_plans = db.relationship(
        "ResourcePlan", backref="event", lazy=True, cascade="all, delete-orphan"
    )
    schedules = db.relationship(
        "EventSchedule", backref="event", lazy=True, cascade="all, delete-orphan"
    )
    event_plans = db.relationship(
        "EventPlan", backref="event", lazy=True, cascade="all, delete-orphan"
    )
    plan_versions = db.relationship(
        "PlanVersion", backref="event", lazy=True, cascade="all, delete-orphan"
    )
    notifications = db.relationship(
        "Notification", backref="event", lazy=True, cascade="all, delete-orphan"
    )
    reports = db.relationship(
        "Report", backref="event", lazy=True, cascade="all, delete-orphan"
    )
    workflow_stages = db.relationship(
        "WorkflowStage", backref="event", lazy=True, cascade="all, delete-orphan"
    )
    venue_recommendations = db.relationship(
        "VenueRecommendation", backref="event", lazy=True, cascade="all, delete-orphan"
    )
    approval_history = db.relationship(
        "ApprovalHistory", backref="event", lazy=True, cascade="all, delete-orphan"
    )
    payments = db.relationship(
        "Payment", backref="event", lazy=True, cascade="all, delete-orphan"
    )
    ai_planner_state = db.relationship(
        "AIPlannerState", backref="event", uselist=False, cascade="all, delete-orphan"
    )
    expenses = db.relationship(
        "EventExpense", backref="event", lazy=True, cascade="all, delete-orphan"
    )

    def to_dict(self, include_requirements: bool = True) -> dict:
        from backend.utils.helpers import normalize_12h_time

        raw_order_status = (self.order_status or "Unpaid").strip()
        norm_order_status = "Fully Paid" if raw_order_status.lower() in ("paid", "fully paid") else raw_order_status

        data = {
            "id": self.id,
            "user_id": self.user_id,
            "title": self.title,
            "event_type": self.event_type,
            "description": self.description,
            "event_date": self.event_date.isoformat() if self.event_date else None,
            "event_time": normalize_12h_time(self.event_time or "09:30 AM"),
            "location": self.location,
            "attendees": self.attendees,
            "duration_hours": self.duration_hours,
            "budget": self.budget,
            "currency": self.currency,
            "status": self.status,
            "order_status": norm_order_status,
            "payment_status": norm_order_status,
            "current_version": self.current_version,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
        if include_requirements and self.requirements:
            data["requirements"] = self.requirements.to_dict()
        return data


class EventRequirement(db.Model):
    __tablename__ = "event_requirements"

    id = db.Column(db.Integer, primary_key=True)
    event_id = db.Column(
        db.Integer, db.ForeignKey("events.id"), nullable=False, unique=True, index=True
    )
    required_services = db.Column(db.JSON, default=list)
    food_requirements = db.Column(db.Text, default="")
    decoration_requirements = db.Column(db.Text, default="")
    av_requirements = db.Column(db.Text, default="")
    seating_requirements = db.Column(db.Text, default="")
    transportation_requirements = db.Column(db.Text, default="")
    additional_requirements = db.Column(db.Text, default="")
    target_audience = db.Column(db.String(200), default="General Attendees")
    preferred_city = db.Column(db.String(160), default="")
    venue_preferences = db.Column(db.Text, default="")
    staff_requirements = db.Column(db.Text, default="")
    special_instructions = db.Column(db.Text, default="")
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "event_id": self.event_id,
            "required_services": self.required_services or [],
            "food_requirements": self.food_requirements or "",
            "decoration_requirements": self.decoration_requirements or "",
            "av_requirements": self.av_requirements or "",
            "seating_requirements": self.seating_requirements or "",
            "transportation_requirements": self.transportation_requirements or "",
            "additional_requirements": self.additional_requirements or "",
            "target_audience": self.target_audience or "General Attendees",
            "preferred_city": self.preferred_city or "",
            "venue_preferences": self.venue_preferences or "",
            "staff_requirements": self.staff_requirements or "",
            "special_instructions": self.special_instructions or "",
        }
