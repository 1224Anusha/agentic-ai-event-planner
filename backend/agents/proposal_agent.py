"""Generative AI Proposal Agent: synthesizes all agent outputs into a polished event proposal."""

import json
from typing import Any, Dict, List, Optional, Tuple

from backend.services.ai_service import AIService
from backend.utils.helpers import format_money


class ProposalAgent:
    agent_key = "proposal"
    agent_name = "Generative AI Proposal Agent"
    responsibility = "Synthesize budget, resources, venue, and schedule into an executive event proposal."

    def run(
        self,
        event_data: Dict[str, Any],
        requirements_data: Dict[str, Any],
        budget_data: Dict[str, Any],
        resource_data: Dict[str, Any],
        schedule_data: Dict[str, Any],
        selected_venue: Optional[Dict[str, Any]] = None,
        strict_ai: bool = False,
    ) -> Tuple[Dict[str, Any], str, str]:
        ai = AIService()

        def fallback() -> Dict[str, Any]:
            return self._deterministic_proposal(
                event_data, requirements_data, budget_data, resource_data, schedule_data, selected_venue
            )

        system_prompt = (
            "You are the Generative AI Proposal Agent inside an Agentic AI Event Planner. "
            "Combine all specialized agent outputs into an executive proposal. Return ONLY valid JSON with keys: "
            "title (string), overview (string), objectives (list of strings), requirements_summary (string), "
            "ai_recommendations (list of strings), conclusion (string)."
        )
        user_prompt = json.dumps(
            {
                "event": event_data,
                "requirements": requirements_data,
                "selected_venue": selected_venue or {},
                "budget_summary": {
                    "available_budget": budget_data.get("available_budget"),
                    "total_estimated_cost": budget_data.get("total_estimated_cost"),
                    "is_over_budget": budget_data.get("is_over_budget"),
                    "currency": budget_data.get("currency"),
                },
                "resource_count": resource_data.get("total_items_count"),
                "schedule_tasks": schedule_data.get("total_tasks"),
            }
        )

        raw, mode, provider = ai.generate_structured_json(system_prompt, user_prompt, fallback, strict=strict_ai)
        base = fallback()
        if mode == "ai":
            base["title"] = str(raw.get("title") or base["title"])
            base["overview"] = str(raw.get("overview") or base["overview"])
            if isinstance(raw.get("objectives"), list) and raw["objectives"]:
                base["objectives"] = [str(x) for x in raw["objectives"]]
            base["requirements_summary"] = str(raw.get("requirements_summary") or base["requirements_summary"])
            if isinstance(raw.get("ai_recommendations"), list) and raw["ai_recommendations"]:
                base["ai_recommendations"] = [str(x) for x in raw["ai_recommendations"]]
            base["conclusion"] = str(raw.get("conclusion") or base["conclusion"])
            base["proposal_markdown"] = self._build_markdown(base, event_data, budget_data, resource_data, schedule_data)
            return base, mode, provider

        return base, "fallback", "deterministic-engine"

    def _deterministic_proposal(
        self,
        event_data: Dict[str, Any],
        requirements_data: Dict[str, Any],
        budget_data: Dict[str, Any],
        resource_data: Dict[str, Any],
        schedule_data: Dict[str, Any],
        selected_venue: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        title = f"{event_data.get('title', 'Event')} — Comprehensive AI Event Proposal"
        event_type = event_data.get("event_type", "Event")
        attendees = event_data.get("attendees", 100)
        location = (selected_venue or {}).get("name") or event_data.get("location", "Venue TBD")
        ev_date = event_data.get("event_date", "")
        duration = event_data.get("duration_hours", 6)
        currency = event_data.get("currency", "INR")

        overview = (
            f"This executive event proposal outlines the end-to-end blueprint for '{event_data.get('title')}', "
            f"a {event_type} scheduled for {ev_date} at {location} welcoming approximately {attendees} attendees "
            f"over {duration} hours. {event_data.get('description', '')}"
        )

        objectives = [
            f"Deliver a seamless, high-impact {event_type} experience tailored to {attendees} participants.",
            f"Maintain disciplined financial governance within {format_money(float(budget_data.get('available_budget', 0)), currency)}.",
            "Coordinate end-to-end event operations across catering, AV, staging, decor, and hospitality.",
            "Ensure smooth day-of execution through structured milestone tracking and resource readiness.",
        ]

        services = ", ".join(requirements_data.get("required_services") or ["Full-Service Coordination"])
        req_summary = (
            f"Requested Services: {services}. "
            f"Food: {requirements_data.get('food_requirements') or 'Standard buffet & refreshments'}. "
            f"Decoration: {requirements_data.get('decoration_requirements') or 'Themed stage & ambient decor'}. "
            f"AV & Seating: {requirements_data.get('av_requirements') or 'PA + wireless mics + HD projection'}, "
            f"{requirements_data.get('seating_requirements') or 'Auditorium / banquet seating'}."
        )

        ai_recs: List[str] = list(budget_data.get("optimization_suggestions") or [])
        if budget_data.get("is_over_budget"):
            ai_recs.insert(
                0,
                f"Priority Action: Address the projected overrun of {format_money(float(budget_data.get('overrun_amount', 0)), currency)} "
                "by adjusting catering, decor, or venue tiers.",
            )
        ai_recs.append("Lock in T-14 day operational confirmations and T-1 day AV technical rehearsal to eliminate day-of delays.")

        cat_slug = str(requirements_data.get("category_slug") or "")
        details = requirements_data.get("category_details") or {}
        tier = budget_data.get("budget_tier") or {}
        tailored_recommendations = self._build_tailored_recommendations(event_type, cat_slug, details, requirements_data, tier)

        conclusion = (
            f"By unifying budget analytics, {resource_data.get('total_items_count', 0)} operational resource allocations, "
            f"and a {schedule_data.get('total_tasks', 0)}-step run-of-show, this multi-agent plan provides a production-ready roadmap for execution."
        )

        proposal = {
            "title": title,
            "overview": overview,
            "objectives": objectives,
            "requirements_summary": req_summary,
            "selected_venue": selected_venue or {},
            "staff_responsibilities": [
                {
                    "role": it.get("resource_name", "Staff"),
                    "quantity": it.get("quantity", 1),
                    "responsibility": it.get("purpose", ""),
                }
                for it in (resource_data.get("items") or [])
                if it.get("category") in ("Personnel", "Security & Safety")
            ],
            "tailored_recommendations": tailored_recommendations,
            "budget_summary": {
                "available_budget": budget_data.get("available_budget", 0),
                "total_estimated_cost": budget_data.get("total_estimated_cost", 0),
                "remaining_budget": budget_data.get("remaining_budget", 0),
                "utilization_percent": budget_data.get("utilization_percent", 0),
                "budget_tier": tier,
                "is_over_budget": budget_data.get("is_over_budget", False),
                "overrun_amount": budget_data.get("overrun_amount", 0),
                "currency": currency,
                "categories": budget_data.get("categories", []),
            },
            "resource_summary": {
                "total_items_count": resource_data.get("total_items_count", 0),
                "summary": resource_data.get("summary", ""),
                "top_items": (resource_data.get("items") or [])[:8],
            },
            "schedule_summary": (schedule_data.get("items") or []),
            "ai_recommendations": ai_recs,
            "conclusion": conclusion,
        }
        proposal["proposal_markdown"] = self._build_markdown(
            proposal, event_data, budget_data, resource_data, schedule_data
        )
        return proposal

    @staticmethod
    def _build_markdown(
        proposal: Dict[str, Any],
        event_data: Dict[str, Any],
        budget_data: Dict[str, Any],
        resource_data: Dict[str, Any],
        schedule_data: Dict[str, Any],
    ) -> str:
        currency = event_data.get("currency", "INR")
        lines = [
            f"# {proposal['title']}",
            "",
            "## 1. Event Overview",
            proposal["overview"],
            "",
            "## 2. Strategic Objectives",
            *[f"- {obj}" for obj in proposal["objectives"]],
            "",
            "## 3. Event Requirements",
            proposal["requirements_summary"],
            "",
            "## 4. Selected Venue",
            (
                f"- **{(proposal.get('selected_venue') or {}).get('name', 'Venue Pending')}** "
                f"({(proposal.get('selected_venue') or {}).get('location', event_data.get('location', ''))})"
            ),
            "",
            "## 5. Budget Summary",
            f"- **Available Budget:** {format_money(float(budget_data.get('available_budget', 0)), currency)}",
            f"- **Estimated Expenditure:** {format_money(float(budget_data.get('total_estimated_cost', 0)), currency)}",
            f"- **Remaining / Variance:** {format_money(float(budget_data.get('remaining_budget', 0)), currency)}",
            "",
            "## 6. Key Resources & Staff Responsibilities",
            resource_data.get("summary", ""),
            "",
            "## 7. Event Timeline Highlights",
            *[
                f"- **{item['start_time']} - {item['end_time']}** [{item['phase']}]: {item['title']}"
                for item in (schedule_data.get("items") or [])[:10]
            ],
            "",
            "## 8. AI Recommendations",
            *[f"- {rec}" for rec in proposal["ai_recommendations"]],
            "",
            "## 9. Conclusion",
            proposal["conclusion"],
        ]
        return "\n".join(lines)

    @staticmethod
    def _build_tailored_recommendations(
        event_type: str,
        cat_slug: str,
        details: Dict[str, Any],
        requirements_data: Dict[str, Any],
        tier: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, str]:
        tier = tier or {}
        tkey = tier.get("key", "")
        if tkey in ("basic", "small"):
            return {
                "decorations": requirements_data.get("decoration_requirements") or tier.get("decor_style") or "DIY minimalist decor kit.",
                "catering": requirements_data.get("food_requirements") or tier.get("catering_style") or "Light snacks & refreshments.",
                "equipment": requirements_data.get("av_requirements") or tier.get("equipment_style") or "Portable audio & shared screen.",
            }
        decor = requirements_data.get("decoration_requirements") or details.get("decoration_preferences") or details.get("theme_preferences") or details.get("wedding_theme")
        catering = requirements_data.get("food_requirements") or details.get("catering_preferences") or details.get("food_preferences")
        equipment = requirements_data.get("av_requirements") or details.get("technical_requirements") or details.get("sound_lighting")

        if cat_slug == "college-fests":
            return {
                "decorations": decor or f"Vibrant campus welcome arches, {details.get('number_of_stages') or 1}-stage LED banners, and directional signage.",
                "catering": catering or "High-throughput boxed meals, student snack counters, and participant hospitality zones.",
                "equipment": equipment or "Multi-stage PA arrays, high-speed campus Wi-Fi, projectors, and hackathon power strips.",
            }
        if cat_slug == "corporate-summits":
            return {
                "decorations": decor or f"Clean executive stage backdrop for {details.get('company_name') or 'the summit'}, branded lectern, and wayfinding totems.",
                "catering": catering or "Plated executive lunch, gourmet coffee/tea networking stations, and speaker lounge refreshments.",
                "equipment": equipment or "Dual HD confidence monitors, wireless lapel microphones, hybrid livestream rig, and conference PA.",
            }
        if cat_slug == "weddings":
            return {
                "decorations": decor or f"{details.get('wedding_theme') or 'Luxury floral'} stage arch, cascading fairy lights, and candlelit banquet centerpieces.",
                "catering": catering or "Multi-cuisine live chaat/grill counters, plated VIP family dining, and artisanal dessert bar.",
                "equipment": equipment or f"Warm ambient uplighting, wireless ceremony mics, acoustic DJ rig, and {details.get('photography_videography') or '4K photo/cinema gear'}.",
            }
        if cat_slug == "music-concerts":
            return {
                "decorations": decor or f"{details.get('music_genre') or 'Concert'}-themed LED truss backdrops, crowd barrier branding, and VIP pit lounge.",
                "catering": catering or "Artist green-room rider catering plus high-speed grab-and-go beverage & snack kiosks.",
                "equipment": equipment or "Line-array speakers, dual subwoofers, DMX laser/moving-head lighting rig, and stage floor monitors.",
            }
        if cat_slug == "birthday-galas":
            return {
                "decorations": decor or f"{details.get('theme_preferences') or 'Modern glow'} balloon & floral backdrop, neon signage, and table centerpieces.",
                "catering": catering or f"Celebratory buffet, welcome mocktails, and showcase table for {details.get('cake_requirements') or 'custom tiered cake'}.",
                "equipment": equipment or f"Compact party PA system, warm mood lighting, photo booth rig, and {details.get('entertainment') or 'DJ console'}.",
            }
        if cat_slug == "catering-decor-venues":
            return {
                "decorations": decor or "Coordinated floral table centerpieces, draped entrance arch, and ambient chandelier lighting.",
                "catering": catering or "Chafing buffet islands, dietary-labeled stations (Veg/Non-Veg/Vegan), and uniformed hospitality servers.",
                "equipment": equipment or "Banquet round tables, padded chairs, basic ambient lighting, and background acoustic speaker setup.",
            }
        return {
            "decorations": decor or f"Tailored stage backdrop and welcome signage aligned with {event_type}.",
            "catering": catering or "Balanced buffet service and scheduled tea/coffee hydration breaks.",
            "equipment": equipment or "PA sound system, wireless microphones, HD projection, and stage lighting.",
        }
