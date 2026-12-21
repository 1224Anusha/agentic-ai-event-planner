"""Venue Selection Agent: analyzes location, capacity, category, budget, and facilities to recommend venues."""

import json
from typing import Any, Dict, List, Tuple

from backend.database.catalog import DEMO_VENUES_CATALOG
from backend.services.ai_service import AIService
from backend.utils.helpers import classify_budget_tier, currency_multiplier


class VenueAgent:
    agent_key = "venue"
    agent_name = "Venue Selection Agent"
    responsibility = "Analyze event location, capacity, budget, and required facilities to recommend suitable venues."

    def run(
        self,
        event_data: Dict[str, Any],
        requirements_data: Dict[str, Any],
        exclude_names: List[str] = None,
    ) -> Tuple[Dict[str, Any], str, str]:
        ai = AIService()
        exclude_set = {n.lower() for n in (exclude_names or [])}

        def fallback() -> Dict[str, Any]:
            return self._deterministic_venues(event_data, requirements_data, exclude_set)

        system_prompt = (
            "You are the Venue Selection Agent inside an Agentic AI Event Planner. "
            "Recommend 3 to 4 suitable venues based on location/preferred_city, capacity (attendees), budget, "
            "event_type, and venue_preferences. Return ONLY valid JSON with key 'venues' (list of "
            "{name, location, capacity, facilities (list of strings), estimated_price, availability_status, "
            "recommendation_reason, is_demo}). Do NOT invent verified real-time availability; mark simulated "
            "venues with is_demo=true and availability_status='Unverified (Demo Estimate)'."
        )
        baseline = fallback()
        user_prompt = json.dumps(
            {
                "event": event_data,
                "requirements": requirements_data,
                "candidate_venues": baseline["venues"],
            }
        )

        raw, mode, provider = ai.generate_structured_json(system_prompt, user_prompt, fallback, strict=True)
        if mode == "ai" and isinstance(raw.get("venues"), list) and raw["venues"]:
            currency = str(event_data.get("currency", "INR")).upper()
            budget = float(event_data.get("budget", 100000) or 100000)
            within = []
            over_alt = []
            for v in raw["venues"][:6]:
                price = round(float(v.get("estimated_price", 0) or 0), 2)
                is_over = price > budget
                item = {
                    "name": str(v.get("name", "Recommended Venue")),
                    "location": str(v.get("location", event_data.get("location", ""))),
                    "capacity": int(v.get("capacity", max(20, int(event_data.get("attendees", 100)))) or 100),
                    "facilities": list(v.get("facilities") or ["Main Hall", "AV Support", "Parking"]),
                    "estimated_price": price,
                    "currency": currency,
                    "is_over_budget": is_over,
                    "availability_status": (
                        "Over-Budget Alternative (Exceeds Budget)"
                        if is_over
                        else str(v.get("availability_status") or "Unverified (Demo Estimate)")
                    ),
                    "recommendation_reason": (
                        f"Over-Budget Alternative: {v.get('recommendation_reason') or 'Exceeds available budget.'}"
                        if is_over
                        else str(v.get("recommendation_reason") or "Aligned with capacity and event budget.")
                    ),
                    "is_demo": bool(v.get("is_demo", True)),
                }
                (over_alt if is_over else within).append(item)
            within.sort(key=lambda x: x["estimated_price"])
            if not within:
                return baseline, "fallback", "deterministic-engine"
            combined = within[:4] if len(within) >= 3 else (within + over_alt[:1])
            return {"venues": combined[:4]}, mode, provider

        return baseline, "fallback", "deterministic-engine"

    def _deterministic_venues(
        self,
        event_data: Dict[str, Any],
        requirements_data: Dict[str, Any],
        exclude_set: set,
    ) -> Dict[str, Any]:
        attendees = max(1, int(event_data.get("attendees", 100)))
        duration = max(1.0, float(event_data.get("duration_hours", 4.0)))
        budget = max(100.0, float(event_data.get("budget", 100000)))
        currency = str(event_data.get("currency", "INR")).upper()
        event_type = str(event_data.get("event_type", "Conference"))
        city = str(requirements_data.get("preferred_city") or event_data.get("location") or "City Center").strip()
        venue_pref = str(requirements_data.get("venue_preferences") or "").lower()
        mult = currency_multiplier(currency)
        tier = classify_budget_tier(budget, currency)
        max_venue_target = round(budget * tier["venue_share"], 2)

        affordable: List[Tuple[float, Dict[str, Any]]] = []
        over_budget_pool: List[Tuple[float, Dict[str, Any]]] = []

        for item in DEMO_VENUES_CATALOG:
            if f"{item['name']} (Sample)".lower() in exclude_set or item["name"].lower() in exclude_set:
                continue
            est_price = round((item["base_price"] * max(0.85, duration / 6.0)) * mult, 2)
            # For micro/small custom budgets, provide realistic scaled community/DIY venue slots within budget
            is_over = est_price > budget

            score = 60.0
            reasons = []
            if event_type in item["supported_types"]:
                score += 18.0
                reasons.append(f"tailored layout for {event_type}")
            if item["capacity"] >= attendees:
                headroom = item["capacity"] / max(attendees, 1)
                score += 15.0 if headroom <= 3.0 else 8.0
                reasons.append(f"capacity ({item['capacity']}) fits {attendees} attendees")
            else:
                reasons.append(f"capacity {item['capacity']} (compact setup for {attendees} guests)")
            if venue_pref and any(tok in " ".join(item["facilities"]).lower() + item["name"].lower() for tok in venue_pref.split() if len(tok) > 3):
                score += 8.0
                reasons.append("matches your venue preferences")

            if not is_over:
                if est_price <= max_venue_target:
                    score += 15.0
                    reasons.append("fits ideal venue share within budget")
                entry = {
                    "name": f"{item['name']} (Sample)",
                    "location": f"{city} — {item['city_hint']}",
                    "capacity": item["capacity"],
                    "facilities": list(item["facilities"]),
                    "estimated_price": est_price,
                    "currency": currency,
                    "is_over_budget": False,
                    "availability_status": "Within Budget (Unverified Catalog Listing)",
                    "recommendation_reason": "Recommended: " + ", ".join(reasons) + ".",
                    "is_demo": True,
                }
                affordable.append((est_price, entry))
            else:
                entry = {
                    "name": f"{item['name']} (Sample)",
                    "location": f"{city} — {item['city_hint']}",
                    "capacity": item["capacity"],
                    "facilities": list(item["facilities"]),
                    "estimated_price": est_price,
                    "currency": currency,
                    "is_over_budget": True,
                    "availability_status": "Over-Budget Alternative (Unverified Catalog Listing)",
                    "recommendation_reason": "Over-Budget Alternative: exceeds your total budget — " + ", ".join(reasons) + ".",
                    "is_demo": True,
                }
                over_budget_pool.append((est_price, entry))

        # Sort affordable options strictly cheapest-first so customers always see most affordable venues first
        affordable.sort(key=lambda x: x[0])
        over_budget_pool.sort(key=lambda x: x[0])

        selected_venues: List[Dict[str, Any]] = [v for _, v in affordable[:4]]

        # If entered budget is very small (e.g. ₹100–₹1,500) where catalog halls exceed budget,
        # provide budget-tailored micro/community spaces strictly within available budget first!
        if len(selected_venues) < 3:
            micro_specs = [
                ("DIY Home / Host Terrace Space", "Host Residence / Private Terrace", max(20, attendees), ["Flexible Seating", "Power Outlet", "Zero Rental Fee"], 0.15),
                ("Community Classroom / Club Corner", "Local Civic / Student Wing", max(35, attendees), ["Chairs & Tables", "Indoor Lighting", "Drinking Water"], 0.22),
                ("Shared Neighborhood Garden Shelter", "Nearby Park Pavilion", max(50, attendees), ["Open-Air Shade", "Natural Lighting", "Public Access"], 0.28),
            ]
            for m_name, m_hint, m_cap, m_fac, share in micro_specs:
                if len(selected_venues) >= 3:
                    break
                if f"{m_name} (Sample)".lower() in exclude_set:
                    continue
                m_price = round(max(10.0 * mult, min(budget * share, budget * 0.4)), 2)
                selected_venues.append(
                    {
                        "name": f"{m_name} (Sample)",
                        "location": f"{city} — {m_hint}",
                        "capacity": m_cap,
                        "facilities": m_fac,
                        "estimated_price": m_price,
                        "currency": currency,
                        "is_over_budget": False,
                        "availability_status": f"Within Budget ({tier['label']})",
                        "recommendation_reason": f"Recommended for {tier['label']}: ultra-affordable {event_type} space in {city} within your budget.",
                        "is_demo": True,
                    }
                )
            selected_venues.sort(key=lambda x: x["estimated_price"])

        if len(selected_venues) < 4 and over_budget_pool:
            selected_venues.append(over_budget_pool[0][1])

        return {"venues": selected_venues[:4]}
