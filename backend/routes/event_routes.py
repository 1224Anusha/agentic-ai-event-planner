"""Event CRUD and version history REST API blueprint."""

from flask import Blueprint, jsonify, request
from flask_login import current_user, login_required

from backend.extensions import db
from backend.models.event import Event, EventRequirement
from backend.models.planning import PlanVersion
from backend.services.notification_service import create_notification
from backend.utils.helpers import normalize_12h_time, parse_event_date, validate_event_payload

event_bp = Blueprint("events", __name__, url_prefix="/api/events")


def _get_owned_event(event_id: int) -> Event:
    event = Event.query.filter_by(id=event_id, user_id=current_user.id).first()
    return event


@event_bp.post("")
@login_required
def create_event():
    data = request.get_json(silent=True) or {}
    ok, errors = validate_event_payload(data, partial=False)
    if not ok:
        return jsonify({"error": "Validation failed", "details": errors}), 400

    ev_date = parse_event_date(str(data["event_date"]))
    event = Event(
        user_id=current_user.id,
        title=str(data["title"]).strip(),
        event_type=str(data["event_type"]).strip(),
        description=str(data["description"]).strip(),
        event_date=ev_date,
        event_time=normalize_12h_time(str(data.get("event_time") or "09:30 AM")),
        location=str(data["location"]).strip(),
        attendees=int(data["attendees"]),
        duration_hours=float(data["duration_hours"]),
        budget=float(data["budget"]),
        currency=str(data.get("currency") or "INR").upper(),
        status="draft",
        current_version=1,
    )
    db.session.add(event)
    db.session.flush()

    req = EventRequirement(
        event_id=event.id,
        required_services=data.get("required_services") or [],
        food_requirements=str(data.get("food_requirements") or "").strip(),
        decoration_requirements=str(data.get("decoration_requirements") or "").strip(),
        av_requirements=str(data.get("av_requirements") or "").strip(),
        seating_requirements=str(data.get("seating_requirements") or "").strip(),
        transportation_requirements=str(data.get("transportation_requirements") or "").strip(),
        additional_requirements=str(data.get("additional_requirements") or "").strip(),
        target_audience=str(data.get("target_audience") or "General Attendees").strip(),
    )
    db.session.add(req)
    db.session.commit()

    create_notification(
        user_id=current_user.id,
        event_id=event.id,
        title=f"Event Created: {event.title}",
        message=f"Saved requirements for {event.title} ({event.event_type}, {event.attendees} guests).",
        category="info",
    )

    return jsonify({"message": "Event created successfully.", "event": event.to_dict()}), 201


@event_bp.get("")
@login_required
def list_events():
    events = Event.query.filter_by(user_id=current_user.id).order_by(Event.created_at.desc()).all()
    return jsonify({"events": [ev.to_dict() for ev in events]}), 200


@event_bp.get("/<int:event_id>")
@login_required
def get_event(event_id: int):
    event = _get_owned_event(event_id)
    if not event:
        return jsonify({"error": "Event not found."}), 404
    return jsonify({"event": event.to_dict()}), 200


@event_bp.put("/<int:event_id>")
@login_required
def update_event(event_id: int):
    event = _get_owned_event(event_id)
    if not event:
        return jsonify({"error": "Event not found."}), 404

    data = request.get_json(silent=True) or {}
    ok, errors = validate_event_payload(data, partial=True)
    if not ok:
        return jsonify({"error": "Validation failed", "details": errors}), 400

    changed_fields = []
    updatable_event = {
        "title": str,
        "event_type": str,
        "description": str,
        "event_time": lambda v: normalize_12h_time(str(v)),
        "location": str,
        "attendees": int,
        "duration_hours": float,
        "budget": float,
        "currency": lambda v: str(v).upper(),
        "status": lambda v: str(v).strip().lower(),
    }
    for key, caster in updatable_event.items():
        if key in data and data[key] is not None:
            new_val = caster(data[key])
            if getattr(event, key) != new_val:
                setattr(event, key, new_val)
                changed_fields.append(key)

    if "event_date" in data and data["event_date"]:
        parsed_date = parse_event_date(str(data["event_date"]))
        if parsed_date and event.event_date != parsed_date:
            event.event_date = parsed_date
            changed_fields.append("event_date")

    req = event.requirements
    if not req:
        req = EventRequirement(event_id=event.id)
        db.session.add(req)

    req_fields = [
        "required_services",
        "food_requirements",
        "decoration_requirements",
        "av_requirements",
        "seating_requirements",
        "transportation_requirements",
        "additional_requirements",
        "target_audience",
    ]
    for rf in req_fields:
        if rf in data and data[rf] is not None and getattr(req, rf) != data[rf]:
            setattr(req, rf, data[rf])
            changed_fields.append(rf)

    db.session.commit()
    return jsonify(
        {
            "message": "Event updated successfully.",
            "changed_fields": changed_fields,
            "event": event.to_dict(),
        }
    ), 200


@event_bp.delete("/<int:event_id>")
@login_required
def delete_event(event_id: int):
    event = _get_owned_event(event_id)
    if not event:
        return jsonify({"error": "Event not found."}), 404
    title = event.title
    db.session.delete(event)
    db.session.commit()
    return jsonify({"message": f"Event '{title}' deleted successfully."}), 200


@event_bp.get("/<int:event_id>/versions")
@login_required
def get_event_versions(event_id: int):
    event = _get_owned_event(event_id)
    if not event:
        return jsonify({"error": "Event not found."}), 404
    versions = (
        PlanVersion.query.filter_by(event_id=event.id)
        .order_by(PlanVersion.version_number.desc())
        .all()
    )
    return jsonify({"versions": [v.to_dict() for v in versions]}), 200
