"""Coordinator Agent: central orchestrator controlling both full-pipeline runs and staged approval workflow."""

import json
import logging
import time
from typing import Any, Dict, List, Optional

from sqlalchemy.orm.attributes import flag_modified

from backend.agents.budget_agent import BudgetAgent
from backend.agents.proposal_agent import ProposalAgent
from backend.agents.resource_agent import ResourceAgent
from backend.agents.schedule_agent import ScheduleAgent
from backend.agents.venue_agent import VenueAgent
from backend.extensions import db
from backend.models.event import Event, EventRequirement
from backend.models.planning import (
    AgentExecution,
    ApprovalHistory,
    BudgetPlan,
    EventPlan,
    EventSchedule,
    Payment,
    PlanVersion,
    ResourcePlan,
    VenueRecommendation,
    WorkflowStage,
)
from backend.services.ai_service import AIService
from backend.services.notification_service import create_notification
from backend.utils.helpers import classify_budget_tier, compute_event_status, format_money, normalize_12h_time, parse_event_date

logger = logging.getLogger(__name__)


WORKFLOW_STAGE_DEFS = [
    ("event_input", 1, "Event Input"),
    ("coordinator", 2, "Coordinator"),
    ("venue", 3, "Venue"),
    ("budget", 4, "Budget"),
    ("schedule", 5, "Schedule"),
    ("proposal", 6, "Final Proposal"),
    ("payment", 7, "Payment"),
    ("completed", 8, "Completed"),
]

DOWNSTREAM_DEPENDENCIES = {
    "event_input": ["coordinator", "venue", "budget", "schedule", "proposal", "payment", "completed"],
    "coordinator": ["venue", "budget", "schedule", "proposal", "payment", "completed"],
    "venue": ["budget", "schedule", "proposal", "payment", "completed"],
    "budget": ["schedule", "proposal", "payment", "completed"],
    "schedule": ["proposal", "payment", "completed"],
    "proposal": ["payment", "completed"],
}


class CoordinatorAgent:
    agent_key = "coordinator"
    agent_name = "Coordinator Agent"
    responsibility = "Analyze requirements, create planning strategy, orchestrate specialized agents, and manage stage approvals."

    FIELD_IMPACT_MAP = {
        "budget": ["budget", "resources", "schedule", "proposal"],
        "attendees": ["budget", "resources", "proposal"],
        "event_date": ["schedule", "proposal"],
        "event_time": ["schedule", "proposal"],
        "duration_hours": ["budget", "resources", "schedule", "proposal"],
        "event_type": ["budget", "resources", "schedule", "proposal"],
        "location": ["proposal"],
        "currency": ["budget", "proposal"],
        "required_services": ["budget", "resources", "proposal"],
        "food_requirements": ["budget", "resources", "schedule", "proposal"],
        "decoration_requirements": ["budget", "resources", "proposal"],
        "av_requirements": ["budget", "resources", "proposal"],
        "seating_requirements": ["resources", "proposal"],
        "transportation_requirements": ["budget", "proposal"],
        "target_audience": ["proposal"],
    }

    def __init__(self):
        self.venue_agent = VenueAgent()
        self.budget_agent = BudgetAgent()
        self.resource_agent = ResourceAgent()
        self.schedule_agent = ScheduleAgent()
        self.proposal_agent = ProposalAgent()

    # ------------------------------------------------------------------
    # Staged Automated Workflow (Stages 1 -> 8)
    # ------------------------------------------------------------------

    def initialize_workflow_stages(self, event: Event) -> List[WorkflowStage]:
        """Ensure all 8 WorkflowStage records exist for an event."""
        existing = {s.stage_key: s for s in WorkflowStage.query.filter_by(event_id=event.id).all()}
        created_or_existing = []
        for key, order, name in WORKFLOW_STAGE_DEFS:
            if key not in existing:
                st = WorkflowStage(
                    event_id=event.id,
                    stage_key=key,
                    stage_order=order,
                    stage_name=name,
                    status="Completed" if key == "event_input" else "Not Started",
                    version=event.current_version or 1,
                )
                db.session.add(st)
                created_or_existing.append(st)
            else:
                created_or_existing.append(existing[key])
        db.session.commit()
        return sorted(created_or_existing, key=lambda x: x.stage_order)

    def start_staged_workflow(self, event: Event, user_email: Optional[str] = None) -> Dict[str, Any]:
        """Initialize stages for Stage 1 and automatically execute Stage 2 (Coordinator Overview)."""
        self.initialize_workflow_stages(event)
        self._set_stage_status(event.id, "event_input", "Completed", output_json=event.to_dict())
        self.run_stage(event, "coordinator", user_email=user_email)
        return self.get_workflow_state(event)

    def _set_stage_status(
        self,
        event_id: int,
        stage_key: str,
        status: str,
        output_json: Optional[Dict[str, Any]] = None,
        error_message: str = "",
        version: Optional[int] = None,
    ) -> WorkflowStage:
        st = WorkflowStage.query.filter_by(event_id=event_id, stage_key=stage_key).first()
        if not st:
            meta = next((d for d in WORKFLOW_STAGE_DEFS if d[0] == stage_key), (stage_key, 99, stage_key.title()))
            st = WorkflowStage(event_id=event_id, stage_key=stage_key, stage_order=meta[1], stage_name=meta[2])
            db.session.add(st)
        st.status = status
        if output_json is not None:
            st.output_json = output_json
            flag_modified(st, "output_json")
        st.error_message = error_message
        if version is not None:
            st.version = version
        db.session.commit()
        return st

    def _build_req_context(self, event: Event) -> Dict[str, Any]:
        req_data = event.requirements.to_dict() if event.requirements else {}
        if req_data.get("additional_requirements"):
            try:
                parsed = json.loads(req_data["additional_requirements"])
                if isinstance(parsed, dict) and "category_details" in parsed:
                    req_data["category_slug"] = parsed.get("category_slug", "")
                    req_data["category_details"] = parsed.get("category_details", {})
            except Exception:
                pass
        return req_data

    def _generate_coordinator_overview(self, event_data: Dict[str, Any], req_data: Dict[str, Any]) -> Tuple[Dict[str, Any], str, str]:
        ai = AIService()

        def fallback() -> Dict[str, Any]:
            title = event_data.get("title", "Event")
            ev_type = event_data.get("event_type", "Event")
            attendees = event_data.get("attendees", 100)
            budget = float(event_data.get("budget", 100000))
            cur = event_data.get("currency", "INR")
            city = req_data.get("preferred_city") or event_data.get("location", "")
            duration = event_data.get("duration_hours", 6)
            tier = classify_budget_tier(budget, cur)

            return {
                "budget_tier": tier,
                "event_summary": (
                    f"'{title}' is a {ev_type} ({tier['label']}) planned for {event_data.get('event_date')} at {city} "
                    f"for {attendees} attendees over {duration} hours strictly within {format_money(budget, cur)}."
                ),
                "event_objectives": [
                    f"Deliver an engaging {ev_type} tailored to {req_data.get('target_audience') or 'all attendees'}.",
                    f"Shortlist affordable venues in {city} supporting {attendees} guests within {format_money(budget, cur)}.",
                    f"Coordinate {tier['catering_style'].lower()} & {tier['decor_style'].lower()} within budget.",
                    "Build a budget-aligned schedule and operational roadmap.",
                ],
                "estimated_requirements": {
                    "venue_capacity_needed": int(attendees * (1.0 if tier["key"] in ("basic", "small") else 1.1)),
                    "estimated_staff_count": 2 if tier["key"] == "basic" else (3 if tier["key"] == "small" else max(4, int(attendees / 30) + 2)),
                    "key_services": req_data.get("required_services") or ["Venue", "Catering", "Decoration", "Equipment", "Staff", "Transportation"],
                    "venue_preference": req_data.get("venue_preferences") or tier["label"],
                    "catering_note": req_data.get("food_requirements") or tier["catering_style"],
                },
                "planning_strategy": (
                    f"Using {tier['label']} within {format_money(budget, cur)}: Stage 3 ranks affordable venues in {city} first; "
                    f"Stage 4 guarantees total expenses never exceed {format_money(budget, cur)} with full resource allocation; "
                    f"Stage 5 tailors the event schedule to {tier['label']} before PDF proposal & UPI QR checkout."
                ),
                "recommended_next_steps": [
                    "Review this budget-tiered overview and approve to launch Venue Selection.",
                    "Edit requirements or budget (₹100 – ₹1,00,00,000) anytime to recalculate all AI agents.",
                ],
            }

        system_prompt = (
            "You are the Coordinator Agent for an Agentic AI Event Planner. Analyze the event requirements "
            "and return ONLY valid JSON with keys: event_summary (string), event_objectives (list of strings), "
            "estimated_requirements (object), planning_strategy (string), recommended_next_steps (list of strings)."
        )
        user_prompt = json.dumps({"event": event_data, "requirements": req_data})
        raw, mode, provider = ai.generate_structured_json(system_prompt, user_prompt, fallback, strict=True)
        if mode == "ai":
            base = fallback()
            base["event_summary"] = str(raw.get("event_summary") or base["event_summary"])
            if isinstance(raw.get("event_objectives"), list) and raw["event_objectives"]:
                base["event_objectives"] = [str(x) for x in raw["event_objectives"]]
            if isinstance(raw.get("estimated_requirements"), dict):
                base["estimated_requirements"] = raw["estimated_requirements"]
            base["planning_strategy"] = str(raw.get("planning_strategy") or base["planning_strategy"])
            if isinstance(raw.get("recommended_next_steps"), list) and raw["recommended_next_steps"]:
                base["recommended_next_steps"] = [str(x) for x in raw["recommended_next_steps"]]
            return base, mode, provider
        return fallback(), mode, provider

    def run_stage(
        self,
        event: Event,
        stage_key: str,
        user_email: Optional[str] = None,
        exclude_names: Optional[List[str]] = None,
    ) -> WorkflowStage:
        """Execute a single workflow stage's AI agent and persist results + stage status."""
        self.initialize_workflow_stages(event)
        version = event.current_version or 1
        event_data = event.to_dict(include_requirements=False)
        req_data = self._build_req_context(event)

        self._set_stage_status(event.id, stage_key, "Processing", error_message="", version=version)
        t0 = time.perf_counter()

        try:
            if stage_key == "coordinator":
                out, mode, _ = self._generate_coordinator_overview(event_data, req_data)
                self._record_agent_step(
                    event.id, version, self.agent_key, self.agent_name, self.responsibility,
                    "Completed", mode, out, out["event_summary"],
                    execution_time_ms=int((time.perf_counter() - t0) * 1000),
                )
                return self._set_stage_status(event.id, "coordinator", "Awaiting Approval", output_json=out, version=version)

            if stage_key == "venue":
                v_out, v_mode, _ = self.venue_agent.run(event_data, req_data, exclude_names=exclude_names)
                VenueRecommendation.query.filter_by(event_id=event.id, version=version).delete()
                saved_venues = []
                for idx, v in enumerate(v_out["venues"]):
                    vr = VenueRecommendation(
                        event_id=event.id,
                        version=version,
                        name=v["name"],
                        location=v["location"],
                        capacity=v["capacity"],
                        facilities_json=v["facilities"],
                        estimated_price=v["estimated_price"],
                        currency=v["currency"],
                        availability_status=v["availability_status"],
                        recommendation_reason=v["recommendation_reason"],
                        is_demo=v.get("is_demo", True),
                        status="Approved" if idx == 0 else "Recommended",
                        selected=(idx == 0),
                    )
                    db.session.add(vr)
                    saved_venues.append(vr)
                db.session.commit()
                out_payload = {"venues": [v.to_dict() for v in saved_venues]}
                self._record_agent_step(
                    event.id, version, self.venue_agent.agent_key, self.venue_agent.agent_name, self.venue_agent.responsibility,
                    "Completed", v_mode, out_payload, f"Shortlisted {len(saved_venues)} candidate venues.",
                    execution_time_ms=int((time.perf_counter() - t0) * 1000),
                )
                return self._set_stage_status(event.id, "venue", "Awaiting Approval", output_json=out_payload, version=version)

            if stage_key == "budget":
                sel_venue_row = VenueRecommendation.query.filter_by(event_id=event.id, selected=True).order_by(VenueRecommendation.version.desc(), VenueRecommendation.id.desc()).first()
                sel_venue = sel_venue_row.to_dict() if sel_venue_row else None

                b_out, b_mode, _ = self.budget_agent.run(
                    event_data, req_data, selected_venue=sel_venue, strict_ai=True
                )
                r_out, r_mode, _ = self.resource_agent.run(event_data, req_data)

                BudgetPlan.query.filter_by(event_id=event.id, version=version).delete()
                b_model = BudgetPlan(
                    event_id=event.id,
                    version=version,
                    available_budget=b_out["available_budget"],
                    total_estimated_cost=b_out["total_estimated_cost"],
                    remaining_budget=b_out["remaining_budget"],
                    is_over_budget=b_out["is_over_budget"],
                    overrun_amount=b_out["overrun_amount"],
                    currency=b_out["currency"],
                    categories_json=b_out["categories"],
                    savings_opportunities_json=b_out["savings_opportunities"],
                    optimization_suggestions_json=b_out["optimization_suggestions"],
                    notes=b_out["notes"],
                    mode=b_mode,
                )
                db.session.add(b_model)

                ResourcePlan.query.filter_by(event_id=event.id, version=version).delete()
                r_model = ResourcePlan(
                    event_id=event.id,
                    version=version,
                    items_json=r_out["items"],
                    total_items_count=r_out["total_items_count"],
                    summary=r_out["summary"],
                    mode=r_mode,
                )
                db.session.add(r_model)
                db.session.commit()

                self._record_agent_step(
                    event.id, version, self.budget_agent.agent_key, self.budget_agent.agent_name, self.budget_agent.responsibility,
                    "Completed", b_mode, b_out, b_out["notes"],
                    execution_time_ms=int((time.perf_counter() - t0) * 1000),
                )
                self._record_agent_step(
                    event.id, version, self.resource_agent.agent_key, self.resource_agent.agent_name, self.resource_agent.responsibility,
                    "Completed", r_mode, r_out, r_out["summary"],
                    execution_time_ms=int((time.perf_counter() - t0) * 1000),
                )
                out_payload = {"budget": b_out, "resources": r_out}
                return self._set_stage_status(event.id, "budget", "Awaiting Approval", output_json=out_payload, version=version)

            if stage_key == "schedule":
                sc_out, sc_mode, _ = self.schedule_agent.run(event_data, req_data, strict_ai=True)

                EventSchedule.query.filter_by(event_id=event.id, version=version).delete()
                sc_model = EventSchedule(
                    event_id=event.id,
                    version=version,
                    schedule_date=event.event_date,
                    items_json=sc_out["items"],
                    total_tasks=sc_out["total_tasks"],
                    summary=sc_out["summary"],
                    mode=sc_mode,
                )
                db.session.add(sc_model)
                db.session.commit()

                self._record_agent_step(
                    event.id, version, self.schedule_agent.agent_key, self.schedule_agent.agent_name, self.schedule_agent.responsibility,
                    "Completed", sc_mode, sc_out, sc_out["summary"],
                    execution_time_ms=int((time.perf_counter() - t0) * 1000),
                )
                out_payload = {"schedule": sc_model.to_dict()}
                return self._set_stage_status(event.id, "schedule", "Awaiting Approval", output_json=out_payload, version=version)

            if stage_key == "proposal":
                sel_venue_row = VenueRecommendation.query.filter_by(event_id=event.id, selected=True).order_by(VenueRecommendation.version.desc(), VenueRecommendation.id.desc()).first()
                sel_venue = sel_venue_row.to_dict() if sel_venue_row else None
                b_row = BudgetPlan.query.filter_by(event_id=event.id).order_by(BudgetPlan.version.desc(), BudgetPlan.id.desc()).first()
                r_row = ResourcePlan.query.filter_by(event_id=event.id).order_by(ResourcePlan.version.desc(), ResourcePlan.id.desc()).first()
                sc_row = EventSchedule.query.filter_by(event_id=event.id).order_by(EventSchedule.version.desc(), EventSchedule.id.desc()).first()

                b_data = b_row.to_dict() if b_row else self.budget_agent.run(event_data, req_data)[0]
                r_data = r_row.to_dict() if r_row else self.resource_agent.run(event_data, req_data)[0]
                sc_data = sc_row.to_dict() if sc_row else self.schedule_agent.run(event_data, req_data)[0]

                p_out, p_mode, _ = self.proposal_agent.run(
                    event_data, req_data, b_data, r_data, sc_data, selected_venue=sel_venue, strict_ai=True
                )

                EventPlan.query.filter_by(event_id=event.id, version=version).delete()
                plan_model = EventPlan(
                    event_id=event.id,
                    version=version,
                    title=p_out["title"],
                    overview=p_out["overview"],
                    objectives_json=p_out["objectives"],
                    requirements_summary=p_out["requirements_summary"],
                    budget_summary_json=p_out["budget_summary"],
                    resource_summary_json=p_out["resource_summary"],
                    schedule_summary_json=p_out["schedule_summary"],
                    ai_recommendations_json=p_out["ai_recommendations"],
                    conclusion=p_out["conclusion"],
                    proposal_markdown=p_out["proposal_markdown"],
                    full_plan_json={
                        "selected_venue": sel_venue or {},
                        "staff_responsibilities": p_out.get("staff_responsibilities", []),
                        "tailored_recommendations": p_out.get("tailored_recommendations", {}),
                    },
                    generation_mode=p_mode,
                )
                db.session.add(plan_model)
                db.session.commit()

                # Save PlanVersion snapshot
                prev_ver = PlanVersion.query.filter_by(event_id=event.id).order_by(PlanVersion.version_number.desc()).first()
                if not prev_ver or prev_ver.version_number != version:
                    db.session.add(
                        PlanVersion(
                            event_id=event.id,
                            version_number=version,
                            change_reason="Staged AI Workflow Proposal Generated",
                            changed_fields_json=[],
                            requirements_snapshot_json={"event": event_data, "requirements": req_data},
                            plan_snapshot_json={
                                "available_budget": b_data.get("available_budget", 0),
                                "total_estimated_cost": b_data.get("total_estimated_cost", 0),
                                "is_over_budget": b_data.get("is_over_budget", False),
                                "resource_items_count": r_data.get("total_items_count", 0),
                                "schedule_tasks_count": sc_data.get("total_tasks", 0),
                                "generation_mode": p_mode,
                            },
                            comparison_summary_json={"has_previous": bool(prev_ver), "summary": f"Generated proposal v{version}."},
                        )
                    )
                event.status = compute_event_status(event.event_date, "planned")
                db.session.commit()

                self._record_agent_step(
                    event.id, version, self.proposal_agent.agent_key, self.proposal_agent.agent_name, self.proposal_agent.responsibility,
                    "Completed", p_mode, {"title": p_out["title"]}, f"Generated complete proposal '{p_out['title']}'.",
                    execution_time_ms=int((time.perf_counter() - t0) * 1000),
                )
                return self._set_stage_status(event.id, "proposal", "Awaiting Approval", output_json=plan_model.to_dict(), version=version)

            raise ValueError(f"Unknown stage_key: {stage_key}")
        except Exception as exc:
            logger.exception("Stage '%s' failed for event %s", stage_key, event.id)
            self._record_agent_step(
                event.id, version, stage_key, f"{stage_key.title()} Agent", "Automated stage execution",
                "Failed", "ai", {}, f"Stage '{stage_key}' failed.", str(exc),
                execution_time_ms=int((time.perf_counter() - t0) * 1000),
            )
            return self._set_stage_status(event.id, stage_key, "Failed", error_message=str(exc), version=version)

    def approve_stage(self, event: Event, stage_key: str, notes: str = "", user_email: Optional[str] = None) -> Dict[str, Any]:
        """Approve the current stage, log ApprovalHistory, and automatically start the next stage."""
        self.initialize_workflow_stages(event)
        version = event.current_version or 1
        stage = WorkflowStage.query.filter_by(event_id=event.id, stage_key=stage_key).first()
        if not stage:
            raise ValueError("Stage not found.")

        if stage_key == "venue":
            sel = VenueRecommendation.query.filter_by(event_id=event.id, selected=True).first()
            if not sel:
                raise ValueError("Please select a venue before approving.")

        db.session.add(
            ApprovalHistory(
                event_id=event.id,
                stage_key=stage_key,
                action="approve",
                notes=notes or f"Approved {stage.stage_name}",
                version=version,
                snapshot_json=stage.output_json or {},
            )
        )
        self._set_stage_status(event.id, stage_key, "Approved", version=version)

        next_map = {
            "coordinator": "venue",
            "venue": "budget",
            "budget": "schedule",
            "schedule": "proposal",
        }
        if stage_key in next_map:
            self.run_stage(event, next_map[stage_key], user_email=user_email)
        elif stage_key == "proposal":
            self._set_stage_status(event.id, "payment", "Awaiting Approval", output_json={"ready_for_payment": True}, version=version)
            create_notification(
                user_id=event.user_id,
                event_id=event.id,
                title=f"Proposal Approved: {event.title}",
                message="Final event proposal approved. Proceed to Payment to confirm booking.",
                category="success",
                user_email=user_email,
            )

        return self.get_workflow_state(event)

    def reject_stage(self, event: Event, stage_key: str, reason: str = "") -> Dict[str, Any]:
        """Mark stage as Needs Revision and record rejection in ApprovalHistory."""
        self.initialize_workflow_stages(event)
        stage = WorkflowStage.query.filter_by(event_id=event.id, stage_key=stage_key).first()
        if not stage:
            raise ValueError("Stage not found.")
        db.session.add(
            ApprovalHistory(
                event_id=event.id,
                stage_key=stage_key,
                action="reject",
                notes=reason or "Rejected by organizer for revision",
                version=event.current_version or 1,
                snapshot_json=stage.output_json or {},
            )
        )
        self._set_stage_status(event.id, stage_key, "Needs Revision", version=event.current_version or 1)
        return self.get_workflow_state(event)

    def edit_stage(self, event: Event, stage_key: str, edits: Dict[str, Any], user_email: Optional[str] = None) -> Dict[str, Any]:
        """Apply edits to a stage, mark dependent later stages Needs Revision, preserve version snapshot."""
        self.initialize_workflow_stages(event)
        old_version = event.current_version or 1
        new_version = old_version + 1
        event.current_version = new_version

        stage = WorkflowStage.query.filter_by(event_id=event.id, stage_key=stage_key).first()
        db.session.add(
            ApprovalHistory(
                event_id=event.id,
                stage_key=stage_key,
                action="edit",
                notes=str(edits.get("change_reason") or f"Edited {stage_key}"),
                version=old_version,
                snapshot_json=stage.output_json if stage else {},
            )
        )

        # Mark downstream dependent stages as Needs Revision
        for dep_key in DOWNSTREAM_DEPENDENCIES.get(stage_key, []):
            dep = WorkflowStage.query.filter_by(event_id=event.id, stage_key=dep_key).first()
            if dep and dep.status != "Not Started":
                dep.status = "Needs Revision"

        if stage_key in ("event_input", "coordinator"):
            # Update Event & EventRequirement from edits
            for f, caster in (("title", str), ("event_type", str), ("description", str), ("event_time", lambda v: normalize_12h_time(str(v))), ("location", str), ("attendees", int), ("duration_hours", float), ("budget", float), ("currency", lambda v: str(v).upper())):
                if f in edits and edits[f] is not None and str(edits[f]).strip() != "":
                    setattr(event, f, caster(edits[f]))
            if edits.get("event_date"):
                parsed = parse_event_date(str(edits["event_date"]))
                if parsed:
                    event.event_date = parsed
            req = event.requirements or EventRequirement(event_id=event.id)
            if not req.id:
                db.session.add(req)
            for rf in ("preferred_city", "venue_preferences", "food_requirements", "decoration_requirements", "av_requirements", "staff_requirements", "transportation_requirements", "special_instructions", "target_audience"):
                if rf in edits and edits[rf] is not None:
                    setattr(req, rf, str(edits[rf]))
            db.session.commit()
            self.run_stage(event, "coordinator", user_email=user_email)
        elif stage_key == "budget":
            if edits.get("revised_budget") is not None:
                from backend.utils.helpers import MAX_EVENT_BUDGET_INR, MIN_EVENT_BUDGET_INR, currency_multiplier
                new_b = float(edits["revised_budget"])
                mult = currency_multiplier(event.currency) or 1.0
                b_inr = new_b / mult if mult > 0 else new_b
                if b_inr < MIN_EVENT_BUDGET_INR - 0.01 or b_inr > MAX_EVENT_BUDGET_INR + 0.01:
                    raise ValueError("Budget must be between ₹100 and ₹1,00,00,000 (1 Crore).")
                event.budget = new_b
                db.session.commit()
            self.run_stage(event, "budget", user_email=user_email)
        elif stage_key == "schedule":
            if isinstance(edits.get("schedule_items"), list):
                new_sc = EventSchedule(
                    event_id=event.id,
                    version=new_version,
                    schedule_date=event.event_date,
                    items_json=edits["schedule_items"],
                    total_tasks=len(edits["schedule_items"]),
                    summary=f"Edited schedule ({len(edits['schedule_items'])} tasks) in v{new_version}.",
                    mode="user-edited",
                )
                db.session.add(new_sc)
                db.session.commit()
                self._set_stage_status(event.id, "schedule", "Awaiting Approval", output_json={
                    "schedule": new_sc.to_dict(),
                }, version=new_version)
            else:
                self.run_stage(event, "schedule", user_email=user_email)
        else:
            db.session.commit()
            self.run_stage(event, stage_key, user_email=user_email)

        return self.get_workflow_state(event)

    def get_workflow_state(self, event: Event) -> Dict[str, Any]:
        """Return complete persisted workflow state for an event so browser refresh restores everything."""
        stages = self.initialize_workflow_stages(event)
        latest_ver = event.current_version or 1

        venues = VenueRecommendation.query.filter_by(event_id=event.id).order_by(VenueRecommendation.version.desc(), VenueRecommendation.id.asc()).all()
        if venues:
            v_max = venues[0].version
            venues = [v for v in venues if v.version == v_max]
        selected_venue = next((v.to_dict() for v in venues if v.selected), None)

        budget = BudgetPlan.query.filter_by(event_id=event.id).order_by(BudgetPlan.version.desc(), BudgetPlan.id.desc()).first()
        resources = ResourcePlan.query.filter_by(event_id=event.id).order_by(ResourcePlan.version.desc(), ResourcePlan.id.desc()).first()
        schedule = EventSchedule.query.filter_by(event_id=event.id).order_by(EventSchedule.version.desc(), EventSchedule.id.desc()).first()
        proposal = EventPlan.query.filter_by(event_id=event.id).order_by(EventPlan.version.desc(), EventPlan.id.desc()).first()
        approvals = ApprovalHistory.query.filter_by(event_id=event.id).order_by(ApprovalHistory.created_at.desc()).all()
        payments = Payment.query.filter_by(event_id=event.id).order_by(Payment.created_at.desc()).all()
        versions = PlanVersion.query.filter_by(event_id=event.id).order_by(PlanVersion.version_number.desc()).all()

        # Determine active stage
        active_stage = "completed"
        for st in stages:
            if st.status in ("Awaiting Approval", "Needs Revision", "Processing", "Failed"):
                active_stage = st.stage_key
                break
            if st.status == "Not Started":
                active_stage = st.stage_key
                break

        return {
            "event": event.to_dict(),
            "current_version": latest_ver,
            "active_stage": active_stage,
            "stages": [s.to_dict() for s in stages],
            "venues": [v.to_dict() for v in venues],
            "selected_venue": selected_venue,
            "budget": budget.to_dict() if budget else None,
            "resources": resources.to_dict() if resources else None,
            "schedule": schedule.to_dict() if schedule else None,
            "proposal": proposal.to_dict() if proposal else None,
            "approvals": [a.to_dict() for a in approvals],
            "payments": [p.to_dict() for p in payments],
            "versions": [v.to_dict() for v in versions],
        }

    # ------------------------------------------------------------------
    # Legacy Full-Pipeline & Re-Plan (Preserved for existing endpoints & tests)
    # ------------------------------------------------------------------

    def ensure_event_agents_populated(self, event: Event, user_email: Optional[str] = None) -> bool:
        """Auto-run multi-agent planning & scheduling when an event lacks persisted agent outputs."""
        has_budget = BudgetPlan.query.filter_by(event_id=event.id).count() > 0
        has_resources = ResourcePlan.query.filter_by(event_id=event.id).count() > 0
        has_schedule = EventSchedule.query.filter_by(event_id=event.id).count() > 0
        has_execs = AgentExecution.query.filter_by(event_id=event.id).count() > 0
        if has_budget and has_resources and has_schedule and has_execs:
            return False

        has_plan = EventPlan.query.filter_by(event_id=event.id).count() > 0
        agents_to_run = []
        if not has_budget:
            agents_to_run.append("budget")
        if not has_resources:
            agents_to_run.append("resources")
        if not has_schedule:
            agents_to_run.append("schedule")
        if not has_plan or "proposal" not in agents_to_run:
            agents_to_run.append("proposal")

        self._execute_pipeline(
            event=event,
            agents_to_run=agents_to_run,
            change_reason="Automatic Multi-Agent Population for Event",
            changed_fields=[],
            is_replan=False,
            user_email=user_email,
        )
        return True

    def run_full_plan(
        self,
        event: Event,
        user_email: Optional[str] = None,
        extra_requirements: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Execute full multi-agent pipeline for an event, incrementing version if already planned."""
        existing_versions = PlanVersion.query.filter_by(event_id=event.id).count()
        is_rerun = existing_versions > 0
        if is_rerun:
            event.current_version = (event.current_version or 1) + 1
            db.session.commit()
        return self._execute_pipeline(
            event=event,
            agents_to_run=["budget", "resources", "schedule", "proposal"],
            change_reason="Manual Full Multi-Agent Re-Execution" if is_rerun else "Initial Multi-Agent AI Planning Execution",
            changed_fields=[],
            is_replan=is_rerun,
            user_email=user_email,
            extra_requirements=extra_requirements,
        )

    def replan_event(
        self,
        event: Event,
        changed_fields: List[str],
        change_reason: str = "Event requirements updated",
        user_email: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Evaluate impacted agents for changed fields, re-run only affected agents + proposal, and version history."""
        impacted = set()
        for field in changed_fields:
            for ag in self.FIELD_IMPACT_MAP.get(field, ["budget", "resources", "schedule", "proposal"]):
                impacted.add(ag)
        if not impacted:
            impacted = {"budget", "resources", "schedule", "proposal"}
        impacted.add("proposal")

        ordered = [ag for ag in ["budget", "resources", "schedule", "proposal"] if ag in impacted]
        event.current_version = (event.current_version or 1) + 1
        db.session.commit()

        return self._execute_pipeline(
            event=event,
            agents_to_run=ordered,
            change_reason=change_reason,
            changed_fields=changed_fields,
            is_replan=True,
            user_email=user_email,
        )

    def _record_agent_step(
        self,
        event_id: int,
        version: int,
        agent_key: str,
        agent_name: str,
        responsibility: str,
        status: str,
        mode: str = "fallback",
        output_json: Optional[Dict[str, Any]] = None,
        summary: str = "",
        error_message: str = "",
        execution_time_ms: int = 0,
    ) -> AgentExecution:
        record = AgentExecution(
            event_id=event_id,
            agent_key=agent_key,
            agent_name=agent_name,
            responsibility=responsibility,
            status=status,
            mode=mode,
            output_json=output_json or {},
            summary=summary,
            error_message=error_message,
            execution_time_ms=execution_time_ms,
            version=version,
        )
        db.session.add(record)
        db.session.commit()
        return record

    def _load_latest_component(self, event: Event, version_lt: int):
        prev_budget = (
            BudgetPlan.query.filter(BudgetPlan.event_id == event.id, BudgetPlan.version < version_lt)
            .order_by(BudgetPlan.version.desc(), BudgetPlan.id.desc())
            .first()
        )
        prev_resource = (
            ResourcePlan.query.filter(ResourcePlan.event_id == event.id, ResourcePlan.version < version_lt)
            .order_by(ResourcePlan.version.desc(), ResourcePlan.id.desc())
            .first()
        )
        prev_schedule = (
            EventSchedule.query.filter(EventSchedule.event_id == event.id, EventSchedule.version < version_lt)
            .order_by(EventSchedule.version.desc(), EventSchedule.id.desc())
            .first()
        )
        prev_plan = (
            EventPlan.query.filter(EventPlan.event_id == event.id, EventPlan.version < version_lt)
            .order_by(EventPlan.version.desc(), EventPlan.id.desc())
            .first()
        )
        return prev_budget, prev_resource, prev_schedule, prev_plan

    def _execute_pipeline(
        self,
        event: Event,
        agents_to_run: List[str],
        change_reason: str,
        changed_fields: List[str],
        is_replan: bool,
        user_email: Optional[str],
        extra_requirements: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        pipeline_start = time.perf_counter()
        version = event.current_version or 1
        event_data = event.to_dict(include_requirements=False)
        req_data = self._build_req_context(event)
        if extra_requirements:
            req_data.update(extra_requirements)

        prev_version_row = (
            PlanVersion.query.filter_by(event_id=event.id)
            .order_by(PlanVersion.version_number.desc())
            .first()
        )
        prev_budget_row, prev_res_row, prev_sched_row, _ = (
            self._load_latest_component(event, version)
        )

        coord_exec = self._record_agent_step(
            event_id=event.id,
            version=version,
            agent_key=self.agent_key,
            agent_name=self.agent_name,
            responsibility=self.responsibility,
            status="Processing",
            mode="fallback",
            summary=f"Decomposing event '{event.title}' into tasks: {', '.join(agents_to_run)}.",
        )

        results: Dict[str, Any] = {}
        modes_used: List[str] = []

        # Shortlist affordable-first venues aligned with the entered budget
        vn_out, vn_mode, _ = self.venue_agent.run(event_data, req_data)
        modes_used.append(vn_mode)
        VenueRecommendation.query.filter_by(event_id=event.id, version=version).delete()
        saved_venues = []
        for idx, v in enumerate(vn_out.get("venues") or []):
            vr = VenueRecommendation(
                event_id=event.id,
                version=version,
                name=v["name"],
                location=v["location"],
                capacity=v["capacity"],
                facilities_json=v["facilities"],
                estimated_price=v["estimated_price"],
                currency=v["currency"],
                availability_status=v["availability_status"],
                recommendation_reason=v["recommendation_reason"],
                is_demo=v.get("is_demo", True),
                status="Approved" if idx == 0 else "Recommended",
                selected=(idx == 0),
            )
            db.session.add(vr)
            saved_venues.append(vr)
        db.session.commit()
        results["venues"] = vn_out
        selected_venue = (vn_out.get("venues") or [None])[0]

        if "budget" in agents_to_run:
            t0 = time.perf_counter()
            b_out, b_mode, _ = self.budget_agent.run(event_data, req_data, selected_venue=selected_venue)
            modes_used.append(b_mode)
            BudgetPlan.query.filter_by(event_id=event.id, version=version).delete()
            db.session.add(
                BudgetPlan(
                    event_id=event.id,
                    version=version,
                    available_budget=b_out["available_budget"],
                    total_estimated_cost=b_out["total_estimated_cost"],
                    remaining_budget=b_out["remaining_budget"],
                    is_over_budget=b_out["is_over_budget"],
                    overrun_amount=b_out["overrun_amount"],
                    currency=b_out["currency"],
                    categories_json=b_out["categories"],
                    savings_opportunities_json=b_out["savings_opportunities"],
                    optimization_suggestions_json=b_out["optimization_suggestions"],
                    notes=b_out["notes"],
                    mode=b_mode,
                )
            )
            db.session.commit()
            results["budget"] = b_out
            self._record_agent_step(
                event.id, version, self.budget_agent.agent_key, self.budget_agent.agent_name,
                self.budget_agent.responsibility, "Completed", b_mode, b_out, b_out["notes"],
                execution_time_ms=int((time.perf_counter() - t0) * 1000),
            )
        else:
            existing_b = BudgetPlan.query.filter_by(event_id=event.id).order_by(BudgetPlan.version.desc(), BudgetPlan.id.desc()).first()
            results["budget"] = (existing_b or prev_budget_row).to_dict() if (existing_b or prev_budget_row) else self.budget_agent.run(event_data, req_data)[0]
            if AgentExecution.query.filter_by(event_id=event.id, version=version, agent_key="budget").count() == 0:
                self._record_agent_step(
                    event.id, version, self.budget_agent.agent_key, self.budget_agent.agent_name,
                    self.budget_agent.responsibility, "Completed", results["budget"].get("mode", "fallback"),
                    results["budget"], results["budget"].get("notes", "Synced active event budget plan."),
                )

        if "resources" in agents_to_run:
            t0 = time.perf_counter()
            r_out, r_mode, _ = self.resource_agent.run(event_data, req_data)
            modes_used.append(r_mode)
            ResourcePlan.query.filter_by(event_id=event.id, version=version).delete()
            db.session.add(
                ResourcePlan(
                    event_id=event.id,
                    version=version,
                    items_json=r_out["items"],
                    total_items_count=r_out["total_items_count"],
                    summary=r_out["summary"],
                    mode=r_mode,
                )
            )
            db.session.commit()
            results["resources"] = r_out
            self._record_agent_step(
                event.id, version, self.resource_agent.agent_key, self.resource_agent.agent_name,
                self.resource_agent.responsibility, "Completed", r_mode, r_out, r_out["summary"],
                execution_time_ms=int((time.perf_counter() - t0) * 1000),
            )
        else:
            existing_r = ResourcePlan.query.filter_by(event_id=event.id).order_by(ResourcePlan.version.desc(), ResourcePlan.id.desc()).first()
            results["resources"] = (existing_r or prev_res_row).to_dict() if (existing_r or prev_res_row) else self.resource_agent.run(event_data, req_data)[0]

        if "schedule" in agents_to_run:
            t0 = time.perf_counter()
            sc_out, sc_mode, _ = self.schedule_agent.run(event_data, req_data)
            modes_used.append(sc_mode)
            EventSchedule.query.filter_by(event_id=event.id, version=version).delete()
            db.session.add(
                EventSchedule(
                    event_id=event.id,
                    version=version,
                    schedule_date=event.event_date,
                    items_json=sc_out["items"],
                    total_tasks=sc_out["total_tasks"],
                    summary=sc_out["summary"],
                    mode=sc_mode,
                )
            )
            db.session.commit()
            results["schedule"] = sc_out
            self._record_agent_step(
                event.id, version, self.schedule_agent.agent_key, self.schedule_agent.agent_name,
                self.schedule_agent.responsibility, "Completed", sc_mode, sc_out, sc_out["summary"],
                execution_time_ms=int((time.perf_counter() - t0) * 1000),
            )
        else:
            existing_sc = EventSchedule.query.filter_by(event_id=event.id).order_by(EventSchedule.version.desc(), EventSchedule.id.desc()).first()
            results["schedule"] = (existing_sc or prev_sched_row).to_dict() if (existing_sc or prev_sched_row) else self.schedule_agent.run(event_data, req_data)[0]

        t0 = time.perf_counter()
        p_out, p_mode, _ = self.proposal_agent.run(
            event_data,
            req_data,
            results["budget"],
            results["resources"],
            results["schedule"],
            selected_venue=selected_venue,
        )
        modes_used.append(p_mode)
        overall_mode = "ai" if "ai" in modes_used else "fallback"

        EventPlan.query.filter_by(event_id=event.id, version=version).delete()
        plan_model = EventPlan(
            event_id=event.id,
            version=version,
            title=p_out["title"],
            overview=p_out["overview"],
            objectives_json=p_out["objectives"],
            requirements_summary=p_out["requirements_summary"],
            budget_summary_json=p_out["budget_summary"],
            resource_summary_json=p_out["resource_summary"],
            schedule_summary_json=p_out["schedule_summary"],
            ai_recommendations_json=p_out["ai_recommendations"],
            conclusion=p_out["conclusion"],
            proposal_markdown=p_out["proposal_markdown"],
            full_plan_json=results,
            generation_mode=overall_mode,
        )
        db.session.add(plan_model)
        db.session.commit()

        self._record_agent_step(
            event.id, version, self.proposal_agent.agent_key, self.proposal_agent.agent_name,
            self.proposal_agent.responsibility, "Completed", p_mode,
            {"title": p_out["title"], "recommendations_count": len(p_out["ai_recommendations"])},
            f"Generated executive event proposal '{p_out['title']}'.",
            execution_time_ms=int((time.perf_counter() - t0) * 1000),
        )

        PlanVersion.query.filter_by(event_id=event.id, version_number=version).delete()
        comparison = self._build_comparison(prev_version_row, event_data, results, agents_to_run)
        db.session.add(
            PlanVersion(
                event_id=event.id,
                version_number=version,
                change_reason=change_reason,
                changed_fields_json=changed_fields,
                requirements_snapshot_json={"event": event_data, "requirements": req_data},
                plan_snapshot_json={
                    "available_budget": results["budget"].get("available_budget", 0),
                    "total_estimated_cost": results["budget"].get("total_estimated_cost", 0),
                    "is_over_budget": results["budget"].get("is_over_budget", False),
                    "resource_items_count": results["resources"].get("total_items_count", 0),
                    "schedule_tasks_count": results["schedule"].get("total_tasks", 0),
                    "generation_mode": overall_mode,
                },
                comparison_summary_json=comparison,
            )
        )

        event.status = compute_event_status(event.event_date, "planned")
        coord_exec.status = "Completed"
        coord_exec.mode = overall_mode
        coord_exec.execution_time_ms = int((time.perf_counter() - pipeline_start) * 1000)
        coord_exec.output_json = {
            "agents_executed": agents_to_run,
            "version": version,
            "mode": overall_mode,
            "is_replan": is_replan,
        }
        coord_exec.summary = (
            f"Coordinated {len(agents_to_run)} agents (v{version}, mode={overall_mode}) in "
            f"{coord_exec.execution_time_ms}ms."
        )
        db.session.commit()

        # Sync staged workflow statuses for full-pipeline runs too
        self.initialize_workflow_stages(event)
        for sk in ("event_input", "coordinator", "venue", "budget", "schedule", "proposal"):
            self._set_stage_status(event.id, sk, "Approved", version=version)
        self._set_stage_status(event.id, "payment", "Awaiting Approval", version=version)

        notif_title = (
            f"Event Re-Planned (v{version}): {event.title}"
            if is_replan
            else f"AI Event Plan Ready (v{version}): {event.title}"
        )
        notif_msg = (
            f"Coordinator Agent completed v{version} using {overall_mode.upper()} mode. "
            f"Estimated cost: {results['budget'].get('total_estimated_cost')} {event.currency}."
        )
        if results["budget"].get("is_over_budget"):
            notif_msg += " Note: Budget overrun detected; review optimization tips."
        create_notification(
            user_id=event.user_id,
            event_id=event.id,
            title=notif_title,
            message=notif_msg,
            category="replan" if is_replan else "agent",
            user_email=user_email,
            send_email=True,
        )

        return {
            "event": event.to_dict(),
            "version": version,
            "mode": overall_mode,
            "agents_executed": agents_to_run,
            "venues": results.get("venues", {"venues": []}),
            "budget": results["budget"],
            "resources": results["resources"],
            "schedule": results["schedule"],
            "proposal": plan_model.to_dict(),
            "comparison": comparison,
        }

    @staticmethod
    def _build_comparison(
        prev_version: Optional[PlanVersion],
        current_event: Dict[str, Any],
        current_results: Dict[str, Any],
        agents_executed: List[str],
    ) -> Dict[str, Any]:
        if not prev_version:
            return {
                "has_previous": False,
                "previous_version": None,
                "agents_re_executed": agents_executed,
                "summary": "Initial baseline event plan (v1).",
            }

        prev_snap = prev_version.plan_snapshot_json or {}
        prev_event = (prev_version.requirements_snapshot_json or {}).get("event", {})
        curr_cost = float(current_results["budget"].get("total_estimated_cost", 0))
        prev_cost = float(prev_snap.get("total_estimated_cost", 0))
        curr_budget = float(current_results["budget"].get("available_budget", 0))
        prev_budget = float(prev_snap.get("available_budget", 0))

        return {
            "has_previous": True,
            "previous_version": prev_version.version_number,
            "agents_re_executed": agents_executed,
            "previous_estimated_cost": prev_cost,
            "new_estimated_cost": curr_cost,
            "cost_delta": round(curr_cost - prev_cost, 2),
            "previous_available_budget": prev_budget,
            "new_available_budget": curr_budget,
            "budget_delta": round(curr_budget - prev_budget, 2),
            "previous_attendees": prev_event.get("attendees"),
            "new_attendees": current_event.get("attendees"),
            "previous_date": prev_event.get("event_date"),
            "new_date": current_event.get("event_date"),
            "previous_duration": prev_event.get("duration_hours"),
            "new_duration": current_event.get("duration_hours"),
            "previous_tasks_count": prev_snap.get("schedule_tasks_count", 0),
            "new_tasks_count": current_results["schedule"].get("total_tasks", 0),
            "summary": (
                f"Updated from v{prev_version.version_number}: estimated cost changed by "
                f"{round(curr_cost - prev_cost, 2):+,.2f}; re-ran {', '.join(agents_executed)}."
            ),
        }
