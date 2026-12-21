"""AI Automation, Re-planning, and Specialized Agent Data REST API blueprint."""

import io
import os
import urllib.parse
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from flask import Blueprint, current_app, jsonify, request, send_file
from flask_login import current_user, login_required
from sqlalchemy.orm.attributes import flag_modified
from werkzeug.utils import secure_filename

from backend.agents.coordinator_agent import CoordinatorAgent
from backend.extensions import db
from backend.models.event import Event, EventRequirement
from backend.models.planning import (
    AgentExecution,
    BudgetPlan,
    EventPlan,
    EventSchedule,
    Payment,
    PaymentSetting,
    PlanVersion,
    ResourcePlan,
    VenueRecommendation,
    WorkflowStage,
)
from backend.models.user import User
from backend.services.ai_service import AIService
from backend.services.category_planner import execute_category_plan
from backend.services.notification_service import create_notification
from backend.utils.helpers import normalize_12h_time, parse_event_date, validate_event_payload

agent_bp = Blueprint("agents", __name__, url_prefix="/api")

AGENT_CATALOG = [
    ("coordinator", "Coordinator Agent", "Central orchestrator decomposing requirements and aggregating multi-agent results."),
    ("budget", "Budget Agent", "Estimates category costs, detects overruns, and optimizes spending."),
    ("resources", "Resource Estimation Agent", "Calculates seating, catering, staff, AV, lighting, and security quantities."),
    ("schedule", "Schedule Agent", "Generates chronological run-of-show and pre-event preparation milestones."),
    ("proposal", "Generative AI Proposal Agent", "Synthesizes outputs from all agents into an executive proposal."),
]


def _owned_event(event_id: int) -> Event:
    return Event.query.filter_by(id=event_id, user_id=current_user.id).first()


@agent_bp.post("/agents/execute")
@login_required
def execute_agents():
    data = request.get_json(silent=True) or {}
    raw_event_id = data.get("event_id")
    if not raw_event_id:
        return jsonify({"error": "event_id is required."}), 400
    try:
        event_id = int(raw_event_id)
    except (TypeError, ValueError):
        return jsonify({"error": "event_id must be a valid integer."}), 400

    event = _owned_event(event_id)
    if not event:
        return jsonify({"error": "Event not found."}), 404

    coordinator = CoordinatorAgent()
    result = coordinator.run_full_plan(event, user_email=current_user.email)
    resources_items = (result.get("resources") or {}).get("items") or []
    schedule_items = (result.get("schedule") or {}).get("items") or []
    return jsonify(
        {
            "message": "Multi-agent execution completed.",
            "result": result,
            "summary": {
                "resources_count": len(resources_items),
                "schedule_tasks_count": len(schedule_items),
                "estimated_budget": float((result.get("budget") or {}).get("total_estimated_cost", 0) or 0),
            },
        }
    ), 200


@agent_bp.get("/agents/status/<int:event_id>")
@login_required
def get_agent_status(event_id: int):
    event = _owned_event(event_id)
    if not event:
        return jsonify({"error": "Event not found."}), 404

    CoordinatorAgent().ensure_event_agents_populated(event, user_email=current_user.email)
    version = event.current_version or 1
    executions = (
        AgentExecution.query.filter_by(event_id=event.id, version=version)
        .order_by(AgentExecution.id.desc())
        .all()
    )
    latest_by_key = {}
    for ex in executions:
        if ex.agent_key not in latest_by_key:
            latest_by_key[ex.agent_key] = ex.to_dict()

    agents_status = []
    for key, name, resp in AGENT_CATALOG:
        if key in latest_by_key:
            agents_status.append(latest_by_key[key])
        else:
            agents_status.append(
                {
                    "agent_key": key,
                    "agent_name": name,
                    "responsibility": resp,
                    "status": "Idle",
                    "mode": AIService().get_active_provider(),
                    "summary": "Awaiting execution.",
                    "output_json": {},
                    "execution_time_ms": 0,
                    "version": version,
                    "executed_at": None,
                }
            )

    ai_service = AIService()
    return jsonify(
        {
            "event_id": event.id,
            "event_title": event.title,
            "version": version,
            "ai_provider": ai_service.get_active_provider(),
            "ai_configured": ai_service.is_ai_configured(),
            "agents": agents_status,
        }
    ), 200


@agent_bp.get("/agents/results/<int:event_id>")
@login_required
def get_agent_results(event_id: int):
    event = _owned_event(event_id)
    if not event:
        return jsonify({"error": "Event not found."}), 404

    CoordinatorAgent().ensure_event_agents_populated(event, user_email=current_user.email)
    version = event.current_version or 1
    budget = BudgetPlan.query.filter_by(event_id=event.id, version=version).order_by(BudgetPlan.id.desc()).first()
    resources = ResourcePlan.query.filter_by(event_id=event.id, version=version).order_by(ResourcePlan.id.desc()).first()
    schedule = EventSchedule.query.filter_by(event_id=event.id, version=version).order_by(EventSchedule.id.desc()).first()
    plan = EventPlan.query.filter_by(event_id=event.id, version=version).order_by(EventPlan.id.desc()).first()
    versions = PlanVersion.query.filter_by(event_id=event.id).order_by(PlanVersion.version_number.desc()).all()

    return jsonify(
        {
            "event": event.to_dict(),
            "version": version,
            "budget": budget.to_dict() if budget else None,
            "resources": resources.to_dict() if resources else None,
            "schedule": schedule.to_dict() if schedule else None,
            "proposal": plan.to_dict() if plan else None,
            "versions": [pv.to_dict() for pv in versions],
        }
    ), 200


@agent_bp.post("/events/<int:event_id>/replan")
@login_required
def replan_event(event_id: int):
    event = _owned_event(event_id)
    if not event:
        return jsonify({"error": "Event not found."}), 404

    data = request.get_json(silent=True) or {}
    ok, errors = validate_event_payload(data, partial=True)
    if not ok:
        return jsonify({"error": "Validation failed", "details": errors}), 400

    changed_fields = []
    field_casters = {
        "title": str,
        "event_type": str,
        "description": str,
        "event_time": lambda v: normalize_12h_time(str(v)),
        "location": str,
        "attendees": int,
        "duration_hours": float,
        "budget": float,
        "currency": lambda v: str(v).upper(),
    }
    for key, caster in field_casters.items():
        if key in data and data[key] is not None:
            val = caster(data[key])
            if getattr(event, key) != val:
                setattr(event, key, val)
                changed_fields.append(key)

    if "event_date" in data and data["event_date"]:
        parsed = parse_event_date(str(data["event_date"]))
        if parsed and event.event_date != parsed:
            event.event_date = parsed
            changed_fields.append("event_date")

    req = event.requirements
    if not req:
        req = EventRequirement(event_id=event.id)
        db.session.add(req)

    for rf in [
        "required_services",
        "food_requirements",
        "decoration_requirements",
        "av_requirements",
        "seating_requirements",
        "transportation_requirements",
        "additional_requirements",
        "target_audience",
    ]:
        if rf in data and data[rf] is not None and getattr(req, rf) != data[rf]:
            setattr(req, rf, data[rf])
            changed_fields.append(rf)

    db.session.commit()

    if not changed_fields and data.get("changed_fields"):
        changed_fields = list(data["changed_fields"])

    change_reason = str(
        data.get("change_reason")
        or (f"Updated {', '.join(changed_fields)}" if changed_fields else "Manual full re-plan requested")
    )

    coordinator = CoordinatorAgent()
    result = coordinator.replan_event(
        event=event,
        changed_fields=changed_fields,
        change_reason=change_reason,
        user_email=current_user.email,
    )
    return jsonify({"message": "Event re-planned successfully.", "result": result}), 200


@agent_bp.get("/events/<int:event_id>/budget")
@login_required
def get_event_budget(event_id: int):
    event = _owned_event(event_id)
    if not event:
        return jsonify({"error": "Event not found."}), 404
    budget = BudgetPlan.query.filter_by(event_id=event.id).order_by(BudgetPlan.version.desc(), BudgetPlan.id.desc()).first()
    if not budget:
        CoordinatorAgent().ensure_event_agents_populated(event, user_email=current_user.email)
        budget = BudgetPlan.query.filter_by(event_id=event.id).order_by(BudgetPlan.version.desc(), BudgetPlan.id.desc()).first()
    latest_pay = Payment.query.filter_by(event_id=event.id, user_id=current_user.id).order_by(Payment.created_at.desc()).first()
    verified_pay = (
        Payment.query.filter(
            Payment.event_id == event.id,
            Payment.user_id == current_user.id,
            Payment.status.in_(["Fully Paid", "Paid", "Verified"]),
        )
        .order_by(Payment.verified_at.desc(), Payment.created_at.desc())
        .first()
    )
    ev_dict = event.to_dict(include_requirements=False)
    return jsonify(
        {
            "event": ev_dict,
            "budget": budget.to_dict() if budget else None,
            "payment_status": ev_dict["payment_status"],
            "paid_amount": round(float(verified_pay.amount), 2) if verified_pay else 0.0,
            "latest_payment": latest_pay.to_dict() if latest_pay else None,
        }
    ), 200


@agent_bp.get("/events/<int:event_id>/resources")
@login_required
def get_event_resources(event_id: int):
    event = _owned_event(event_id)
    if not event:
        return jsonify({"error": "Event not found."}), 404
    res = ResourcePlan.query.filter_by(event_id=event.id).order_by(ResourcePlan.version.desc(), ResourcePlan.id.desc()).first()
    if not res:
        CoordinatorAgent().ensure_event_agents_populated(event, user_email=current_user.email)
        res = ResourcePlan.query.filter_by(event_id=event.id).order_by(ResourcePlan.version.desc(), ResourcePlan.id.desc()).first()
    return jsonify({"event": event.to_dict(include_requirements=False), "resources": res.to_dict() if res else None}), 200


@agent_bp.get("/events/<int:event_id>/schedule")
@login_required
def get_event_schedule(event_id: int):
    event = _owned_event(event_id)
    if not event:
        return jsonify({"error": "Event not found."}), 404
    sched = EventSchedule.query.filter_by(event_id=event.id).order_by(EventSchedule.version.desc(), EventSchedule.id.desc()).first()
    if not sched:
        CoordinatorAgent().ensure_event_agents_populated(event, user_email=current_user.email)
        sched = EventSchedule.query.filter_by(event_id=event.id).order_by(EventSchedule.version.desc(), EventSchedule.id.desc()).first()
    return jsonify({"event": event.to_dict(include_requirements=False), "schedule": sched.to_dict() if sched else None}), 200


@agent_bp.put("/events/<int:event_id>/schedule/task/<int:task_id>")
@login_required
def update_schedule_task_status(event_id: int, task_id: int):
    event = _owned_event(event_id)
    if not event:
        return jsonify({"error": "Event not found."}), 404
    sched = EventSchedule.query.filter_by(event_id=event.id).order_by(EventSchedule.version.desc(), EventSchedule.id.desc()).first()
    if not sched:
        return jsonify({"error": "Schedule not found."}), 404
    data = request.get_json(silent=True) or {}
    new_status = str(data.get("status", "Completed"))
    updated = []
    for item in sched.items_json or []:
        copied = dict(item)
        if int(copied.get("id", -1)) == task_id:
            copied["status"] = new_status
        updated.append(copied)
    sched.items_json = updated
    flag_modified(sched, "items_json")
    db.session.commit()
    return jsonify({"schedule": sched.to_dict()}), 200


@agent_bp.get("/events/<int:event_id>/proposal")
@login_required
def get_event_proposal(event_id: int):
    event = _owned_event(event_id)
    if not event:
        return jsonify({"error": "Event not found."}), 404
    plan = EventPlan.query.filter_by(event_id=event.id).order_by(EventPlan.version.desc(), EventPlan.id.desc()).first()
    return jsonify({"event": event.to_dict(include_requirements=False), "proposal": plan.to_dict() if plan else None}), 200


@agent_bp.post("/category-plan/generate")
@login_required
def generate_category_plan():
    data = request.get_json(silent=True) or {}
    slug = str(data.get("category_slug") or "").strip().lower()
    if not slug:
        return jsonify({"error": "category_slug is required."}), 400
    payload, status_code = execute_category_plan(slug, data, user=current_user)
    return jsonify(payload), status_code


ALLOWED_QR_EXTS = {"png", "jpg", "jpeg", "webp"}
MAX_PAYMENT_FILE_BYTES = 5 * 1024 * 1024

PAYMENT_DOMAINS = [
    {
        "key": "venue",
        "label": "Venue Selection",
        "icon": "building-2",
        "aliases": ("venue", "venue selection"),
    },
    {
        "key": "food",
        "label": "Food & Catering",
        "icon": "utensils",
        "aliases": ("food", "catering", "food & catering", "food and catering"),
    },
    {
        "key": "decoration",
        "label": "Tent House & Decoration",
        "icon": "sparkles",
        "aliases": ("decoration", "tent house", "tent house & decoration", "decor"),
    },
    {
        "key": "music",
        "label": "Music & Entertainment",
        "icon": "music",
        "aliases": ("music", "music & entertainment", "equipment", "sound", "dj", "av"),
    },
    {
        "key": "photography",
        "label": "Photography & Videography",
        "icon": "camera",
        "aliases": ("photography", "photography & videography", "photography & video", "videography"),
    },
    {
        "key": "gifts",
        "label": "Gifts / Return Favors",
        "icon": "gift",
        "aliases": ("gifts", "return_gifts", "gifts / return favors", "return favors", "staff", "transportation", "other"),
    },
]
PAYMENT_DOMAIN_KEYS = {d["key"] for d in PAYMENT_DOMAINS}
PAYMENT_DOMAIN_BY_KEY = {d["key"]: d for d in PAYMENT_DOMAINS}


def _match_category_to_domain_key(cat_name: str, cat_key: str = "") -> str:
    ck = str(cat_key or "").strip().lower()
    if ck in PAYMENT_DOMAIN_KEYS:
        return ck
    if ck == "return_gifts":
        return "gifts"
    low = str(cat_name or "").strip().lower()
    for d in PAYMENT_DOMAINS:
        for alias in d["aliases"]:
            if low == alias or alias in low:
                return d["key"]
    return "gifts"


def _resolve_domain_qr_and_upi(domain_key: str):
    """Return (static_qr_url, static_qr_path, upi_id, payee_name, extra_params) for a specific domain."""
    key = str(domain_key or "full").strip().lower()
    if key == "full" or key not in PAYMENT_DOMAIN_KEYS:
        return _resolve_payment_qr_and_upi()

    static_dir = current_app.config.get("STATIC_DIR", "")
    dom_dir = os.path.join(static_dir, "assets", "images", "domain_qrs")
    found_url = None
    found_path = ""
    for ext in ("png", "jpg", "jpeg", "webp"):
        p = os.path.join(dom_dir, f"{key}.{ext}")
        if os.path.isfile(p):
            found_url = f"/static/assets/images/domain_qrs/{key}.{ext}"
            found_path = p
            break

    if found_path:
        decoded_pa, decoded_pn, extra_params = _decode_upi_from_image(found_path)
        return found_url, found_path, decoded_pa.strip(), decoded_pn.strip(), extra_params

    return _resolve_payment_qr_and_upi()


def _compute_event_domains_payload(event: Event, budget: Optional[BudgetPlan], payments: List[Payment]) -> List[Dict[str, Any]]:
    """Aggregate event budget categories into the 6 payment domains with per-domain QR, UPI, and status."""
    cats = list((budget.categories_json or []) if budget else [])
    est_total = round(float(budget.total_estimated_cost) if budget else float(event.budget or 0), 2)

    domain_costs: Dict[str, float] = {d["key"]: 0.0 for d in PAYMENT_DOMAINS}
    domain_cat_names: Dict[str, List[str]] = {d["key"]: [] for d in PAYMENT_DOMAINS}

    for c in cats:
        cost = round(float(c.get("estimated_cost", 0) or 0), 2)
        if cost <= 0:
            continue
        dk = _match_category_to_domain_key(str(c.get("name", "")), str(c.get("key", "")))
        domain_costs[dk] = round(domain_costs[dk] + cost, 2)
        if c.get("name"):
            domain_cat_names[dk].append(str(c["name"]))

    full_verified = any(
        (p.domain_key or "full") == "full" and (p.status or "").strip() in ("Fully Paid", "Paid", "Verified")
        for p in payments
    )
    full_awaiting = any(
        (p.domain_key or "full") == "full" and p.status == "Awaiting Verification"
        for p in payments
    )

    domains_out: List[Dict[str, Any]] = []
    for d in PAYMENT_DOMAINS:
        dk = d["key"]
        amt = round(domain_costs[dk], 2)
        share = round((amt / est_total * 100.0), 1) if est_total > 0 else 0.0
        static_url, _, upi_id, payee_name, extra_params = _resolve_domain_qr_and_upi(dk)
        upi_uri = _build_dynamic_upi_uri(
            upi_id, payee_name, amt, event.currency, event, extra_params, note_suffix=d["label"]
        ) if (upi_id and amt > 0) else ""
        dyn_qr = f"/api/events/{event.id}/payment/qr.png?domain={dk}" if (upi_id and amt > 0) else static_url

        dom_pays = [p for p in payments if (p.domain_key or "full") == dk]
        dom_verified = next((p for p in dom_pays if (p.status or "").strip() in ("Fully Paid", "Paid", "Verified")), None)
        dom_awaiting = next((p for p in dom_pays if p.status == "Awaiting Verification"), None)
        dom_latest = dom_pays[0] if dom_pays else None

        if full_verified or dom_verified:
            dom_status = "Fully Paid"
        elif full_awaiting or dom_awaiting:
            dom_status = "Awaiting Verification"
        elif dom_latest and dom_latest.status == "Rejected":
            dom_status = "Payment Rejected"
        else:
            dom_status = "Unpaid"

        domains_out.append(
            {
                "key": dk,
                "label": d["label"],
                "icon": d["icon"],
                "categories": domain_cat_names[dk],
                "amount": amt,
                "share": share,
                "currency": event.currency,
                "upi_id": upi_id,
                "payee_name": payee_name,
                "static_qr_image_url": static_url,
                "qr_image_url": dyn_qr,
                "upi_uri": upi_uri,
                "status": dom_status,
                "latest_payment": (dom_verified or dom_awaiting or dom_latest).to_dict() if (dom_verified or dom_awaiting or dom_latest) else None,
            }
        )
    return domains_out


def _decode_upi_from_image(image_path: str):
    """Extract verified UPI destination metadata (pa, pn, mc) from the user's preserved QR image."""
    if not image_path or not os.path.isfile(image_path):
        return "", "", {}
    try:
        from PIL import Image
        import zxingcpp

        with Image.open(image_path) as img:
            barcodes = zxingcpp.read_barcodes(img)
        for b in barcodes:
            raw_text = str(getattr(b, "text", "") or "").strip()
            if raw_text.lower().startswith("upi://pay"):
                parsed = urllib.parse.urlparse(raw_text)
                params = urllib.parse.parse_qs(parsed.query, keep_blank_values=False)
                pa = (params.get("pa") or [""])[0].strip()
                pn = (params.get("pn") or [""])[0].strip()
                extra = {
                    k: (v[0].strip() if v else "")
                    for k, v in params.items()
                    if k in ("mc", "mode", "orgid") and v and v[0].strip()
                }
                if pa:
                    return pa, pn, extra
    except Exception:
        pass
    return "", "", {}


def _resolve_payment_qr_and_upi():
    """Return (static_qr_url, static_qr_disk_path, effective_upi_id, payee_name, extra_params)."""
    setting = PaymentSetting.query.order_by(PaymentSetting.id.desc()).first()
    env_upi = str(current_app.config.get("MERCHANT_UPI_ID", "") or "").strip()
    static_dir = current_app.config.get("STATIC_DIR", "")

    found_url = None
    found_path = ""

    # 1. Check DB-configured QR image path if file exists
    if setting and setting.qr_image_url:
        rel = setting.qr_image_url.lstrip("/")
        if rel.startswith("static/"):
            candidate = os.path.join(static_dir, rel[len("static/"):].replace("/", os.sep))
            if not os.path.isfile(candidate):
                candidate = os.path.join(os.path.dirname(static_dir), rel.replace("/", os.sep))
            if os.path.isfile(candidate):
                found_url = setting.qr_image_url
                found_path = candidate

    # 2. Check configured env UPI_QR_IMAGE_PATH
    if not found_url:
        env_qr = str(current_app.config.get("UPI_QR_IMAGE_PATH", "") or "").strip()
        if env_qr:
            rel = env_qr.lstrip("/")
            if rel.startswith("static/"):
                candidate = os.path.join(static_dir, rel[len("static/"):].replace("/", os.sep))
                if not os.path.isfile(candidate):
                    candidate = os.path.join(os.path.dirname(static_dir), rel.replace("/", os.sep))
                if os.path.isfile(candidate):
                    found_url = "/" + rel
                    found_path = candidate
            elif os.path.isfile(env_qr):
                found_url = "/" + env_qr.replace("\\", "/").lstrip("/")
                found_path = env_qr

    # 3. Auto-detect user-supplied exact QR image inside static/assets/images/
    if not found_url:
        img_dir = os.path.join(static_dir, "assets", "images")
        for stem in ("upi-qr", "payment-qr", "qr-code", "qr"):
            for ext in ("png", "jpg", "jpeg", "webp"):
                p = os.path.join(img_dir, f"{stem}.{ext}")
                if os.path.isfile(p):
                    found_url = f"/static/assets/images/{stem}.{ext}"
                    found_path = p
                    break
            if found_url:
                break

    decoded_pa, decoded_pn, extra_params = _decode_upi_from_image(found_path)
    upi_id = (setting.upi_id if setting and setting.upi_id else (env_upi or decoded_pa)).strip()
    return found_url, found_path, upi_id, decoded_pn, extra_params


def _build_dynamic_upi_uri(
    upi_id: str,
    payee_name: str,
    amount: float,
    currency: str,
    event: Event,
    extra_params: dict | None = None,
    note_suffix: str = "",
) -> str:
    if not upi_id or amount <= 0:
        return ""
    params = {"pa": upi_id}
    if payee_name:
        params["pn"] = " ".join(payee_name.split())
    if extra_params:
        for k, v in extra_params.items():
            if v:
                params[k] = v
    params["am"] = f"{float(amount):.2f}"
    params["cu"] = (currency or "INR").upper()
    tn = f"Event {event.id} {note_suffix}".strip() if note_suffix else f"Event {event.id} Payment"
    params["tn"] = tn[:50]
    return "upi://pay?" + urllib.parse.urlencode(params, quote_via=urllib.parse.quote)


def _save_payment_image(file_storage, dest_dir: str, fixed_stem: str = "") -> str:
    if not file_storage or not file_storage.filename:
        return ""
    filename = secure_filename(file_storage.filename)
    if "." not in filename:
        raise ValueError("Uploaded file must have a valid image extension (.png, .jpg, .jpeg, .webp).")
    ext = filename.rsplit(".", 1)[1].lower()
    if ext not in ALLOWED_QR_EXTS:
        raise ValueError("Only PNG, JPG, JPEG, and WEBP images are allowed.")

    raw = file_storage.read()
    if not raw:
        raise ValueError("Uploaded image file is empty.")
    if len(raw) > MAX_PAYMENT_FILE_BYTES:
        raise ValueError("Uploaded image exceeds 5 MB size limit.")

    os.makedirs(dest_dir, exist_ok=True)
    out_name = f"{fixed_stem}.{ext}" if fixed_stem else f"{uuid.uuid4().hex}.{ext}"
    out_path = os.path.join(dest_dir, out_name)
    with open(out_path, "wb") as fh:
        fh.write(raw)
    return out_path


@agent_bp.get("/events/<int:event_id>/payment")
@login_required
def get_event_payment_summary(event_id: int):
    event = _owned_event(event_id)
    if not event:
        return jsonify({"error": "Event not found."}), 404

    budget = BudgetPlan.query.filter_by(event_id=event.id).order_by(BudgetPlan.version.desc(), BudgetPlan.id.desc()).first()
    plan = EventPlan.query.filter_by(event_id=event.id).order_by(EventPlan.version.desc(), EventPlan.id.desc()).first()
    planning_completed = bool(budget and plan)
    payments = Payment.query.filter_by(event_id=event.id, user_id=current_user.id).order_by(Payment.created_at.desc()).all()

    est_total = round(float(budget.total_estimated_cost) if budget else float(event.budget or 0), 2)
    static_qr_url, _, upi_id, payee_name, extra_params = _resolve_payment_qr_and_upi()

    full_upi_uri = _build_dynamic_upi_uri(upi_id, payee_name, est_total, event.currency, event, extra_params)
    dynamic_qr_url = f"/api/events/{event.id}/payment/qr.png" if upi_id else static_qr_url

    domains_payload = _compute_event_domains_payload(event, budget, payments)
    active_domains = [d for d in domains_payload if d["amount"] > 0]
    all_domains_paid = bool(active_domains) and all(d["status"] == "Fully Paid" for d in active_domains)

    ev_dict = event.to_dict(include_requirements=False)
    verified_pay = next((p for p in payments if (p.status or "").strip() in ("Fully Paid", "Paid", "Verified")), None)
    full_verified = next(
        (p for p in payments if (p.domain_key or "full") == "full" and (p.status or "").strip() in ("Fully Paid", "Paid", "Verified")),
        None,
    )
    if full_verified or all_domains_paid or ev_dict["order_status"] == "Fully Paid":
        latest_status = "Fully Paid"
        norm_order_status = "Fully Paid"
    elif any(p.status == "Awaiting Verification" for p in payments):
        latest_status = "Awaiting Verification"
        norm_order_status = ev_dict["order_status"] if ev_dict["order_status"] != "Unpaid" else "Awaiting Verification"
    elif verified_pay:
        latest_status = "Partially Paid"
        norm_order_status = "Partially Paid"
    elif payments:
        latest_status = payments[0].status
        norm_order_status = ev_dict["order_status"]
    else:
        latest_status = "Pending" if planning_completed else "Not Ready"
        norm_order_status = ev_dict["order_status"]

    return jsonify(
        {
            "event": ev_dict,
            "budget": budget.to_dict() if budget else None,
            "planning_completed": planning_completed,
            "payment_mode": "upi_qr",
            "payment_type": "full_payment",
            "final_event_cost": est_total,
            "payable_amount": est_total,
            "static_qr_image_url": static_qr_url,
            "qr_image_url": dynamic_qr_url,
            "upi_id": upi_id,
            "payee_name": payee_name,
            "upi_uri": full_upi_uri,
            "order_status": norm_order_status,
            "payment_status": latest_status,
            "payable_options": {
                "full_estimate": est_total,
                "full_payment": est_total,
                "currency": event.currency,
            },
            "domains": domains_payload,
            "latest_verified_payment": (full_verified or verified_pay).to_dict() if (full_verified or verified_pay) else None,
            "payments": [p.to_dict() for p in payments],
        }
    ), 200


@agent_bp.get("/events/<int:event_id>/payment/qr.png")
@login_required
def get_dynamic_upi_qr_png(event_id: int):
    """Render a scannable Dynamic UPI QR PNG embedding the verified payee UPI ID and exact payable amount (full or domain)."""
    event = _owned_event(event_id)
    if not event:
        return jsonify({"error": "Event not found."}), 404

    domain_key = str(request.args.get("domain") or "full").strip().lower()
    budget = BudgetPlan.query.filter_by(event_id=event.id).order_by(BudgetPlan.version.desc(), BudgetPlan.id.desc()).first()

    if domain_key != "full" and domain_key in PAYMENT_DOMAIN_KEYS:
        payments = Payment.query.filter_by(event_id=event.id, user_id=current_user.id).all()
        domains_payload = _compute_event_domains_payload(event, budget, payments)
        dom_obj = next((d for d in domains_payload if d["key"] == domain_key), None)
        amount = round(float(dom_obj["amount"]) if dom_obj else 0.0, 2)
        note_suffix = dom_obj["label"] if dom_obj else domain_key.title()
        static_qr_url, static_qr_path, upi_id, payee_name, extra_params = _resolve_domain_qr_and_upi(domain_key)
    else:
        domain_key = "full"
        est_total = float(budget.total_estimated_cost) if budget else float(event.budget or 0)
        amount = round(est_total, 2)
        note_suffix = ""
        static_qr_url, static_qr_path, upi_id, payee_name, extra_params = _resolve_payment_qr_and_upi()

    if upi_id and amount > 0:
        import qrcode

        upi_uri = _build_dynamic_upi_uri(upi_id, payee_name, amount, event.currency, event, extra_params, note_suffix=note_suffix)
        qr = qrcode.QRCode(
            version=None,
            error_correction=qrcode.constants.ERROR_CORRECT_M,
            box_size=10,
            border=4,
        )
        qr.add_data(upi_uri)
        qr.make(fit=True)
        img = qr.make_image(fill_color="black", back_color="white")
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        buf.seek(0)
        resp = send_file(buf, mimetype="image/png", download_name=f"upi-qr-event-{event.id}-{domain_key}.png")
        resp.headers["Cache-Control"] = "no-store, max-age=0"
        return resp

    if static_qr_path and os.path.isfile(static_qr_path):
        return send_file(static_qr_path)
    return jsonify({"error": "UPI QR destination is not configured yet."}), 404


@agent_bp.post("/events/<int:event_id>/payment/submit")
@login_required
def submit_qr_event_payment(event_id: int):
    """Submit mandatory UPI QR screenshot proof (Full Event or Individual Domain) for admin verification."""
    event = _owned_event(event_id)
    if not event:
        return jsonify({"error": "Event not found."}), 404

    budget = BudgetPlan.query.filter_by(event_id=event.id).order_by(BudgetPlan.version.desc(), BudgetPlan.id.desc()).first()
    plan = EventPlan.query.filter_by(event_id=event.id).order_by(EventPlan.version.desc(), EventPlan.id.desc()).first()
    if not budget or not plan:
        return jsonify({"error": "Cannot proceed to payment before event planning is completed."}), 400

    is_multipart = bool(request.files or request.form)
    data = request.form if is_multipart else (request.get_json(silent=True) or {})

    domain_key = str(data.get("domain_key") or "full").strip().lower()
    raw_plan = str(data.get("payment_plan") or ("domain_payment" if domain_key != "full" else "full_payment")).strip()

    if domain_key == "full":
        if raw_plan not in ("full_payment", "full_estimate", "full"):
            return jsonify({"error": "Only 100% full payment or separate domain payments are supported."}), 400
        payment_plan = "full_payment"
        domain_label = "Full Event Payment"
    else:
        if domain_key not in PAYMENT_DOMAIN_KEYS:
            return jsonify({"error": f"Unknown payment domain '{domain_key}'."}), 400
        if raw_plan not in ("domain_payment", "full_payment", "full_estimate", "full"):
            return jsonify({"error": "Invalid payment_plan for domain payment."}), 400
        payment_plan = "domain_payment"
        domain_label = PAYMENT_DOMAIN_BY_KEY[domain_key]["label"]

    payer_name = str(data.get("payer_name") or current_user.full_name).strip()
    payer_email = str(data.get("payer_email") or current_user.email).strip()
    upi_tx_id = str(data.get("upi_transaction_id") or "").strip()

    if len(payer_name) < 2 or "@" not in payer_email:
        return jsonify({"error": "Valid billing name and billing email are required."}), 400
    if upi_tx_id and (len(upi_tx_id) < 6 or len(upi_tx_id) > 80):
        return jsonify({"error": "If supplied, UPI Transaction ID must be 6–80 characters."}), 400

    existing_payments = Payment.query.filter_by(event_id=event.id).all()
    if (event.order_status or "").strip() in ("Paid", "Fully Paid") or any(
        (p.domain_key or "full") == "full" and (p.status or "").strip() in ("Fully Paid", "Paid", "Verified")
        for p in existing_payments
    ):
        return jsonify({"error": "This event order is already marked as Fully Paid."}), 409

    if domain_key == "full":
        if any((p.domain_key or "full") == "full" and p.status == "Awaiting Verification" for p in existing_payments):
            return jsonify({"error": "A payment submission for this event is already awaiting verification."}), 409
    else:
        if any((p.domain_key or "full") == domain_key and (p.status or "").strip() in ("Fully Paid", "Paid", "Verified") for p in existing_payments):
            return jsonify({"error": f"{domain_label} is already marked as Fully Paid."}), 409
        if any((p.domain_key or "full") == domain_key and p.status == "Awaiting Verification" for p in existing_payments):
            return jsonify({"error": f"A payment submission for {domain_label} is already awaiting verification."}), 409

    if upi_tx_id:
        dup = Payment.query.filter(
            Payment.upi_transaction_id == upi_tx_id,
            Payment.status != "Rejected",
        ).first()
        if dup:
            return jsonify({"error": "This UPI Transaction ID has already been submitted."}), 409

    if "screenshot" not in request.files or not request.files["screenshot"] or not request.files["screenshot"].filename:
        return jsonify({"error": "Payment screenshot upload is mandatory (PNG, JPG, JPEG, or WEBP)."}), 400

    est_total = float(budget.total_estimated_cost)
    if domain_key == "full":
        amount = round(est_total, 2)
    else:
        domains_payload = _compute_event_domains_payload(event, budget, existing_payments)
        dom_obj = next((d for d in domains_payload if d["key"] == domain_key), None)
        amount = round(float(dom_obj["amount"]) if dom_obj else 0.0, 2)
        if amount <= 0:
            return jsonify({"error": f"No payable cost is configured for {domain_label} in this event."}), 400

    # Reject tampered or mismatched client amounts
    if data.get("amount") not in (None, ""):
        try:
            submitted_amount = round(float(data.get("amount")), 2)
        except (TypeError, ValueError):
            return jsonify({"error": "Invalid payment amount format."}), 400
        if abs(submitted_amount - amount) > 0.01:
            expected_desc = "the complete final event cost" if domain_key == "full" else f"the exact {domain_label} cost"
            return jsonify({"error": f"Payment amount must equal {expected_desc}."}), 400

    if amount <= 0:
        return jsonify({"error": "Payment amount must be greater than zero."}), 400

    try:
        screenshot_path = _save_payment_image(
            request.files["screenshot"],
            current_app.config["PAYMENT_UPLOAD_DIR"],
        )
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    prefix = "QR" if domain_key == "full" else f"QR-{domain_key[:3].upper()}"
    tx_ref = f"{prefix}-{event.id}-{uuid.uuid4().hex[:8].upper()}"
    order_id = f"ord_{uuid.uuid4().hex[:12]}"
    payment = Payment(
        user_id=current_user.id,
        event_id=event.id,
        amount=amount,
        total_estimated_budget=round(est_total, 2),
        advance_percentage=100.0 if domain_key == "full" else round((amount / est_total * 100.0) if est_total > 0 else 0.0, 2),
        remaining_amount=0.0 if domain_key == "full" else round(max(0.0, est_total - amount), 2),
        currency=event.currency,
        payment_plan=payment_plan,
        domain_key=domain_key,
        domain_label=domain_label,
        payment_method="UPI QR",
        payer_name=payer_name,
        payer_email=payer_email,
        transaction_ref=tx_ref,
        upi_transaction_id=upi_tx_id,
        screenshot_path=screenshot_path,
        gateway_mode="upi_qr",
        gateway_order_id=order_id,
        status="Awaiting Verification",
    )
    event.order_status = "Awaiting Verification"
    db.session.add(payment)
    db.session.commit()

    coord = CoordinatorAgent()
    coord.initialize_workflow_stages(event)
    coord._set_stage_status(event.id, "payment", "Awaiting Approval", output_json=payment.to_dict(), version=event.current_version or 1)

    create_notification(
        user_id=current_user.id,
        event_id=event.id,
        title=f"{domain_label} Submitted ({tx_ref})",
        message=f"{domain_label} screenshot proof for {amount} {event.currency} submitted — Awaiting Admin Verification.",
        category="info",
        user_email=current_user.email,
    )
    return jsonify(
        {
            "message": "Payment Submitted Successfully – Awaiting Verification",
            "payment": payment.to_dict(),
            "order_status": event.order_status,
        }
    ), 201


@agent_bp.get("/payments/<int:payment_id>/screenshot")
@login_required
def get_payment_screenshot(payment_id: int):
    payment = db.session.get(Payment, payment_id)
    if not payment or not payment.screenshot_path:
        return jsonify({"error": "Screenshot not found."}), 404
    if payment.user_id != current_user.id and not current_user.is_admin:
        return jsonify({"error": "Permission denied."}), 403
    if not os.path.isfile(payment.screenshot_path):
        return jsonify({"error": "Screenshot file missing on disk."}), 404
    return send_file(payment.screenshot_path)


@agent_bp.get("/admin/payments")
@login_required
def admin_list_payments():
    if not current_user.is_admin:
        return jsonify({"error": "Admin privileges required."}), 403

    status_filter = str(request.args.get("status") or "").strip()
    q = Payment.query.order_by(Payment.created_at.desc())
    if status_filter:
        if status_filter in ("Fully Paid", "Paid"):
            q = q.filter(Payment.status.in_(["Fully Paid", "Paid", "Verified"]))
        else:
            q = q.filter(Payment.status == status_filter)
    rows = q.all()

    enriched = []
    for p in rows:
        ev = db.session.get(Event, p.event_id)
        usr = db.session.get(User, p.user_id)
        item = p.to_dict()
        ev_dict = ev.to_dict(include_requirements=False) if ev else {}
        item["event_title"] = ev.title if ev else f"Event #{p.event_id}"
        item["event_date"] = ev.event_date.isoformat() if (ev and ev.event_date) else ""
        item["event_time"] = normalize_12h_time(ev.event_time) if (ev and ev.event_time) else ""
        item["order_status"] = ev_dict.get("order_status", "") if ev else ""
        item["organizer_name"] = p.payer_name or (usr.full_name if usr else "")
        item["organizer_email"] = p.payer_email or (usr.email if usr else "")
        item["account_email"] = usr.email if usr else ""
        enriched.append(item)

    all_payments = Payment.query.all()
    qr_image_url, _, upi_id, payee_name, _ = _resolve_payment_qr_and_upi()
    domain_qrs = []
    for d in PAYMENT_DOMAINS:
        d_qr, _, d_upi, d_pn, _ = _resolve_domain_qr_and_upi(d["key"])
        domain_qrs.append(
            {
                "key": d["key"],
                "label": d["label"],
                "qr_image_url": d_qr,
                "upi_id": d_upi,
                "payee_name": d_pn,
            }
        )
    return jsonify(
        {
            "payments": enriched,
            "summary": {
                "awaiting_count": sum(1 for x in all_payments if x.status == "Awaiting Verification"),
                "paid_count": sum(1 for x in all_payments if x.status in ("Fully Paid", "Paid", "Verified")),
                "rejected_count": sum(1 for x in all_payments if x.status == "Rejected"),
                "total_paid_amount": round(sum(float(x.amount or 0) for x in all_payments if x.status in ("Fully Paid", "Paid", "Verified")), 2),
            },
            "settings": {
                "qr_image_url": qr_image_url,
                "upi_id": upi_id,
                "payee_name": payee_name,
                "domain_qrs": domain_qrs,
            },
        }
    ), 200


@agent_bp.post("/admin/payments/<int:payment_id>/verify")
@login_required
def admin_verify_payment(payment_id: int):
    if not current_user.is_admin:
        return jsonify({"error": "Admin privileges required."}), 403

    payment = db.session.get(Payment, payment_id)
    if not payment:
        return jsonify({"error": "Payment record not found."}), 404
    event = db.session.get(Event, payment.event_id)
    if not event:
        return jsonify({"error": "Associated event not found."}), 404

    payment.status = "Fully Paid"
    payment.verified_at = datetime.now(timezone.utc).replace(tzinfo=None)
    payment.verified_by_user_id = current_user.id
    payment.rejection_reason = ""
    db.session.flush()

    dom_key = (payment.domain_key or "full").strip().lower()
    dom_label = payment.domain_label or "Full Event Payment"
    all_ev_payments = Payment.query.filter_by(event_id=event.id).all()

    if dom_key == "full":
        all_settled = True
    else:
        budget = BudgetPlan.query.filter_by(event_id=event.id).order_by(BudgetPlan.version.desc(), BudgetPlan.id.desc()).first()
        domains_payload = _compute_event_domains_payload(event, budget, all_ev_payments)
        active_domains = [d for d in domains_payload if d["amount"] > 0]
        all_settled = bool(active_domains) and all(d["status"] == "Fully Paid" for d in active_domains)

    if all_settled:
        event.order_status = "Fully Paid"
        event.status = "completed"
    elif any(p.status == "Awaiting Verification" for p in all_ev_payments):
        event.order_status = "Awaiting Verification"
    else:
        event.order_status = "Partially Paid"
    db.session.commit()

    coord = CoordinatorAgent()
    coord.initialize_workflow_stages(event)
    if all_settled:
        coord._set_stage_status(event.id, "payment", "Completed", output_json=payment.to_dict(), version=event.current_version or 1)
        coord._set_stage_status(event.id, "completed", "Completed", output_json={"transaction_ref": payment.transaction_ref, "upi_transaction_id": payment.upi_transaction_id}, version=event.current_version or 1)

    owner = db.session.get(User, event.user_id)
    create_notification(
        user_id=event.user_id,
        event_id=event.id,
        title=f"{dom_label} Verified ({payment.transaction_ref})",
        message=f"Your payment for {dom_label} ({payment.transaction_ref}) on '{event.title}' has been verified. Event status: {event.order_status}.",
        category="success",
        user_email=owner.email if owner else None,
    )
    msg = (
        "Payment verified and order updated to Fully Paid."
        if all_settled
        else f"{dom_label} payment verified! Remaining event domains can still be paid."
    )
    return jsonify({"message": msg, "payment": payment.to_dict(), "order_status": event.order_status}), 200


@agent_bp.post("/admin/payments/<int:payment_id>/reject")
@login_required
def admin_reject_payment(payment_id: int):
    if not current_user.is_admin:
        return jsonify({"error": "Admin privileges required."}), 403

    payment = db.session.get(Payment, payment_id)
    if not payment:
        return jsonify({"error": "Payment record not found."}), 404
    event = db.session.get(Event, payment.event_id)
    if not event:
        return jsonify({"error": "Associated event not found."}), 404

    data = request.get_json(silent=True) or {}
    reason = str(data.get("reason") or "Submitted payment screenshot could not be verified.").strip()

    payment.status = "Rejected"
    payment.rejection_reason = reason
    payment.verified_by_user_id = current_user.id
    db.session.flush()

    all_ev_payments = Payment.query.filter_by(event_id=event.id).all()
    if any(p.status == "Awaiting Verification" for p in all_ev_payments):
        event.order_status = "Awaiting Verification"
    elif any((p.status or "").strip() in ("Fully Paid", "Paid", "Verified") for p in all_ev_payments):
        event.order_status = "Partially Paid"
    else:
        event.order_status = "Payment Rejected"
    db.session.commit()

    coord = CoordinatorAgent()
    coord.initialize_workflow_stages(event)
    coord._set_stage_status(event.id, "payment", "Needs Revision", output_json=payment.to_dict(), version=event.current_version or 1)

    owner = db.session.get(User, event.user_id)
    dom_label = payment.domain_label or "Full Event Payment"
    create_notification(
        user_id=event.user_id,
        event_id=event.id,
        title=f"{dom_label} Rejected ({payment.transaction_ref})",
        message=f"Your submitted {dom_label} payment for '{event.title}' was rejected: {reason}",
        category="warning",
        user_email=owner.email if owner else None,
    )
    return jsonify({"message": "Payment marked as Rejected.", "payment": payment.to_dict(), "order_status": event.order_status}), 200


@agent_bp.post("/admin/payment-settings")
@login_required
def admin_update_payment_settings():
    """Save the user-supplied exact UPI QR Code image (full or per-domain) and optional Merchant UPI ID."""
    if not current_user.is_admin:
        return jsonify({"error": "Admin privileges required."}), 403

    is_multipart = bool(request.files or request.form)
    data = request.form if is_multipart else (request.get_json(silent=True) or {})
    upi_id = str(data.get("upi_id") or "").strip()
    domain_key = str(data.get("domain_key") or "full").strip().lower()

    if domain_key != "full" and domain_key in PAYMENT_DOMAIN_KEYS:
        if "qr_image" not in request.files or not request.files["qr_image"].filename:
            return jsonify({"error": "Please upload a QR image file for the selected domain."}), 400
        dom_dir = os.path.join(current_app.config["STATIC_DIR"], "assets", "images", "domain_qrs")
        os.makedirs(dom_dir, exist_ok=True)
        for old_ext in ALLOWED_QR_EXTS:
            old_p = os.path.join(dom_dir, f"{domain_key}.{old_ext}")
            if os.path.isfile(old_p):
                os.remove(old_p)
        try:
            _save_payment_image(request.files["qr_image"], dom_dir, fixed_stem=domain_key)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        d_qr, _, d_upi, d_pn, _ = _resolve_domain_qr_and_upi(domain_key)
        return jsonify(
            {
                "message": f"QR code updated for {PAYMENT_DOMAIN_BY_KEY[domain_key]['label']}.",
                "domain_key": domain_key,
                "qr_image_url": d_qr,
                "upi_id": d_upi,
                "payee_name": d_pn,
            }
        ), 200

    setting = PaymentSetting.query.order_by(PaymentSetting.id.desc()).first()
    if not setting:
        setting = PaymentSetting()
        db.session.add(setting)

    if "upi_id" in data:
        setting.upi_id = upi_id

    if "qr_image" in request.files and request.files["qr_image"].filename:
        img_dir = os.path.join(current_app.config["STATIC_DIR"], "assets", "images")
        for old_ext in ALLOWED_QR_EXTS:
            old_p = os.path.join(img_dir, f"upi-qr.{old_ext}")
            if os.path.isfile(old_p):
                os.remove(old_p)
        try:
            saved_path = _save_payment_image(request.files["qr_image"], img_dir, fixed_stem="upi-qr")
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        setting.qr_image_url = f"/static/assets/images/{os.path.basename(saved_path)}"

    db.session.commit()
    qr_url, _, resolved_upi, _, _ = _resolve_payment_qr_and_upi()
    return jsonify({"message": "QR payment settings saved.", "qr_image_url": qr_url, "upi_id": resolved_upi}), 200


# ----------------------------------------------------------------------
# Automated Staged Workflow Endpoints (Stages 1 -> 7)
# ----------------------------------------------------------------------


@agent_bp.post("/workflow/start")
@login_required
def start_workflow():
    data = request.get_json(silent=True) or {}
    ok, errors = validate_event_payload(data, partial=False)
    if not ok:
        return jsonify({"error": "Validation failed", "details": errors}), 400

    ev_date = parse_event_date(str(data["event_date"]))
    services = data.get("required_services") or ["Venue", "Catering", "Decoration", "Equipment and AV", "Staff and Management", "Transportation"]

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
        status="planning",
        current_version=1,
    )
    db.session.add(event)
    db.session.flush()

    req = EventRequirement(
        event_id=event.id,
        required_services=services,
        preferred_city=str(data.get("preferred_city") or data.get("location") or "").strip(),
        venue_preferences=str(data.get("venue_preferences") or "").strip(),
        food_requirements=str(data.get("food_requirements") or "").strip(),
        decoration_requirements=str(data.get("decoration_requirements") or "").strip(),
        av_requirements=str(data.get("av_requirements") or "").strip(),
        seating_requirements=str(data.get("seating_requirements") or "").strip(),
        staff_requirements=str(data.get("staff_requirements") or "").strip(),
        transportation_requirements=str(data.get("transportation_requirements") or "").strip(),
        special_instructions=str(data.get("special_instructions") or "").strip(),
        additional_requirements=str(data.get("additional_requirements") or "").strip(),
        target_audience=str(data.get("target_audience") or "General Attendees").strip(),
    )
    db.session.add(req)
    db.session.commit()

    coord = CoordinatorAgent()
    state = coord.start_staged_workflow(event, user_email=current_user.email)
    return jsonify({"message": "Workflow started and Coordinator Overview ready.", "workflow": state}), 201


@agent_bp.get("/workflow/<int:event_id>")
@login_required
def get_workflow(event_id: int):
    event = _owned_event(event_id)
    if not event:
        return jsonify({"error": "Event not found."}), 404
    coord = CoordinatorAgent()
    return jsonify({"workflow": coord.get_workflow_state(event)}), 200


@agent_bp.post("/workflow/<int:event_id>/stage/<stage_key>/approve")
@login_required
def approve_workflow_stage(event_id: int, stage_key: str):
    event = _owned_event(event_id)
    if not event:
        return jsonify({"error": "Event not found."}), 404
    data = request.get_json(silent=True) or {}
    coord = CoordinatorAgent()
    try:
        state = coord.approve_stage(event, stage_key, notes=str(data.get("notes") or ""), user_email=current_user.email)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    resp_payload = {"message": f"Stage '{stage_key}' approved.", "workflow": state}
    if stage_key == "proposal":
        resp_payload["redirect_url"] = f"/payment?event_id={event.id}"
    return jsonify(resp_payload), 200


@agent_bp.post("/workflow/<int:event_id>/stage/<stage_key>/reject")
@login_required
def reject_workflow_stage(event_id: int, stage_key: str):
    event = _owned_event(event_id)
    if not event:
        return jsonify({"error": "Event not found."}), 404
    data = request.get_json(silent=True) or {}
    coord = CoordinatorAgent()
    try:
        state = coord.reject_stage(event, stage_key, reason=str(data.get("reason") or ""))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"message": f"Stage '{stage_key}' marked for revision.", "workflow": state}), 200


@agent_bp.post("/workflow/<int:event_id>/stage/<stage_key>/regenerate")
@login_required
def regenerate_workflow_stage(event_id: int, stage_key: str):
    event = _owned_event(event_id)
    if not event:
        return jsonify({"error": "Event not found."}), 404
    data = request.get_json(silent=True) or {}
    exclude_names = list(data.get("exclude_names") or [])
    if stage_key == "venue" and not exclude_names and data.get("alternatives"):
        exclude_names = [v.name for v in VenueRecommendation.query.filter_by(event_id=event.id, status="Rejected").all()]

    coord = CoordinatorAgent()
    coord.run_stage(event, stage_key, user_email=current_user.email, exclude_names=exclude_names)
    return jsonify({"message": f"Stage '{stage_key}' regenerated.", "workflow": coord.get_workflow_state(event)}), 200


@agent_bp.put("/workflow/<int:event_id>/stage/<stage_key>/edit")
@login_required
def edit_workflow_stage(event_id: int, stage_key: str):
    event = _owned_event(event_id)
    if not event:
        return jsonify({"error": "Event not found."}), 404
    data = request.get_json(silent=True) or {}
    coord = CoordinatorAgent()
    state = coord.edit_stage(event, stage_key, data, user_email=current_user.email)
    return jsonify({"message": f"Stage '{stage_key}' updated and downstream dependencies flagged.", "workflow": state}), 200


@agent_bp.put("/workflow/<int:event_id>/venues/<int:venue_id>/select")
@login_required
def select_workflow_venue(event_id: int, venue_id: int):
    event = _owned_event(event_id)
    if not event:
        return jsonify({"error": "Event not found."}), 404
    venue = VenueRecommendation.query.filter_by(id=venue_id, event_id=event.id).first()
    if not venue:
        return jsonify({"error": "Venue not found."}), 404
    VenueRecommendation.query.filter_by(event_id=event.id, version=venue.version).update({"selected": False, "status": "Recommended"})
    venue.selected = True
    venue.status = "Approved"
    db.session.commit()
    return jsonify({"workflow": CoordinatorAgent().get_workflow_state(event)}), 200


@agent_bp.put("/workflow/<int:event_id>/venues/<int:venue_id>/reject")
@login_required
def reject_workflow_venue(event_id: int, venue_id: int):
    event = _owned_event(event_id)
    if not event:
        return jsonify({"error": "Event not found."}), 404
    venue = VenueRecommendation.query.filter_by(id=venue_id, event_id=event.id).first()
    if not venue:
        return jsonify({"error": "Venue not found."}), 404
    venue.selected = False
    venue.status = "Rejected"
    db.session.commit()
    return jsonify({"workflow": CoordinatorAgent().get_workflow_state(event)}), 200
