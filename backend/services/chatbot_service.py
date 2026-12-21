"""Custom RAG + Live Database + OpenRouter LLM Chatbot Service for Agentic AI Event Planner."""

from __future__ import annotations

import json
import logging
import math
import os
import re
from collections import Counter
from datetime import date
from typing import Any, Dict, List, Optional, Tuple

import requests
from flask import current_app

from backend.models.event import Event
from backend.models.planning import (
    AIPlannerState,
    AgentExecution,
    BudgetPlan,
    EventExpense,
    EventPlan,
    EventSchedule,
    Notification,
    Payment,
    PaymentSetting,
    Report,
    ResourcePlan,
)
from backend.utils.helpers import format_money

logger = logging.getLogger(__name__)

# Stopwords for BM25 tokenization
_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "can", "do", "does", "for",
    "from", "get", "have", "has", "how", "i", "if", "in", "is", "it", "its", "me",
    "my", "of", "on", "or", "our", "please", "so", "that", "the", "their", "them",
    "there", "these", "this", "to", "us", "was", "we", "what", "when", "where",
    "which", "who", "why", "will", "with", "you", "your", "about", "all", "any",
    "want", "need", "tell", "show", "give", "know", "just",
}

# Domain synonym expansion for improved RAG recall
_SYNONYMS: Dict[str, List[str]] = {
    "pay": ["payment", "upi", "qr", "checkout", "receipt", "utr", "screenshot"],
    "payment": ["pay", "upi", "qr", "checkout", "receipt", "utr", "verify"],
    "payments": ["payment", "upi", "qr", "checkout", "receipt", "admin"],
    "upi": ["payment", "qr", "utr", "screenshot", "receipt"],
    "qr": ["payment", "upi", "scan", "receipt"],
    "receipt": ["payment", "pdf", "fully", "paid", "verified"],
    "budget": ["cost", "money", "expense", "expenses", "overrun", "price", "recalibrate"],
    "cost": ["budget", "price", "expense", "estimated"],
    "expense": ["expenses", "budget", "paid", "pending", "tracker", "overrun"],
    "expenses": ["expense", "budget", "paid", "pending", "tracker"],
    "pdf": ["report", "reports", "download", "export", "proposal", "receipt"],
    "report": ["reports", "pdf", "download", "export"],
    "reports": ["report", "pdf", "download", "export"],
    "schedule": ["timeline", "agenda", "tasks", "time", "run", "milestones"],
    "timeline": ["schedule", "tasks", "agenda"],
    "resource": ["resources", "chairs", "tables", "seating", "staff", "av", "equipment"],
    "resources": ["resource", "chairs", "tables", "seating", "staff", "equipment"],
    "catering": ["food", "restaurant", "plates", "combo", "menu", "ai", "planner"],
    "food": ["catering", "restaurant", "plates", "combo", "menu"],
    "decor": ["decoration", "tent", "stage", "floral", "theme"],
    "dj": ["music", "entertainment", "sound", "band"],
    "photo": ["photography", "video", "videography", "cinema"],
    "otp": ["verify", "verification", "email", "sms", "phone", "login", "register"],
    "login": ["signin", "auth", "otp", "password", "register"],
    "password": ["forgot", "reset", "login", "auth"],
    "admin": ["verify", "verification", "approve", "reject", "payments"],
    "vendor": ["vendors", "removed", "ai", "planner", "services"],
    "sponsor": ["sponsors", "sponsorship", "removed"],
    "sponser": ["sponsor", "sponsors", "sponsorship", "removed"],
    "agent": ["agents", "coordinator", "multi", "pipeline", "execute"],
    "agents": ["agent", "coordinator", "pipeline", "execute"],
    "proposal": ["proposals", "executive", "pdf", "version", "replan"],
    "event": ["events", "create", "plan", "wedding", "birthday", "college", "corporate"],
    "events": ["event", "my", "dashboard", "upcoming", "completed"],
    "notification": ["notifications", "alert", "alerts", "unread"],
}

# Canonical Whitelisted Route Catalog for Safe Page Redirects
ROUTE_CATALOG: Dict[str, Dict[str, Any]] = {
    "dashboard": {
        "label": "Open Dashboard",
        "path": "/dashboard",
        "description": "View live KPIs, analytics charts, recent events & notifications",
        "requires_auth": True,
        "supports_event_id": False,
        "keywords": ["dashboard", "overview", "home stats", "kpi", "analytics", "control center"],
    },
    "create_event": {
        "label": "Create New Event",
        "path": "/create-event",
        "description": "Start the smart Yes/No dynamic event requirements builder",
        "requires_auth": True,
        "supports_event_id": False,
        "keywords": ["create event", "new event", "plan an event", "plan new event", "start planning", "requirements builder"],
    },
    "my_events": {
        "label": "Open My Events",
        "path": "/my-events",
        "description": "View, edit, re-plan, or delete your saved events",
        "requires_auth": True,
        "supports_event_id": False,
        "keywords": ["my events", "all events", "saved events", "event list", "edit event", "delete event"],
    },
    "ai_planner": {
        "label": "Open AI Event Planner",
        "path": "/ai-planner",
        "description": "Customize Venue, Catering, Decor, Music, Photography & Live Expense Tracker",
        "requires_auth": True,
        "supports_event_id": True,
        "keywords": ["ai planner", "ai event planner", "customizer", "customize", "catering", "restaurant", "tent house", "decoration", "music", "photography", "expense tracker", "add expense", "log expense"],
    },
    "budget": {
        "label": "Open Budget Overview",
        "path": "/budget",
        "description": "Inspect budget breakdown charts, remaining balance & update budget",
        "requires_auth": True,
        "supports_event_id": True,
        "keywords": ["budget", "cost breakdown", "overrun", "spending", "financial", "recalibrate budget"],
    },
    "agents": {
        "label": "Open AI Agents Monitor",
        "path": "/agents",
        "description": "Monitor or execute the 5-agent AI planning pipeline",
        "requires_auth": True,
        "supports_event_id": True,
        "keywords": ["ai agents", "agents page", "agent monitor", "run agents", "execute agents", "pipeline"],
    },
    "resources": {
        "label": "Open Resource Estimation",
        "path": "/resources",
        "description": "View chairs, tables, catering portions, AV, lighting & staff checklist",
        "requires_auth": True,
        "supports_event_id": True,
        "keywords": ["resources", "resource estimation", "chairs", "tables", "staff", "equipment list", "checklist"],
    },
    "schedule": {
        "label": "Open Event Schedule",
        "path": "/schedule",
        "description": "View and check off pre-event milestones & event-day run-of-show",
        "requires_auth": True,
        "supports_event_id": True,
        "keywords": ["schedule", "timeline", "run of show", "agenda", "milestones", "tasks"],
    },
    "proposals": {
        "label": "Open AI Proposals",
        "path": "/proposals",
        "description": "Preview executive AI proposal & compare plan versions",
        "requires_auth": True,
        "supports_event_id": True,
        "keywords": ["proposal", "proposals", "executive proposal", "version history", "version comparison"],
    },
    "reports": {
        "label": "Open Reports & PDF Downloads",
        "path": "/reports",
        "description": "Generate and download Proposal, Budget, Resource & Complete PDFs",
        "requires_auth": True,
        "supports_event_id": True,
        "keywords": ["reports", "pdf", "download pdf", "export pdf", "report history", "dossier"],
    },
    "payment": {
        "label": "Go to Event Payment",
        "path": "/payment",
        "description": "Scan Dynamic UPI QR, upload payment proof & download verified receipt",
        "requires_auth": True,
        "supports_event_id": True,
        "keywords": ["payment", "payments", "pay", "pay now", "upi", "qr code", "checkout", "receipt", "screenshot", "utr", "billing"],
    },
    "admin_payments": {
        "label": "Open Admin Payment Verification",
        "path": "/admin/payments",
        "description": "Verify or reject submitted UPI payments & update Merchant QR settings",
        "requires_auth": True,
        "requires_admin": True,
        "supports_event_id": False,
        "keywords": ["admin payment", "admin payments", "verify payment", "verify payments", "approve payment", "pending verifications", "qr settings"],
    },
    "notifications": {
        "label": "Open Notifications",
        "path": "/notifications",
        "description": "View all event, report & payment notifications",
        "requires_auth": True,
        "supports_event_id": False,
        "keywords": ["notifications", "alerts", "unread", "messages"],
    },
    "profile": {
        "label": "Open Settings & Profile",
        "path": "/profile",
        "description": "Update profile, contact OTP verification & view auth audit logs",
        "requires_auth": True,
        "supports_event_id": False,
        "keywords": ["profile", "settings", "account", "audit log", "change email", "change phone"],
    },
    "assistant": {
        "label": "Open Full AI Assistant & FAQ Hub",
        "path": "/assistant",
        "description": "Open the full-screen RAG Assistant & searchable Project FAQ Guide",
        "requires_auth": True,
        "supports_event_id": False,
        "keywords": ["faq", "faqs", "faq hub", "assistant page", "help center", "documentation", "knowledge base"],
    },
    "category_college": {
        "label": "Open College Fests Planner",
        "path": "/category/college-fests",
        "description": "Dedicated planner for College Fests, Hackathons & Symposiums",
        "requires_auth": False,
        "supports_event_id": False,
        "keywords": ["college fest", "college fests", "symposium", "hackathon planner"],
    },
    "category_corporate": {
        "label": "Open Corporate Summits Planner",
        "path": "/category/corporate-summits",
        "description": "Dedicated planner for Corporate Summits, Conferences & Seminars",
        "requires_auth": False,
        "supports_event_id": False,
        "keywords": ["corporate summit", "corporate summits", "conference planner", "seminar planner"],
    },
    "category_wedding": {
        "label": "Open Weddings Planner",
        "path": "/category/weddings",
        "description": "Dedicated planner for Weddings & Receptions",
        "requires_auth": False,
        "supports_event_id": False,
        "keywords": ["wedding planner", "weddings page", "plan a wedding"],
    },
    "category_concert": {
        "label": "Open Music Concerts Planner",
        "path": "/category/music-concerts",
        "description": "Dedicated planner for Live Music Concerts",
        "requires_auth": False,
        "supports_event_id": False,
        "keywords": ["music concert", "music concerts", "concert planner"],
    },
    "category_birthday": {
        "label": "Open Birthday Galas Planner",
        "path": "/category/birthday-galas",
        "description": "Dedicated planner for Birthday & Milestone Galas",
        "requires_auth": False,
        "supports_event_id": False,
        "keywords": ["birthday gala", "birthday planner", "birthday party page"],
    },
    "category_services": {
        "label": "Open Catering, Decor & Venues Planner",
        "path": "/category/catering-decor-venues",
        "description": "Focused planner for Catering, Decor & Venue packages",
        "requires_auth": False,
        "supports_event_id": False,
        "keywords": ["catering decor venues", "service package planner"],
    },
    "login": {
        "label": "Go to Login",
        "path": "/login",
        "description": "Sign in to your organizer account",
        "requires_auth": False,
        "supports_event_id": False,
        "keywords": ["login", "sign in", "log in"],
    },
    "register": {
        "label": "Go to Register",
        "path": "/register",
        "description": "Create a new organizer account",
        "requires_auth": False,
        "supports_event_id": False,
        "keywords": ["register", "sign up", "create account"],
    },
    "verify_otp": {
        "label": "Go to Verify OTP",
        "path": "/verify-otp",
        "description": "Verify your email or mobile OTP code",
        "requires_auth": False,
        "supports_event_id": False,
        "keywords": ["verify otp", "otp page", "otp verification"],
    },
    "forgot_password": {
        "label": "Go to Forgot Password",
        "path": "/forgot-password",
        "description": "Reset your account password via OTP",
        "requires_auth": False,
        "supports_event_id": False,
        "keywords": ["forgot password", "reset password"],
    },
}

_DIRECT_REDIRECT_PATTERNS = [
    r"\b(go to|open|redirect(?: me)?(?: to)?|take me(?: to)?|navigate(?: to)?|jump to|launch|visit|bring me to|switch to)\b",
    r"\b(pay now|proceed to payment|make payment|start payment|checkout now)\b",
]


def _tokenize(text: str, expand_synonyms: bool = False) -> List[str]:
    words = re.findall(r"[a-z0-9]+", (text or "").lower())
    tokens = [w for w in words if len(w) > 1 and w not in _STOPWORDS]
    if expand_synonyms:
        extra: List[str] = []
        for t in tokens:
            if t in _SYNONYMS:
                extra.extend(_SYNONYMS[t])
        tokens.extend(extra)
    return tokens


class FAQKnowledgeIndex:
    """In-memory BM25 + heading-aware RAG index over docs/PROJECT_FAQ_KNOWLEDGE_BASE.md."""

    def __init__(self) -> None:
        self._path: str = ""
        self._mtime: float = 0.0
        self.chunks: List[Dict[str, Any]] = []
        self._idf: Dict[str, float] = {}
        self._avg_len: float = 1.0

    def ensure_loaded(self, kb_path: str) -> None:
        if not kb_path or not os.path.isfile(kb_path):
            self.chunks = []
            return
        mtime = os.path.getmtime(kb_path)
        if self._path == kb_path and self._mtime == mtime and self.chunks:
            return
        with open(kb_path, "r", encoding="utf-8") as fh:
            raw_md = fh.read()
        self._parse_and_index(raw_md)
        self._path = kb_path
        self._mtime = mtime

    def _parse_and_index(self, raw_md: str) -> None:
        chunks: List[Dict[str, Any]] = []
        current_section = "General"
        current_title = ""
        current_lines: List[str] = []

        def flush() -> None:
            nonlocal current_title, current_lines
            body = "\n".join(current_lines).strip()
            if current_title and body:
                full_text = f"{current_section} {current_title}\n{body}"
                tokens = _tokenize(full_text, expand_synonyms=False)
                title_tokens = set(_tokenize(f"{current_section} {current_title}", expand_synonyms=False))
                chunks.append(
                    {
                        "id": f"faq-{len(chunks) + 1}",
                        "section": current_section,
                        "title": current_title,
                        "body": body,
                        "tokens": tokens,
                        "tf": Counter(tokens),
                        "title_tokens": title_tokens,
                        "length": max(1, len(tokens)),
                    }
                )
            current_title = ""
            current_lines = []

        for line in raw_md.splitlines():
            s = line.strip()
            if s.startswith("## "):
                flush()
                current_section = s[3:].strip()
            elif s.startswith("### "):
                flush()
                current_title = s[4:].strip()
            elif current_title:
                if s != "---":
                    current_lines.append(line)
        flush()

        # Compute BM25 IDF
        n_docs = max(1, len(chunks))
        df: Counter = Counter()
        total_len = 0
        for ch in chunks:
            total_len += ch["length"]
            for tok in set(ch["tokens"]):
                df[tok] += 1
        self._avg_len = total_len / n_docs if chunks else 1.0
        self._idf = {
            tok: math.log(1.0 + (n_docs - freq + 0.5) / (freq + 0.5))
            for tok, freq in df.items()
        }
        self.chunks = chunks

    def retrieve(self, query: str, top_k: int = 5) -> List[Dict[str, Any]]:
        if not self.chunks or not query.strip():
            return []
        q_raw = query.lower().strip()
        q_base_tokens = _tokenize(query, expand_synonyms=False)
        q_expanded = _tokenize(query, expand_synonyms=True)
        q_counts = Counter(q_expanded)

        k1 = 1.5
        b = 0.75
        scored: List[Tuple[float, Dict[str, Any]]] = []
        for ch in self.chunks:
            score = 0.0
            tf = ch["tf"]
            dl = ch["length"]
            for tok, q_weight in q_counts.items():
                freq = tf.get(tok, 0)
                if freq <= 0:
                    continue
                idf = self._idf.get(tok, 0.5)
                denom = freq + k1 * (1.0 - b + b * (dl / self._avg_len))
                weight = 1.0 if tok in q_base_tokens else 0.45
                score += weight * idf * ((freq * (k1 + 1.0)) / denom)
                if tok in ch["title_tokens"]:
                    score += 0.9 * weight

            # Exact phrase boost in title or body
            title_low = ch["title"].lower()
            body_low = ch["body"].lower()
            if len(q_raw) >= 4 and q_raw in title_low:
                score += 4.0
            elif len(q_raw) >= 4 and q_raw in body_low:
                score += 2.0

            if score > 0.0:
                scored.append((score, ch))

        scored.sort(key=lambda pair: pair[0], reverse=True)
        results: List[Dict[str, Any]] = []
        for sc, ch in scored[:top_k]:
            results.append(
                {
                    "id": ch["id"],
                    "section": ch["section"],
                    "title": ch["title"],
                    "body": ch["body"],
                    "score": round(sc, 3),
                }
            )
        return results

    def list_faqs(self, search: str = "") -> List[Dict[str, Any]]:
        if search.strip():
            hits = self.retrieve(search, top_k=12)
            return [
                {"id": h["id"], "section": h["section"], "title": h["title"], "answer": h["body"], "score": h["score"]}
                for h in hits
            ]
        return [
            {"id": ch["id"], "section": ch["section"], "title": ch["title"], "answer": ch["body"]}
            for ch in self.chunks
        ]


_GLOBAL_FAQ_INDEX = FAQKnowledgeIndex()


def get_faq_index() -> FAQKnowledgeIndex:
    kb_path = current_app.config.get("FAQ_KNOWLEDGE_BASE_PATH", "")
    _GLOBAL_FAQ_INDEX.ensure_loaded(kb_path)
    return _GLOBAL_FAQ_INDEX


def build_live_db_context(user: Any, active_event_id: Optional[int] = None) -> Dict[str, Any]:
    """Query live real-time SQLite database state strictly scoped to the authenticated user."""
    if not user or not getattr(user, "is_authenticated", False):
        return {
            "authenticated": False,
            "summary": "Guest user (not logged in yet). Private event and payment data requires login.",
            "events": [],
            "stats": {},
        }

    today = date.today()
    events = (
        Event.query.filter_by(user_id=user.id)
        .order_by(Event.created_at.desc(), Event.id.desc())
        .all()
    )

    upcoming_count = 0
    completed_count = 0
    total_estimated_budget = 0.0
    total_actual_expenses = 0.0
    total_pending_expenses = 0.0
    event_snapshots: List[Dict[str, Any]] = []

    for ev in events:
        raw_status = str(ev.status or "").strip().lower()
        raw_order = str(ev.order_status or "Unpaid").strip()
        is_paid = raw_order.lower() in ("paid", "fully paid")
        is_done = raw_status == "completed" or is_paid or (ev.event_date is not None and ev.event_date < today)
        if is_done:
            completed_count += 1
        elif ev.event_date and ev.event_date >= today:
            upcoming_count += 1

        budget_row = (
            BudgetPlan.query.filter_by(event_id=ev.id)
            .order_by(BudgetPlan.version.desc(), BudgetPlan.id.desc())
            .first()
        )
        est_cost = float(budget_row.total_estimated_cost) if (budget_row and budget_row.total_estimated_cost is not None) else float(ev.budget or 0.0)
        total_estimated_budget += max(0.0, est_cost)

        expenses = EventExpense.query.filter_by(event_id=ev.id, user_id=user.id).all()
        ev_paid_exp = sum(float(x.amount or 0) for x in expenses if str(x.status or "").lower() == "paid")
        ev_pend_exp = sum(float(x.amount or 0) for x in expenses if str(x.status or "").lower() != "paid")
        total_actual_expenses += ev_paid_exp
        total_pending_expenses += ev_pend_exp

        latest_payment = (
            Payment.query.filter_by(event_id=ev.id, user_id=user.id)
            .order_by(Payment.created_at.desc())
            .first()
        )
        res_row = (
            ResourcePlan.query.filter_by(event_id=ev.id)
            .order_by(ResourcePlan.version.desc(), ResourcePlan.id.desc())
            .first()
        )
        sched_row = (
            EventSchedule.query.filter_by(event_id=ev.id)
            .order_by(EventSchedule.version.desc(), EventSchedule.id.desc())
            .first()
        )
        plan_row = (
            EventPlan.query.filter_by(event_id=ev.id)
            .order_by(EventPlan.version.desc(), EventPlan.id.desc())
            .first()
        )
        planner_state = AIPlannerState.query.filter_by(event_id=ev.id).first()

        selected_services: List[str] = []
        chosen_venue = ""
        if planner_state:
            selected_services = list(planner_state.selected_services or [])
            v_opts = (planner_state.venue_data or {}).get("options") or []
            v_sel_id = (planner_state.venue_data or {}).get("selected_id")
            v_match = next((v for v in v_opts if v.get("id") == v_sel_id), v_opts[0] if v_opts else None)
            if v_match:
                chosen_venue = str(v_match.get("name") or "")

        if len(event_snapshots) < 8 or (active_event_id and ev.id == active_event_id):
            event_snapshots.append(
                {
                    "id": ev.id,
                    "title": ev.title,
                    "event_type": ev.event_type,
                    "event_date": ev.event_date.isoformat() if ev.event_date else "",
                    "event_time": ev.event_time or "09:30 AM",
                    "location": ev.location,
                    "attendees": ev.attendees,
                    "budget": round(float(ev.budget or 0), 2),
                    "currency": ev.currency or "INR",
                    "status": "completed" if is_done else ("upcoming" if (ev.event_date and ev.event_date >= today) else ev.status),
                    "payment_status": "Fully Paid" if is_paid else raw_order,
                    "current_version": ev.current_version or 1,
                    "estimated_cost": round(est_cost, 2),
                    "remaining_budget": round(float(budget_row.remaining_budget), 2) if budget_row else round(max(0.0, float(ev.budget or 0) - est_cost), 2),
                    "is_over_budget": bool(budget_row.is_over_budget) if budget_row else False,
                    "actual_paid_expenses": round(ev_paid_exp, 2),
                    "pending_expenses": round(ev_pend_exp, 2),
                    "expense_count": len(expenses),
                    "resource_items_count": int(res_row.total_items_count or 0) if res_row else 0,
                    "schedule_tasks_count": int(sched_row.total_tasks or 0) if sched_row else 0,
                    "planning_completed": bool(budget_row and plan_row),
                    "selected_services": selected_services,
                    "chosen_venue": chosen_venue,
                    "latest_payment": {
                        "status": latest_payment.status,
                        "amount": round(float(latest_payment.amount or 0), 2),
                        "transaction_ref": latest_payment.transaction_ref,
                        "upi_transaction_id": latest_payment.upi_transaction_id or "",
                        "rejection_reason": latest_payment.rejection_reason or "",
                    } if latest_payment else None,
                }
            )

    unread_notifs = Notification.query.filter_by(user_id=user.id, is_read=False).count()
    reports_count = Report.query.filter_by(user_id=user.id).count()
    agent_runs_count = (
        AgentExecution.query.filter(
            AgentExecution.event_id.in_([e.id for e in events]),
            ~AgentExecution.agent_key.in_(["vendors", "sponsors"]),
        ).count()
        if events
        else 0
    )

    setting = PaymentSetting.query.order_by(PaymentSetting.id.desc()).first()
    env_upi = str(current_app.config.get("MERCHANT_UPI_ID", "") or "").strip()
    active_upi = (setting.upi_id if (setting and setting.upi_id) else env_upi).strip()

    ctx: Dict[str, Any] = {
        "authenticated": True,
        "user": {
            "full_name": user.full_name,
            "email": user.email,
            "is_verified": bool(getattr(user, "is_verified", False)),
            "is_admin": bool(getattr(user, "is_admin", False)),
        },
        "stats": {
            "total_events": len(events),
            "upcoming_events": upcoming_count,
            "completed_events": completed_count,
            "total_estimated_budget": round(total_estimated_budget, 2),
            "total_actual_expenses": round(total_actual_expenses, 2),
            "total_pending_expenses": round(total_pending_expenses, 2),
            "unread_notifications": unread_notifs,
            "reports_count": reports_count,
            "agent_runs_count": agent_runs_count,
        },
        "payment_config": {
            "upi_configured": bool(active_upi),
            "merchant_upi_id": active_upi,
            "payment_mode": "100% Full Payment via Dynamic UPI QR + Screenshot Verification",
        },
        "events": event_snapshots,
        "active_event_id": active_event_id or (event_snapshots[0]["id"] if event_snapshots else None),
    }

    if getattr(user, "is_admin", False):
        all_pays = Payment.query.all()
        ctx["admin_payments"] = {
            "awaiting_verification": sum(1 for p in all_pays if p.status == "Awaiting Verification"),
            "fully_paid": sum(1 for p in all_pays if p.status in ("Fully Paid", "Paid", "Verified")),
            "rejected": sum(1 for p in all_pays if p.status == "Rejected"),
        }

    return ctx


def _match_target_event(message: str, db_ctx: Dict[str, Any], active_event_id: Optional[int]) -> Optional[Dict[str, Any]]:
    """Find the specific event referenced by the user's message, or fall back to active/latest event."""
    events = db_ctx.get("events") or []
    if not events:
        return None
    msg_low = (message or "").lower()

    # Exact or substring title match first
    for ev in events:
        title = str(ev.get("title") or "").strip().lower()
        if title and len(title) >= 3 and title in msg_low:
            return ev

    # Event type or token overlap match
    best_ev = None
    best_score = 0
    msg_tokens = set(_tokenize(message, expand_synonyms=False))
    for ev in events:
        ev_tokens = set(_tokenize(f"{ev.get('title', '')} {ev.get('event_type', '')} {ev.get('location', '')}", expand_synonyms=False))
        overlap = len(msg_tokens & ev_tokens)
        if overlap > best_score:
            best_score = overlap
            best_ev = ev
    if best_ev and best_score >= 1:
        return best_ev

    if active_event_id:
        match = next((e for e in events if e.get("id") == active_event_id), None)
        if match:
            return match
    return events[0]


def _build_route_url(route_key: str, target_event: Optional[Dict[str, Any]]) -> str:
    meta = ROUTE_CATALOG[route_key]
    url = meta["path"]
    if meta.get("supports_event_id") and target_event and target_event.get("id"):
        url = f"{url}?event_id={target_event['id']}"
    return url


def _is_direct_redirect_request(message: str) -> bool:
    low = (message or "").lower()
    return any(re.search(pat, low) for pat in _DIRECT_REDIRECT_PATTERNS)


def resolve_navigation_actions(
    message: str,
    db_ctx: Dict[str, Any],
    active_event_id: Optional[int] = None,
    llm_route_key: Optional[str] = None,
    llm_auto_redirect: Optional[bool] = None,
) -> Tuple[List[Dict[str, Any]], bool, Optional[str]]:
    """Determine safe clickable navigation actions and whether to auto-redirect."""
    msg_low = (message or "").lower().strip()
    is_auth = bool(db_ctx.get("authenticated"))
    is_admin = bool((db_ctx.get("user") or {}).get("is_admin"))
    target_ev = _match_target_event(message, db_ctx, active_event_id)

    scored_keys: List[Tuple[float, str]] = []
    for key, meta in ROUTE_CATALOG.items():
        if meta.get("requires_admin") and not is_admin:
            continue
        if meta.get("requires_auth") and not is_auth:
            continue
        score = 0.0
        for kw in meta.get("keywords", []):
            if kw in msg_low:
                score += 3.0 if len(kw.split()) > 1 else 1.8
        if score > 0:
            scored_keys.append((score, key))

    # Handle unauthenticated users asking for protected routes -> offer Login / Register
    if not is_auth and not scored_keys:
        if any(w in msg_low for w in ("payment", "dashboard", "budget", "event", "report", "schedule")):
            scored_keys.append((2.0, "login"))
            scored_keys.append((1.0, "register"))

    # If user mentions vendor/sponsor, guide them to AI Event Planner
    if is_auth and any(w in msg_low for w in ("vendor", "sponsor", "sponser")):
        if not any(k == "ai_planner" for _, k in scored_keys):
            scored_keys.append((1.5, "ai_planner"))

    # Incorporate validated LLM route suggestion
    if llm_route_key and llm_route_key in ROUTE_CATALOG:
        meta = ROUTE_CATALOG[llm_route_key]
        allowed = (not meta.get("requires_auth") or is_auth) and (not meta.get("requires_admin") or is_admin)
        if allowed:
            scored_keys.append((4.0, llm_route_key))

    scored_keys.sort(key=lambda x: x[0], reverse=True)
    unique_keys: List[str] = []
    for _, k in scored_keys:
        if k not in unique_keys:
            unique_keys.append(k)

    actions: List[Dict[str, Any]] = []
    for k in unique_keys[:3]:
        meta = ROUTE_CATALOG[k]
        url = _build_route_url(k, target_ev)
        label = meta["label"]
        if meta.get("supports_event_id") and target_ev and target_ev.get("title"):
            short_title = target_ev["title"][:26] + ("…" if len(target_ev["title"]) > 26 else "")
            label = f"{meta['label']} ({short_title})"
        actions.append(
            {
                "route_key": k,
                "label": label,
                "url": url,
                "description": meta["description"],
            }
        )

    direct_intent = _is_direct_redirect_request(message)
    should_redirect = bool(actions) and (direct_intent or bool(llm_auto_redirect))
    redirect_url = actions[0]["url"] if should_redirect else None
    return actions, should_redirect, redirect_url


def _format_live_db_answer_snippet(message: str, db_ctx: Dict[str, Any], target_ev: Optional[Dict[str, Any]]) -> str:
    """Build a crisp, factual summary from live DB records when user asks about their own data."""
    if not db_ctx.get("authenticated"):
        return ""
    msg_low = (message or "").lower()
    stats = db_ctx.get("stats") or {}
    events = db_ctx.get("events") or []
    user_name = (db_ctx.get("user") or {}).get("full_name") or "Organizer"

    lines: List[str] = []

    # Admin pending payment summary
    if (db_ctx.get("user") or {}).get("is_admin") and any(w in msg_low for w in ("admin", "verify", "pending payment", "awaiting")):
        ap = db_ctx.get("admin_payments") or {}
        lines.append(
            f"**Live Admin Payment Queue:** {ap.get('awaiting_verification', 0)} awaiting verification, "
            f"{ap.get('fully_paid', 0)} fully paid, {ap.get('rejected', 0)} rejected."
        )

    # Specific event or general status query
    asks_personal_data = any(
        w in msg_low
        for w in (
            "my event", "my events", "my budget", "my payment", "my expense", "my schedule",
            "status", "how many", "latest", "recent", "total", "remaining", "paid", "unpaid",
            "receipt", "notification", "unread", "report", "how much", "balance",
        )
    ) or (target_ev and str(target_ev.get("title", "")).lower() in msg_low)

    if not asks_personal_data:
        return "\n".join(lines)

    if not events:
        lines.append(
            f"Hi {user_name}, you don't have any events saved in the database yet (0 events). "
            "You can create your first event anytime using **Create New Event** (`/create-event`) or the **AI Event Planner** (`/ai-planner`)."
        )
        return "\n".join(lines)

    if any(w in msg_low for w in ("my events", "all events", "how many", "recent", "latest", "dashboard", "summary")):
        lines.append(
            f"**Your Live Account Summary ({user_name}):** {stats.get('total_events', 0)} total event(s) "
            f"({stats.get('upcoming_events', 0)} upcoming, {stats.get('completed_events', 0)} completed), "
            f"total estimated budget {format_money(stats.get('total_estimated_budget', 0), 'INR')}, "
            f"{stats.get('unread_notifications', 0)} unread notification(s)."
        )
        for ev in events[:4]:
            cur = ev.get("currency", "INR")
            lines.append(
                f"- **{ev['title']}** ({ev['event_type']} • {ev['event_date']} at {ev['location']}) — "
                f"Budget: {format_money(ev['budget'], cur)} | Est.: {format_money(ev['estimated_cost'], cur)} | "
                f"Payment: **{ev['payment_status']}**"
            )
    elif target_ev:
        cur = target_ev.get("currency", "INR")
        pay_info = target_ev.get("latest_payment")
        pay_detail = target_ev["payment_status"]
        if pay_info:
            pay_detail += f" (Ref: `{pay_info['transaction_ref']}`, Amount: {format_money(pay_info['amount'], cur)})"
            if pay_info.get("rejection_reason"):
                pay_detail += f" — Reason: {pay_info['rejection_reason']}"
        lines.append(
            f"**Live Data for '{target_ev['title']}'** ({target_ev['event_type']} • {target_ev['event_date']} • {target_ev['location']} • {target_ev['attendees']} guests):"
        )
        lines.append(
            f"- **Budget:** {format_money(target_ev['budget'], cur)} | **Estimated Cost:** {format_money(target_ev['estimated_cost'], cur)} | **Remaining:** {format_money(target_ev['remaining_budget'], cur)}"
        )
        if target_ev.get("expense_count", 0) > 0:
            lines.append(
                f"- **Recorded Expenses ({target_ev['expense_count']}):** Paid {format_money(target_ev['actual_paid_expenses'], cur)} • Pending {format_money(target_ev['pending_expenses'], cur)}"
            )
        lines.append(f"- **Payment Status:** {pay_detail}")
        if target_ev.get("chosen_venue"):
            lines.append(f"- **Selected Venue:** {target_ev['chosen_venue']}")
        lines.append(
            f"- **Plan Progress:** {target_ev.get('resource_items_count', 0)} resource items • {target_ev.get('schedule_tasks_count', 0)} schedule tasks • v{target_ev.get('current_version', 1)}"
        )

    return "\n".join(lines)


def _call_openrouter_llm(
    message: str,
    retrieved_chunks: List[Dict[str, Any]],
    db_ctx: Dict[str, Any],
    current_page: str,
    history: List[Dict[str, str]],
) -> Optional[Tuple[Dict[str, Any], str]]:
    """Call OpenRouter LLM with RAG FAQ chunks + live DB context and parse structured JSON."""
    api_key = str(current_app.config.get("OPENROUTER_API_KEY", "") or "").strip()
    if not api_key:
        return None

    base_url = str(current_app.config.get("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1") or "https://openrouter.ai/api/v1").rstrip("/")
    primary_model = str(current_app.config.get("OPENROUTER_MODEL", "openai/gpt-4o-mini") or "openai/gpt-4o-mini").strip()

    models_to_try = [primary_model]
    for fallback_m in ("google/gemini-2.0-flash-001", "openai/gpt-4o-mini", "meta-llama/llama-3.3-70b-instruct"):
        if fallback_m not in models_to_try:
            models_to_try.append(fallback_m)

    allowed_routes = []
    is_auth = bool(db_ctx.get("authenticated"))
    is_admin = bool((db_ctx.get("user") or {}).get("is_admin"))
    for k, meta in ROUTE_CATALOG.items():
        if meta.get("requires_admin") and not is_admin:
            continue
        if meta.get("requires_auth") and not is_auth:
            continue
        allowed_routes.append({"key": k, "path": meta["path"], "description": meta["description"]})

    faq_context = "\n\n".join(
        f"[{c['section']} — {c['title']}]\n{c['body']}" for c in retrieved_chunks
    ) or "No matching FAQ section retrieved."

    system_prompt = (
        "You are the official Agentic AI Event Planner RAG Assistant.\n"
        "Your job is to clear all user doubts about this project, answer questions using the LATEST live database "
        "snapshot provided below, and redirect users to the exact relevant page when requested.\n\n"
        "STRICT RULES:\n"
        "1. Always ground answers strictly in the RETRIEVED FAQ KNOWLEDGE BASE and LIVE DATABASE CONTEXT provided. Never invent events, amounts, UPI IDs, or features.\n"
        "2. Vendor Discovery (/vendors) and Sponsor Matching (/sponsors) were COMPLETELY REMOVED from this project. Never suggest or redirect to them; guide users to /ai-planner for 5-service customization instead.\n"
        "3. Use INR (₹) or the event's exact currency and exact live numbers from LIVE DATABASE CONTEXT.\n"
        "4. Keep answers clear, structured, helpful, and concise (markdown bullets allowed).\n"
        "5. If the user explicitly asks to open, go to, navigate, pay, or redirect to a page, set auto_redirect=true and pick the matching redirect_route_key from ALLOWED_ROUTES.\n"
        "6. If the user is just asking a question (e.g., 'how does payment work?'), set auto_redirect=false and still pick the most helpful redirect_route_key so a clickable button is shown.\n"
        "7. Return ONLY valid JSON with keys:\n"
        '   {"answer": string, "redirect_route_key": string|null, "auto_redirect": boolean, "follow_ups": [string, ...]}'
    )

    context_block = (
        f"CURRENT_PAGE: {current_page or '/'}\n\n"
        f"LIVE_DATABASE_CONTEXT:\n{json.dumps(db_ctx, ensure_ascii=False)}\n\n"
        f"RETRIEVED_FAQ_KNOWLEDGE_BASE:\n{faq_context}\n\n"
        f"ALLOWED_ROUTES:\n{json.dumps(allowed_routes, ensure_ascii=False)}"
    )

    messages: List[Dict[str, str]] = [{"role": "system", "content": system_prompt}, {"role": "system", "content": context_block}]
    for turn in (history or [])[-6:]:
        role = "assistant" if turn.get("role") == "assistant" else "user"
        content = str(turn.get("content") or "").strip()
        if content:
            messages.append({"role": role, "content": content[:1200]})
    messages.append({"role": "user", "content": message})

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "HTTP-Referer": "http://localhost:5000",
        "X-Title": "Agentic AI Event Planner RAG Assistant",
    }

    for model_name in models_to_try:
        try:
            resp = requests.post(
                f"{base_url}/chat/completions",
                headers=headers,
                json={
                    "model": model_name,
                    "messages": messages,
                    "temperature": 0.2,
                    "max_tokens": 750,
                    "response_format": {"type": "json_object"},
                },
                timeout=22,
            )
            if resp.status_code != 200:
                logger.warning("OpenRouter (%s) returned HTTP %s: %s", model_name, resp.status_code, resp.text[:200])
                continue
            data = resp.json()
            raw_content = (((data.get("choices") or [{}])[0].get("message") or {}).get("content") or "").strip()
            if not raw_content:
                continue
            cleaned = re.sub(r"^```(?:json)?\s*", "", raw_content)
            cleaned = re.sub(r"\s*```$", "", cleaned)
            try:
                parsed = json.loads(cleaned)
            except json.JSONDecodeError:
                m = re.search(r"\{.*\}", cleaned, re.DOTALL)
                parsed = json.loads(m.group(0)) if m else {"answer": raw_content}
            if isinstance(parsed, dict) and parsed.get("answer"):
                return parsed, model_name
        except Exception as exc:
            logger.warning("OpenRouter (%s) request failed: %s", model_name, exc)
            continue

    return None


def _build_fallback_answer(
    message: str,
    retrieved_chunks: List[Dict[str, Any]],
    db_ctx: Dict[str, Any],
    actions: List[Dict[str, Any]],
    auto_redirect: bool,
    target_ev: Optional[Dict[str, Any]],
) -> Tuple[str, List[str]]:
    """Synthesize a clean grounded answer from live DB + retrieved FAQ chunks when offline/fallback."""
    parts: List[str] = []
    db_snippet = _format_live_db_answer_snippet(message, db_ctx, target_ev)
    if db_snippet:
        parts.append(db_snippet)

    if auto_redirect and actions:
        top = actions[0]
        parts.append(f"Redirecting you to **{top['label']}** (`{top['url']}`) — {top['description']}.")

    if retrieved_chunks:
        top_chunk = retrieved_chunks[0]
        # Avoid dumping huge FAQ text if user just said "open payment page" and we already gave DB + redirect
        if not (auto_redirect and db_snippet):
            parts.append(f"**{top_chunk['title']}**\n{top_chunk['body']}")
            if len(retrieved_chunks) > 1 and not db_snippet and retrieved_chunks[1]["score"] >= top_chunk["score"] * 0.6:
                second = retrieved_chunks[1]
                parts.append(f"**Related — {second['title']}**\n{second['body']}")

    if not parts:
        parts.append(
            "I'm your **Agentic AI Event Planner Assistant** backed by the live project database and full FAQ knowledge base. "
            "Ask me about your events, budgets, expenses, UPI QR payments, PDF reports, AI agents, OTP verification, or ask me to redirect you to any page!"
        )

    follow_ups = [
        "Show my latest events and payment status",
        "Take me to the Payment page",
        "How do I download PDF reports?",
    ]
    if not db_ctx.get("authenticated"):
        follow_ups = [
            "How do I register and verify OTP?",
            "How does UPI QR payment work?",
            "Take me to the Login page",
        ]
    elif actions and actions[0]["route_key"] == "payment":
        follow_ups = [
            "How does Admin Payment Verification work?",
            "How do I download my Payment Receipt PDF?",
            "Open Budget Overview",
        ]
    elif actions and actions[0]["route_key"] == "budget":
        follow_ups = [
            "What is the difference between estimated budget and real expenses?",
            "Open AI Event Planner to add an expense",
            "Take me to Payment page",
        ]

    return "\n\n".join(parts), follow_ups


def answer_user_query(
    message: str,
    user: Any = None,
    current_page: str = "/",
    active_event_id: Optional[int] = None,
    history: Optional[List[Dict[str, str]]] = None,
) -> Dict[str, Any]:
    """Main RAG + Live DB + OpenRouter LLM entrypoint for the chatbot."""
    clean_msg = (message or "").strip()
    if not clean_msg:
        return {
            "answer": "Please type a question or tell me which page you'd like to open.",
            "mode": "rag-fallback",
            "provider": "local-rag",
            "model": "bm25-rag-v1",
            "sources": [],
            "actions": [],
            "auto_redirect": False,
            "redirect_url": None,
            "follow_ups": ["Show my latest events", "How does UPI payment work?", "Open Dashboard"],
        }

    # 1. Retrieve top FAQ chunks from docs/PROJECT_FAQ_KNOWLEDGE_BASE.md
    faq_index = get_faq_index()
    retrieved = faq_index.retrieve(clean_msg, top_k=5)

    # 2. Fetch live DB snapshot strictly scoped to authenticated user
    db_ctx = build_live_db_context(user, active_event_id=active_event_id)
    target_ev = _match_target_event(clean_msg, db_ctx, active_event_id)

    # 3. Attempt OpenRouter LLM synthesis grounded in RAG + Live DB
    llm_resp = _call_openrouter_llm(
        message=clean_msg,
        retrieved_chunks=retrieved,
        db_ctx=db_ctx,
        current_page=current_page,
        history=history or [],
    )

    if llm_resp:
        parsed, used_model = llm_resp
        llm_route = parsed.get("redirect_route_key")
        llm_auto = parsed.get("auto_redirect")
        actions, auto_redirect, redirect_url = resolve_navigation_actions(
            clean_msg,
            db_ctx,
            active_event_id=active_event_id,
            llm_route_key=str(llm_route) if llm_route else None,
            llm_auto_redirect=bool(llm_auto) if llm_auto is not None else None,
        )
        answer_text = str(parsed.get("answer") or "").strip()
        follow_ups = [str(f).strip() for f in (parsed.get("follow_ups") or []) if str(f).strip()][:3]
        mode = "rag-llm"
        provider = "openrouter"
        model = used_model
    else:
        actions, auto_redirect, redirect_url = resolve_navigation_actions(
            clean_msg,
            db_ctx,
            active_event_id=active_event_id,
        )
        answer_text, follow_ups = _build_fallback_answer(
            clean_msg,
            retrieved,
            db_ctx,
            actions,
            auto_redirect,
            target_ev,
        )
        mode = "rag-fallback"
        provider = "local-rag"
        model = "bm25-rag-v1"

    sources = [
        {"id": r["id"], "section": r["section"], "title": r["title"], "score": r["score"]}
        for r in retrieved[:3]
    ]
    if db_ctx.get("authenticated"):
        sources.append(
            {
                "id": "live-db",
                "section": "Live Database",
                "title": f"Real-Time SQLite Data ({db_ctx['stats'].get('total_events', 0)} event(s) synced)",
                "score": 10.0,
            }
        )

    return {
        "answer": answer_text,
        "mode": mode,
        "provider": provider,
        "model": model,
        "sources": sources,
        "actions": actions,
        "auto_redirect": auto_redirect,
        "redirect_url": redirect_url,
        "follow_ups": follow_ups,
        "db_connected": True,
        "authenticated": bool(db_ctx.get("authenticated")),
        "events_count": int((db_ctx.get("stats") or {}).get("total_events", 0)),
    }
