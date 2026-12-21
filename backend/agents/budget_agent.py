"""Budget Agent: estimates category-wise event costs, detects overruns, and optimizes spending."""

import json
from typing import Any, Dict, List, Optional, Tuple

from backend.services.ai_service import AIService
from backend.utils.helpers import classify_budget_tier, currency_multiplier, format_money


class BudgetAgent:
    agent_key = "budget"
    agent_name = "Budget Agent"
    responsibility = "Analyze available budget, estimate category costs, flag overruns, and suggest savings."

    # Base per-event / per-attendee benchmarks in INR
    EVENT_TYPE_MULTIPLIER = {
        "Wedding": 1.6,
        "Music Concert": 1.45,
        "Conference": 1.25,
        "Corporate Event": 1.25,
        "Corporate Meeting": 1.2,
        "College Fest": 0.85,
        "Technical Fest": 0.9,
        "Technical Symposium": 0.9,
        "Hackathon": 0.85,
        "Workshop": 0.75,
        "Seminar": 0.8,
        "Birthday": 0.95,
        "Charity Event": 0.85,
        "Other": 1.0,
    }

    def run(
        self,
        event_data: Dict[str, Any],
        requirements_data: Dict[str, Any],
        selected_venue: Optional[Dict[str, Any]] = None,
        strict_ai: bool = False,
    ) -> Tuple[Dict[str, Any], str, str]:
        ai = AIService()

        # Always compute deterministic financial baseline from actual venue approvals
        deterministic = self._deterministic_estimate(
            event_data, requirements_data, selected_venue=selected_venue
        )

        def fallback() -> Dict[str, Any]:
            return deterministic

        system_prompt = (
            "You are the Budget Planning Agent inside an Agentic AI Event Planner. "
            "Provide budget optimization insights and savings recommendations based on the deterministic cost table. "
            "Return ONLY valid JSON with keys: savings_opportunities (list of strings), "
            "optimization_suggestions (list of strings), notes (string)."
        )
        user_prompt = json.dumps(
            {
                "event": event_data,
                "requirements": requirements_data,
                "computed_budget": deterministic,
            }
        )

        raw_result, mode, provider = ai.generate_structured_json(system_prompt, user_prompt, fallback, strict=strict_ai)
        if mode == "ai":
            if isinstance(raw_result.get("savings_opportunities"), list) and raw_result["savings_opportunities"]:
                deterministic["savings_opportunities"] = [str(x) for x in raw_result["savings_opportunities"]]
            if isinstance(raw_result.get("optimization_suggestions"), list) and raw_result["optimization_suggestions"]:
                deterministic["optimization_suggestions"] = [str(x) for x in raw_result["optimization_suggestions"]]
            return deterministic, mode, provider
        return deterministic, mode, provider

    def _deterministic_estimate(
        self,
        event_data: Dict[str, Any],
        requirements_data: Dict[str, Any],
        selected_venue: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        available_budget = max(100.0, float(event_data.get("budget", 100000)))
        attendees = max(1, int(event_data.get("attendees", 100)))
        duration = max(1.0, float(event_data.get("duration_hours", 4.0)))
        currency = str(event_data.get("currency", "INR")).upper()
        event_type = str(event_data.get("event_type", "Conference"))
        services = [s.lower() for s in (requirements_data.get("required_services") or [])]

        mult = currency_multiplier(currency)
        tier = classify_budget_tier(available_budget, currency)
        type_factor = self.EVENT_TYPE_MULTIPLIER.get(event_type, 1.0)
        dur_factor = max(0.75, min(2.5, duration / 6.0))
        cat_slug = str(requirements_data.get("category_slug") or "")
        details = requirements_data.get("category_details") or {}

        # Dynamic baseline benchmarks across all 8 categories
        if cat_slug == "catering-decor-venues":
            svc_choice = str(details.get("service_type") or "Full Package").lower()
            need_venue = "venue" in svc_choice or "full" in svc_choice
            need_cater = "catering" in svc_choice or "full" in svc_choice
            need_decor = "decor" in svc_choice or "full" in svc_choice
            venue_cost = round((38000 + attendees * 150 * dur_factor) * mult, 2) if need_venue else 0.0
            catering_cost = round(attendees * 520 * max(1.0, duration / 5.0) * mult, 2) if need_cater else 0.0
            decoration_cost = round((26000 + attendees * 55) * mult, 2) if need_decor else 0.0
            photo_cost = round((12000 + attendees * 25) * mult, 2)
            equipment_cost = round((12000 + attendees * 18) * mult, 2)
        else:
            need_venue = True
            venue_cost = round((35000 + attendees * 140 * dur_factor) * type_factor * mult, 2)
            catering_per_head = 320 if event_type in ("College Fest", "Workshop", "Seminar") else 520
            if "catering" in services or requirements_data.get("food_requirements"):
                catering_cost = round(attendees * catering_per_head * max(1.0, duration / 5.0) * mult, 2)
            else:
                catering_cost = round(attendees * 150 * mult, 2)

            deco_base = 24000 if event_type in ("Wedding", "Music Concert", "College Fest") else 14000
            if "decoration" in services or requirements_data.get("decoration_requirements"):
                decoration_cost = round((deco_base + attendees * 45) * type_factor * mult, 2)
            else:
                decoration_cost = round(8000 * mult, 2)

            photo_base = 22000 if event_type in ("Wedding", "Music Concert", "College Fest") else 12000
            photo_cost = round((photo_base + duration * 1200) * type_factor * mult, 2)

            stages = max(1, int(details.get("number_of_stages") or 1))
            stage_premium = (stages - 1) * 14000 * mult
            equipment_cost = round((18000 + duration * 2200 + attendees * 25) * type_factor * mult + stage_premium, 2)

        if cat_slug == "birthday-galas" and details.get("cake_requirements"):
            catering_cost = round(catering_cost + (4500 + attendees * 35) * mult, 2)
        if cat_slug == "college-fests" and details.get("accommodation_requirements"):
            catering_cost = round(catering_cost + attendees * 90 * mult, 2)
        if cat_slug == "weddings" and details.get("photography_videography"):
            photo_cost = round(photo_cost + 28000 * mult, 2)

        staff_count = max(2 if tier["key"] in ("basic", "small") else 4, int(attendees / 25) + 2)
        if cat_slug == "music-concerts":
            staff_count += max(4, int(attendees / 60))
        staff_cost = round(staff_count * (1200 + duration * 220) * mult, 2)

        if "transportation" in services or requirements_data.get("transportation_requirements"):
            transport_cost = round((12000 + attendees * 35) * mult, 2)
        else:
            transport_cost = round(6000 * mult, 2)

        if selected_venue and float(selected_venue.get("estimated_price", 0) or 0) > 0 and need_venue:
            venue_cost = round(float(selected_venue["estimated_price"]), 2)

        base_sub = venue_cost + decoration_cost + catering_cost + photo_cost + equipment_cost + staff_cost + transport_cost
        other_cost = round(max(base_sub * 0.07, 1.0), 2)

        raw_categories = [
            ("Venue", venue_cost, f"Selected venue ({selected_venue['name']})" if selected_venue else f"Space allocation for {attendees} attendees over {duration} hrs ({tier['label']})."),
            ("Decoration", decoration_cost, requirements_data.get("decoration_requirements") or tier["decor_style"]),
            ("Catering", catering_cost, requirements_data.get("food_requirements") or tier["catering_style"]),
            ("Photography", photo_cost, tier["photo_style"]),
            ("Equipment", equipment_cost, requirements_data.get("av_requirements") or tier["equipment_style"]),
            ("Staff", staff_cost, requirements_data.get("staff_requirements") or tier["staff_style"]),
            ("Transportation", transport_cost, requirements_data.get("transportation_requirements") or tier["transport_style"]),
            ("Other", other_cost, "Event badges, first-aid readiness, permits & contingency buffer."),
        ]
        raw_categories = [c for c in raw_categories if c[1] > 0]

        raw_sum = sum(c[1] for c in raw_categories)
        # Never allow total estimated expenses to exceed customer's entered budget;
        # also expand luxury plans appropriately toward tier utilization when budget allows.
        target_cap = round(available_budget * tier["target_utilization"], 2)
        adjusted: List[Tuple[str, float, str]] = []
        if raw_sum > 0 and (raw_sum > available_budget or tier["key"] == "luxury" or available_budget < raw_sum):
            scale = target_cap / raw_sum
            for name, cost, rationale in raw_categories:
                scaled_val = max(1.0 if available_budget >= 100 else 0.5, round(cost * scale, 2))
                adjusted.append((name, scaled_val, rationale))
        else:
            adjusted = raw_categories

        # Guarantee rounding never pushes sum above available_budget
        adj_sum = round(sum(c[1] for c in adjusted), 2)
        if adj_sum > available_budget and adjusted:
            excess = round(adj_sum - available_budget, 2)
            idx_max = max(range(len(adjusted)), key=lambda i: adjusted[i][1])
            nm, val, rat = adjusted[idx_max]
            adjusted[idx_max] = (nm, round(max(0.0, val - excess - 0.01), 2), rat)

        total_estimated = round(sum(c[1] for c in adjusted), 2)
        categories: List[Dict[str, Any]] = []
        for name, cost, rationale in adjusted:
            pct_est = round((cost / total_estimated * 100), 1) if total_estimated > 0 else 0.0
            pct_budget = round((cost / available_budget * 100), 1) if available_budget > 0 else 0.0
            categories.append(
                {
                    "name": name,
                    "estimated_cost": cost,
                    "allocated_budget": cost,
                    "percentage": pct_est,
                    "percentage_of_budget": pct_budget,
                    "rationale": rationale,
                }
            )

        remaining = round(max(0.0, available_budget - total_estimated), 2)
        util_pct = round((total_estimated / available_budget * 100), 1) if available_budget > 0 else 0.0

        savings_opportunities = [
            f"{tier['label']} configured automatically within your {format_money(available_budget, currency)} budget ({util_pct}% utilized, {format_money(remaining, currency)} reserve kept).",
        ]
        if raw_sum > available_budget:
            savings_opportunities.append(
                f"AI scaled standard catalog rates from {format_money(raw_sum, currency)} down to {format_money(total_estimated, currency)} using {tier['label']} optimizations."
            )
        optimizations = [
            f"Decor tailored to budget: {tier['decor_style']}.",
            f"Catering matched to budget: {tier['catering_style']}.",
            f"Audio/AV matched to budget: {tier['equipment_style']}.",
        ]
        notes = (
            f"{tier['label']} ready: {format_money(total_estimated, currency)} estimated out of "
            f"{format_money(available_budget, currency)} budget ({util_pct}% utilization, {format_money(remaining, currency)} remaining)."
        )

        return {
            "available_budget": round(available_budget, 2),
            "total_estimated_cost": total_estimated,
            "remaining_budget": remaining,
            "is_over_budget": False,
            "overrun_amount": 0.0,
            "utilization_percent": util_pct,
            "budget_tier": tier,
            "currency": currency,
            "categories": categories,
            "savings_opportunities": savings_opportunities,
            "optimization_suggestions": optimizations,
            "notes": notes,
        }

    def _normalize_ai_budget(
        self, ai_data: Dict[str, Any], event_data: Dict[str, Any], requirements_data: Dict[str, Any]
    ) -> Dict[str, Any]:
        available_budget = float(event_data.get("budget", 100000))
        currency = str(event_data.get("currency", "INR")).upper()
        cats = ai_data.get("categories")
        if not isinstance(cats, list) or not cats:
            return self._deterministic_estimate(event_data, requirements_data)

        cleaned_cats = []
        total = 0.0
        for item in cats:
            try:
                cost = max(0.0, round(float(item.get("estimated_cost", 0)), 2))
            except (TypeError, ValueError):
                cost = 0.0
            total += cost
            cleaned_cats.append(
                {
                    "name": str(item.get("name", "Other")),
                    "estimated_cost": cost,
                    "percentage": 0.0,
                    "rationale": str(item.get("rationale", "")),
                }
            )
        total = round(total, 2)
        if total <= 0:
            return self._deterministic_estimate(event_data, requirements_data)

        for item in cleaned_cats:
            item["percentage"] = round(item["estimated_cost"] / total * 100, 1)

        remaining = round(available_budget - total, 2)
        is_over = total > available_budget
        overrun = round(max(0.0, total - available_budget), 2)

        return {
            "available_budget": round(available_budget, 2),
            "total_estimated_cost": total,
            "remaining_budget": remaining,
            "is_over_budget": is_over,
            "overrun_amount": overrun,
            "utilization_percent": round((total / available_budget * 100), 1) if available_budget > 0 else 0.0,
            "currency": currency,
            "categories": cleaned_cats,
            "savings_opportunities": list(ai_data.get("savings_opportunities") or []),
            "optimization_suggestions": list(ai_data.get("optimization_suggestions") or []),
            "notes": str(ai_data.get("notes") or ("BUDGET OVERRUN ALERT" if is_over else "Budget within target")),
        }
