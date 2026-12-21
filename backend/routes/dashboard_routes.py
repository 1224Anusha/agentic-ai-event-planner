"""Dashboard summary and notifications REST API blueprint."""

from datetime import date
from flask import Blueprint, jsonify
from flask_login import current_user, login_required

from backend.extensions import db
from backend.models.event import Event
from backend.models.planning import (
    AIPlannerState,
    AgentExecution,
    BudgetPlan,
    Notification,
    WorkflowStage,
)
from backend.services.ai_service import AIService

dashboard_bp = Blueprint("dashboard", __name__, url_prefix="/api")


def _is_event_completed(ev: Event, today_val: date) -> bool:
    return (
        str(ev.status or "").strip().lower() == "completed"
        or str(ev.order_status or "").strip().lower() in ("paid", "fully paid")
        or (ev.event_date is not None and ev.event_date < today_val)
    )


def _dedupe_notifications(notifs):
    seen = set()
    clean = []
    for n in notifs:
        sig = (n.event_id, (n.title or "").strip(), (n.message or "").strip())
        if sig in seen:
            continue
        seen.add(sig)
        clean.append(n)
    return clean


@dashboard_bp.get("/dashboard/summary")
@login_required
def dashboard_summary():
    events = Event.query.filter_by(user_id=current_user.id).order_by(Event.created_at.desc(), Event.id.desc()).all()
    today = date.today()

    total_events = len(events)
    upcoming_events = 0
    completed_events = 0
    total_allocated_budget = 0.0
    total_estimated_budget = 0.0
    event_budget_series = []
    category_distribution = {}

    event_titles_by_id = {}

    for ev in events:
        event_titles_by_id[ev.id] = ev.title
        ev_done = _is_event_completed(ev, today)
        if ev_done:
            completed_events += 1
        elif ev.event_date and ev.event_date >= today:
            upcoming_events += 1

        ev_budget = max(0.0, float(ev.budget or 0.0))
        total_allocated_budget += ev_budget

        b = BudgetPlan.query.filter_by(event_id=ev.id).order_by(BudgetPlan.version.desc(), BudgetPlan.id.desc()).first()
        est = float(b.total_estimated_cost) if (b and b.total_estimated_cost is not None) else ev_budget
        total_estimated_budget += max(0.0, est)

        event_budget_series.append(
            {
                "event_id": ev.id,
                "title": ev.title,
                "allocated": round(ev_budget, 2),
                "estimated": round(max(0.0, est), 2),
                "currency": ev.currency,
            }
        )
        cat = ev.event_type or "Other"
        category_distribution[cat] = category_distribution.get(cat, 0) + 1

    # Genuine AI agent execution records (deduplicated to latest run per agent & event)
    event_ids = [e.id for e in events]
    recent_agents = []
    if event_ids:
        raw_execs = (
            AgentExecution.query.filter(
                AgentExecution.event_id.in_(event_ids),
                ~AgentExecution.agent_key.in_(["vendors", "sponsors"]),
            )
            .order_by(AgentExecution.executed_at.desc(), AgentExecution.id.desc())
            .all()
        )
        seen_agent_keys = set()
        for ex in raw_execs:
            ak = (ex.event_id, ex.agent_key)
            if ak in seen_agent_keys:
                continue
            seen_agent_keys.add(ak)
            item = ex.to_dict()
            item["event_title"] = event_titles_by_id.get(ex.event_id, f"Event #{ex.event_id}")
            recent_agents.append(item)
            if len(recent_agents) >= 8:
                break

    if not events:
        agent_execution_status = "No Events Created"
    elif any(a.get("status") == "Processing" for a in recent_agents):
        agent_execution_status = "Running"
    elif any(a.get("status") == "Failed" for a in recent_agents):
        agent_execution_status = "Attention Needed"
    elif recent_agents and any(a.get("status") == "Completed" for a in recent_agents):
        agent_execution_status = "Completed"
    else:
        agent_execution_status = "Not Executed Yet"

    # Real notifications tied strictly to existing events (deduplicated)
    recent_notifications = []
    unread_notifications = 0
    if event_ids:
        raw_notifs = (
            Notification.query.filter(
                Notification.user_id == current_user.id,
                Notification.event_id.in_(event_ids),
            )
            .order_by(Notification.created_at.desc(), Notification.id.desc())
            .limit(30)
            .all()
        )
        clean_notifs = _dedupe_notifications(raw_notifs)
        unread_notifications = sum(1 for n in clean_notifs if not n.is_read)
        recent_notifications = clean_notifs[:6]

    recent_events_enriched = []
    seen_ev_ids = set()
    for ev in events:
        if ev.id in seen_ev_ids:
            continue
        seen_ev_ids.add(ev.id)
        ev_d = ev.to_dict(include_requirements=False)
        ev_done = _is_event_completed(ev, today)
        ev_d["display_status"] = "completed" if ev_done else ("upcoming" if (ev.event_date and ev.event_date >= today) else ev.status)

        planner_state = AIPlannerState.query.filter_by(event_id=ev.id).first()
        stages = (
            WorkflowStage.query.filter(
                WorkflowStage.event_id == ev.id,
                ~WorkflowStage.stage_key.in_(["vendors", "sponsors_schedule"]),
            )
            .order_by(WorkflowStage.stage_order.asc())
            .all()
        )
        if planner_state and isinstance((planner_state.extracted_summary or {}).get("workflow_progress"), dict):
            wp = planner_state.extracted_summary["workflow_progress"]
            wf_steps = wp.get("steps") or []
            total_st = len(wf_steps) or 1
            done_st = sum(1 for st in wf_steps if st.get("status") == "completed")
            active_st = wp.get("current_step_key") or "review_booking"
            ev_d["workflow"] = {
                "total_stages": total_st,
                "completed_stages": done_st,
                "active_stage": active_st,
                "continue_url": f"/ai-planner?event_id={ev.id}",
                "stages": wf_steps,
            }
        else:
            active_st = "completed" if ev_done else "event_input"
            done_count = 0
            for st in stages:
                if st.status in ("Approved", "Completed"):
                    done_count += 1
                elif active_st == "event_input" and st.status in ("Awaiting Approval", "Needs Revision", "Processing", "Failed", "Not Started"):
                    active_st = st.stage_key
            ev_d["workflow"] = {
                "total_stages": len(stages) or 8,
                "completed_stages": done_count,
                "active_stage": active_st,
                "continue_url": f"/create-event?event_id={ev.id}",
                "stages": [s.to_dict() for s in stages],
            }
        recent_events_enriched.append(ev_d)
        if len(recent_events_enriched) >= 6:
            break

    ai_service = AIService()
    return jsonify(
        {
            "user": current_user.to_dict(),
            "stats": {
                "total_events": total_events,
                "upcoming_events": upcoming_events,
                "completed_events": completed_events,
                "total_estimated_budget": round(total_estimated_budget, 2),
                "total_allocated_budget": round(total_allocated_budget, 2),
                "agent_execution_status": agent_execution_status,
                "unread_notifications": unread_notifications,
            },
            "ai_status": {
                "provider": ai_service.get_active_provider(),
                "configured": ai_service.is_ai_configured(),
                "mode_label": "Live Generative AI" if ai_service.is_ai_configured() else "Deterministic Fallback Mode",
            },
            "recent_events": recent_events_enriched,
            "event_budget_series": event_budget_series[:8],
            "category_distribution": category_distribution,
            "recent_agent_activity": recent_agents,
            "notifications": [n.to_dict() for n in recent_notifications],
        }
    ), 200


@dashboard_bp.get("/notifications")
@login_required
def list_notifications():
    user_event_ids = [e.id for e in Event.query.filter_by(user_id=current_user.id).all()]
    if not user_event_ids:
        return jsonify({"notifications": [], "unread_count": 0}), 200

    raw = (
        Notification.query.filter(
            Notification.user_id == current_user.id,
            Notification.event_id.in_(user_event_ids),
        )
        .order_by(Notification.created_at.desc(), Notification.id.desc())
        .limit(80)
        .all()
    )
    clean = _dedupe_notifications(raw)
    unread_count = sum(1 for n in clean if not n.is_read)
    return jsonify({"notifications": [n.to_dict() for n in clean], "unread_count": unread_count}), 200


@dashboard_bp.put("/notifications/<int:notif_id>/read")
@login_required
def mark_notification_read(notif_id: int):
    notif = Notification.query.filter_by(id=notif_id, user_id=current_user.id).first()
    if not notif:
        return jsonify({"error": "Notification not found."}), 404
    notif.is_read = True
    db.session.commit()
    return jsonify({"notification": notif.to_dict()}), 200


@dashboard_bp.put("/notifications/read-all")
@login_required
def mark_all_notifications_read():
    Notification.query.filter_by(user_id=current_user.id, is_read=False).update({"is_read": True})
    db.session.commit()
    return jsonify({"message": "All notifications marked as read."}), 200
