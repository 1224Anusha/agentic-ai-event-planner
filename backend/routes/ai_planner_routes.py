"""REST API blueprint for NLP Event Understanding, Missing-Info Detection, and Customizable AI Workflow."""

from flask import Blueprint, jsonify, request
from flask_login import current_user, login_required

from backend.extensions import db
from backend.models.event import Event
from backend.models.planning import AIPlannerState, EventExpense
from backend.services.nlp_planner_service import (
    EVENT_SELECTION_CATEGORIES,
    analyze_event_prompt,
    build_live_expense_tracker,
    create_or_update_planner_session,
    get_full_planner_payload,
    update_planner_customization,
)
from backend.utils.helpers import MAX_EVENT_BUDGET_INR, MIN_EVENT_BUDGET_INR

ai_planner_bp = Blueprint("ai_planner", __name__, url_prefix="/api/ai-planner")


@ai_planner_bp.get("/categories")
@login_required
def list_planner_categories():
    return jsonify({"categories": EVENT_SELECTION_CATEGORIES}), 200


@ai_planner_bp.post("/analyze")
@login_required
def analyze_prompt():
    data = request.get_json(silent=True) or {}
    prompt = str(data.get("prompt") or "").strip()
    preferred_category = str(data.get("preferred_category") or "").strip()
    existing_fields = data.get("existing_fields") or {}

    if not prompt and not existing_fields and not preferred_category:
        return jsonify({"error": "Please describe your event or select an event category."}), 400

    analysis = analyze_event_prompt(
        prompt_text=prompt,
        preferred_category=preferred_category,
        existing_fields=existing_fields,
    )
    return jsonify(analysis), 200


@ai_planner_bp.post("/confirm")
@login_required
def confirm_and_generate():
    data = request.get_json(silent=True) or {}
    summary = data.get("summary") or {}
    source_prompt = str(data.get("source_prompt") or summary.get("additional_preferences") or "").strip()
    ai_meta = data.get("ai_meta") or {}

    if not str(summary.get("location") or "").strip():
        return jsonify({"error": "Event location / city is required before generating your plan."}), 400
    if not str(summary.get("event_date") or "").strip():
        return jsonify({"error": "Event date is required before generating your plan."}), 400
    try:
        attendees = int(summary.get("attendees") or 0)
    except (TypeError, ValueError):
        attendees = 0
    if attendees < 1:
        return jsonify({"error": "Please enter a valid number of guests (at least 1)."}), 400

    try:
        budget = float(summary.get("budget") or 0)
    except (TypeError, ValueError):
        budget = 0.0
    if budget < MIN_EVENT_BUDGET_INR or budget > MAX_EVENT_BUDGET_INR:
        return jsonify({"error": "Total budget must be between ₹100 and ₹1,00,00,000 (1 Crore)."}), 400

    payload = create_or_update_planner_session(
        user_id=current_user.id,
        user_email=current_user.email,
        summary=summary,
        source_prompt=source_prompt,
        ai_meta=ai_meta,
    )
    ev_id = payload["event"]["id"]
    payload["redirect_url"] = f"/ai-planner?event_id={ev_id}"
    return jsonify({"message": "AI event plan created successfully.", **payload}), 201


@ai_planner_bp.post("/from-requirements")
@login_required
def create_plan_from_dynamic_requirements():
    """Generate an AI event plan directly from the dynamic category & Yes/No requirements wizard."""
    from backend.services.ai_service import AIService

    data = request.get_json(silent=True) or {}
    category = str(data.get("event_type") or "").strip()
    title = str(data.get("title") or "").strip()
    event_date = str(data.get("event_date") or "").strip()
    event_time = str(data.get("event_time") or "06:30 PM").strip()
    location = str(data.get("location") or "").strip()

    if not category or not title or not event_date or not location:
        return jsonify({"error": "Event category, name, date, and city/location are required."}), 400

    try:
        attendees = int(data.get("attendees") or 0)
    except (TypeError, ValueError):
        attendees = 0
    if attendees < 1:
        return jsonify({"error": "Expected number of guests must be at least 1."}), 400

    try:
        budget = float(data.get("budget") or 0)
    except (TypeError, ValueError):
        budget = 0.0
    if budget < MIN_EVENT_BUDGET_INR or budget > MAX_EVENT_BUDGET_INR:
        return jsonify({"error": "Total available budget must be between ₹100 and ₹1,00,00,000 (1 Crore)."}), 400

    service_decisions = data.get("service_decisions") or {}
    if not any(bool(v) for v in service_decisions.values()) and not any(
        bool((v or {}).get("needed")) for v in (data.get("additional_services") or {}).values()
    ):
        # Allow planning even if optional services are minimal, as long as basic details exist
        pass

    ai = AIService()
    ai_meta = {
        "ai_mode": "ai" if ai.is_ai_configured() else "fallback",
        "ai_provider": ai.get_active_provider(),
    }

    summary = {
        "title": title,
        "event_type": category,
        "event_date": event_date,
        "event_time": event_time,
        "duration_hours": float(data.get("duration_hours") or 5.0),
        "location": location,
        "attendees": attendees,
        "budget": budget,
        "currency": str(data.get("currency") or "INR").upper(),
        "food_preference": (data.get("food_prefs") or {}).get("food_type") or "Not Required",
        "decoration_theme": (data.get("decoration_prefs") or {}).get("theme_preference") or data.get("theme") or "Modern",
        "music_preference": (data.get("music_prefs") or {}).get("music_format") or "Not Required",
        "photography_preference": (data.get("photography_prefs") or {}).get("coverage_type") or "Not Required",
        "additional_preferences": str(data.get("notes") or data.get("theme") or ""),
    }

    yes_list = [k.title() for k, v in service_decisions.items() if v]
    source_desc = (
        f"{category} '{title}' on {event_date} at {event_time} in {location} for {attendees} guests. "
        f"Selected services: {', '.join(yes_list) if yes_list else 'Basic Event Setup'}."
    )

    payload = create_or_update_planner_session(
        user_id=current_user.id,
        user_email=current_user.email,
        summary=summary,
        source_prompt=source_desc,
        ai_meta=ai_meta,
        conditional_config={
            "service_decisions": service_decisions,
            "venue_prefs": data.get("venue_prefs") or {},
            "food_prefs": data.get("food_prefs") or {},
            "decoration_prefs": data.get("decoration_prefs") or {},
            "music_prefs": data.get("music_prefs") or {},
            "photography_prefs": data.get("photography_prefs") or {},
            "additional_services": data.get("additional_services") or {},
            "category_details": data.get("category_details") or {},
        },
    )
    ev_id = payload["event"]["id"]
    payload["redirect_url"] = f"/ai-planner?event_id={ev_id}"
    return jsonify({"message": "Customized AI event plan generated from your dynamic requirements!", **payload}), 201


@ai_planner_bp.get("/latest")
@login_required
def get_latest_planner_state():
    latest = (
        AIPlannerState.query.join(Event, AIPlannerState.event_id == Event.id)
        .filter(Event.user_id == current_user.id)
        .order_by(AIPlannerState.updated_at.desc())
        .first()
    )
    if not latest:
        return jsonify({"event": None, "planner": None, "categories": EVENT_SELECTION_CATEGORIES}), 200
    event = Event.query.filter_by(id=latest.event_id, user_id=current_user.id).first()
    return jsonify(get_full_planner_payload(event, latest)), 200


@ai_planner_bp.get("/<int:event_id>")
@login_required
def get_planner_state(event_id: int):
    event = Event.query.filter_by(id=event_id, user_id=current_user.id).first()
    if not event:
        return jsonify({"error": "Event not found."}), 404

    state = AIPlannerState.query.filter_by(event_id=event.id).first()
    if not state:
        # Lazily create an AIPlannerState for pre-existing events created via other forms
        summary = {
            "title": event.title,
            "event_type": event.event_type,
            "event_date": event.event_date.isoformat() if event.event_date else "",
            "event_time": event.event_time or "06:30 PM",
            "location": event.location,
            "attendees": event.attendees,
            "budget": event.budget,
            "currency": event.currency,
            "duration_hours": event.duration_hours,
        }
        return jsonify(
            create_or_update_planner_session(
                user_id=current_user.id,
                user_email=current_user.email,
                summary=summary,
                source_prompt=event.description,
                ai_meta={"ai_mode": "fallback", "ai_provider": "deterministic-engine"},
            )
        ), 200

    return jsonify(get_full_planner_payload(event, state)), 200


@ai_planner_bp.put("/<int:event_id>/customize")
@login_required
def customize_planner_state(event_id: int):
    event = Event.query.filter_by(id=event_id, user_id=current_user.id).first()
    if not event:
        return jsonify({"error": "Event not found."}), 404

    state = AIPlannerState.query.filter_by(event_id=event.id).first()
    if not state:
        return jsonify({"error": "AI planner state not initialized for this event."}), 404

    data = request.get_json(silent=True) or {}
    if "budget" in data and data["budget"] not in (None, ""):
        try:
            b = float(data["budget"])
        except (TypeError, ValueError):
            return jsonify({"error": "Budget must be numeric."}), 400
        if b < MIN_EVENT_BUDGET_INR or b > MAX_EVENT_BUDGET_INR:
            return jsonify({"error": "Budget must be between ₹100 and ₹1,00,00,000 (1 Crore)."}), 400

    updated = update_planner_customization(event, state, data)
    return jsonify({"message": "Event plan updated.", **updated}), 200


@ai_planner_bp.get("/<int:event_id>/expenses")
@login_required
def list_planner_expenses(event_id: int):
    event = Event.query.filter_by(id=event_id, user_id=current_user.id).first()
    if not event:
        return jsonify({"error": "Event not found."}), 404
    state = AIPlannerState.query.filter_by(event_id=event.id).first()
    tracker = build_live_expense_tracker(event, state.budget_summary if state else {})
    return jsonify({"expense_tracker": tracker}), 200


@ai_planner_bp.post("/<int:event_id>/expenses")
@login_required
def add_planner_expense(event_id: int):
    event = Event.query.filter_by(id=event_id, user_id=current_user.id).first()
    if not event:
        return jsonify({"error": "Event not found."}), 404
    state = AIPlannerState.query.filter_by(event_id=event.id).first()
    if not state:
        return jsonify({"error": "AI planner state not initialized for this event."}), 404

    data = request.get_json(silent=True) or {}
    service_key = str(data.get("service_key") or "other").strip()[:60]
    service_name = str(data.get("service_name") or service_key.replace("_", " ").title()).strip()[:120]
    vendor_name = str(data.get("vendor_name") or "").strip()[:180]
    notes = str(data.get("notes") or "").strip()
    status = str(data.get("status") or "Paid").strip().title()
    if status not in ("Paid", "Pending"):
        return jsonify({"error": "Expense status must be Paid or Pending."}), 400

    try:
        amount = round(float(data.get("amount") or 0), 2)
    except (TypeError, ValueError):
        return jsonify({"error": "Expense amount must be numeric."}), 400
    if amount <= 0 or amount > 100000000:
        return jsonify({"error": "Expense amount must be greater than ₹0."}), 400

    exp = EventExpense(
        user_id=current_user.id,
        event_id=event.id,
        service_key=service_key,
        service_name=service_name,
        vendor_name=vendor_name,
        amount=amount,
        status=status,
        notes=notes,
    )
    db.session.add(exp)
    db.session.commit()
    return jsonify({"message": "Expense recorded.", "expense": exp.to_dict(), **get_full_planner_payload(event, state)}), 201


@ai_planner_bp.put("/<int:event_id>/expenses/<int:expense_id>")
@login_required
def update_planner_expense(event_id: int, expense_id: int):
    event = Event.query.filter_by(id=event_id, user_id=current_user.id).first()
    if not event:
        return jsonify({"error": "Event not found."}), 404
    state = AIPlannerState.query.filter_by(event_id=event.id).first()
    exp = EventExpense.query.filter_by(id=expense_id, event_id=event.id, user_id=current_user.id).first()
    if not exp or not state:
        return jsonify({"error": "Expense record not found."}), 404

    data = request.get_json(silent=True) or {}
    if "status" in data:
        new_status = str(data["status"] or "").strip().title()
        if new_status not in ("Paid", "Pending"):
            return jsonify({"error": "Expense status must be Paid or Pending."}), 400
        exp.status = new_status
    db.session.commit()
    return jsonify({"message": "Expense updated.", "expense": exp.to_dict(), **get_full_planner_payload(event, state)}), 200


@ai_planner_bp.delete("/<int:event_id>/expenses/<int:expense_id>")
@login_required
def delete_planner_expense(event_id: int, expense_id: int):
    event = Event.query.filter_by(id=event_id, user_id=current_user.id).first()
    if not event:
        return jsonify({"error": "Event not found."}), 404
    state = AIPlannerState.query.filter_by(event_id=event.id).first()
    exp = EventExpense.query.filter_by(id=expense_id, event_id=event.id, user_id=current_user.id).first()
    if not exp or not state:
        return jsonify({"error": "Expense record not found."}), 404

    db.session.delete(exp)
    db.session.commit()
    return jsonify({"message": "Expense removed.", **get_full_planner_payload(event, state)}), 200
