"""Resource Estimation Agent: computes equipment, staffing, seating, catering, and security quantities."""

import json
import math
from typing import Any, Dict, List, Tuple

from backend.services.ai_service import AIService
from backend.utils.helpers import classify_budget_tier


class ResourceAgent:
    agent_key = "resources"
    agent_name = "Resource Estimation Agent"
    responsibility = "Calculate seating, catering, staff, volunteers, AV equipment, lighting, and security quantities."

    def run(self, event_data: Dict[str, Any], requirements_data: Dict[str, Any]) -> Tuple[Dict[str, Any], str, str]:
        ai = AIService()

        def fallback() -> Dict[str, Any]:
            return self._deterministic_resources(event_data, requirements_data)

        system_prompt = (
            "You are the Resource Estimation Agent in an Agentic AI Event Planner. "
            "Return ONLY valid JSON with keys: items (list of {category, resource_name, quantity, unit, purpose, priority}), "
            "summary (string). Include seating, food & beverages, staff, volunteers, microphones, speakers, projectors, "
            "lighting equipment, tables & chairs, decoration materials, and security."
        )
        user_prompt = json.dumps({"event": event_data, "requirements": requirements_data})

        raw, mode, provider = ai.generate_structured_json(system_prompt, user_prompt, fallback)
        if mode == "ai" and isinstance(raw.get("items"), list) and raw["items"]:
            items = []
            for it in raw["items"]:
                items.append(
                    {
                        "category": str(it.get("category", "General")),
                        "resource_name": str(it.get("resource_name", "Resource")),
                        "quantity": int(it.get("quantity", 1)) if str(it.get("quantity", "")).isdigit() else it.get("quantity", 1),
                        "unit": str(it.get("unit", "units")),
                        "purpose": str(it.get("purpose", "")),
                        "priority": str(it.get("priority", "High")),
                    }
                )
            return {
                "items": items,
                "total_items_count": len(items),
                "summary": str(raw.get("summary") or f"Estimated {len(items)} resource line items."),
            }, mode, provider

        return fallback(), "fallback", "deterministic-engine"

    def _deterministic_resources(self, event_data: Dict[str, Any], requirements_data: Dict[str, Any]) -> Dict[str, Any]:
        attendees = max(1, int(event_data.get("attendees", 100)))
        duration = max(1.0, float(event_data.get("duration_hours", 4.0)))
        event_type = str(event_data.get("event_type", "Conference"))
        budget = max(100.0, float(event_data.get("budget", 100000)))
        currency = str(event_data.get("currency", "INR")).upper()
        tier = classify_budget_tier(budget, currency)
        tkey = tier["key"]

        chairs = attendees if tkey in ("basic", "small") else math.ceil(attendees * 1.1)
        tables = max(1, math.ceil(attendees / 12)) if tkey in ("basic", "small") else (math.ceil(attendees / 8) if event_type in ("Wedding", "Birthday", "Charity Event") else math.ceil(attendees / 20) + 4)
        meal_packs = attendees if tkey in ("basic", "small") else math.ceil(attendees * 1.05)
        water_bottles = attendees if tkey == "basic" else attendees * (2 if duration <= 5 else 3)
        staff_members = 1 if tkey == "basic" else (2 if tkey == "small" else max(4, math.ceil(attendees / 30) + 2))
        volunteers = 2 if tkey == "basic" else (3 if tkey == "small" else max(4, math.ceil(attendees / 25)))
        wireless_mics = 0 if tkey == "basic" else (1 if tkey == "small" else (4 if attendees <= 200 else 6))
        pa_speakers = 1 if tkey in ("basic", "small") else max(2, math.ceil(attendees / 75) * 2)
        projectors = 0 if tkey == "basic" else (1 if attendees <= 150 else 2)
        lighting_rigs = 0 if tkey == "basic" else (1 if tkey == "small" else (4 if event_type in ("Music Concert", "College Fest", "Wedding") else 2))
        security_guards = 0 if tkey == "basic" else (1 if tkey == "small" else max(2, math.ceil(attendees / 80)))
        decor_kits = 1 if tkey in ("basic", "small") else max(2, math.ceil(attendees / 100) + 1)

        items: List[Dict[str, Any]] = [
            {
                "category": "Seating Arrangements",
                "resource_name": "Banquet / Auditorium Chairs",
                "quantity": chairs,
                "unit": "chairs",
                "purpose": f"Primary guest seating for {attendees} attendees plus 10% VIP/overflow buffer.",
                "priority": "Critical",
            },
            {
                "category": "Tables & Furniture",
                "resource_name": "Round / Registration & Dining Tables",
                "quantity": tables,
                "unit": "tables",
                "purpose": "Guest dining, registration check-in, VIP lounge, and information desks.",
                "priority": "High",
            },
            {
                "category": "Food & Beverages",
                "resource_name": "Catering Meal & Refreshment Plates",
                "quantity": meal_packs,
                "unit": "portions",
                "purpose": requirements_data.get("food_requirements") or "Main buffet meal and tea/snack breaks with 5% buffer.",
                "priority": "Critical",
            },
            {
                "category": "Food & Beverages",
                "resource_name": "Hydration Stations / Water Bottles",
                "quantity": water_bottles,
                "unit": "bottles",
                "purpose": f"Continuous hydration across {duration} hours of event programming.",
                "priority": "High",
            },
            {
                "category": "Personnel",
                "resource_name": "Professional Event Staff & Technicians",
                "quantity": staff_members,
                "unit": "staff",
                "purpose": "Stage management, AV operation, catering supervision, and venue logistics.",
                "priority": "Critical",
            },
            {
                "category": "Personnel",
                "resource_name": "Event Volunteers & Ushers",
                "quantity": volunteers,
                "unit": "volunteers",
                "purpose": "Attendee registration, badge distribution, wayfinding, and speaker hospitality.",
                "priority": "High",
            },
            {
                "category": "Audio & Video",
                "resource_name": "Wireless Handheld & Lapel Microphones",
                "quantity": wireless_mics,
                "unit": "mics",
                "purpose": requirements_data.get("av_requirements") or "Keynote speakers, panel Q&A, and emcee announcements.",
                "priority": "Critical",
            },
            {
                "category": "Audio & Video",
                "resource_name": "Portable Bluetooth Speaker" if tkey == "basic" else ("Compact Active PA Speaker" if tkey == "small" else "Line-Array / Active PA Speakers"),
                "quantity": pa_speakers,
                "unit": "speakers",
                "purpose": f"Acoustic setup matched to {tier['label']} for {attendees} attendees.",
                "priority": "Critical",
            },
            {
                "category": "Audio & Video",
                "resource_name": "Shared Laptop / TV Screen" if projectors == 0 else "HD Laser Projectors & LED Screens",
                "quantity": max(1, projectors),
                "unit": "sets",
                "purpose": tier["equipment_style"],
                "priority": "High",
            },
            {
                "category": "Lighting Equipment",
                "resource_name": "Existing Room Lighting / Fairy String Lights" if lighting_rigs == 0 else "DMX Stage & Ambient Lighting Rigs",
                "quantity": max(1, lighting_rigs),
                "unit": "sets",
                "purpose": f"Lighting calibrated for {tier['label']}.",
                "priority": "Medium" if tkey in ("basic", "small") else "High",
            },
            {
                "category": "Decoration Materials",
                "resource_name": "DIY / Minimalist Decor Kit" if tkey in ("basic", "small") else "Themed Stage & Floral Decor Kits",
                "quantity": decor_kits,
                "unit": "kits",
                "purpose": requirements_data.get("decoration_requirements") or tier["decor_style"],
                "priority": "Medium",
            },
            {
                "category": "Security & Safety",
                "resource_name": "Volunteer Gate Check-In Monitor" if security_guards == 0 else "Licensed Security & Crowd Marshals",
                "quantity": max(1, security_guards),
                "unit": "personnel",
                "purpose": f"Entry screening & safety scaled for {tier['label']}.",
                "priority": "High" if tkey in ("basic", "small") else "Critical",
            },
            {
                "category": "Operations & Materials",
                "resource_name": "Registration Kits, Badges & First-Aid Station",
                "quantity": math.ceil(attendees * 1.05),
                "unit": "kits",
                "purpose": "Attendee check-in lanyards, printed/QR passes, and on-site medical readiness.",
                "priority": "Medium",
            },
        ]

        cat_slug = str(requirements_data.get("category_slug") or "")
        details = requirements_data.get("category_details") or {}
        if cat_slug == "college-fests":
            stages = max(1, int(details.get("number_of_stages") or 1))
            items.append({
                "category": "Stages & Technical",
                "resource_name": "Festival Stage Decks & Tech Lab Stations",
                "quantity": stages,
                "unit": "stages",
                "purpose": details.get("technical_requirements") or f"Dedicated stage & tech setup for {details.get('college_name') or 'campus'} events.",
                "priority": "Critical",
            })
            if details.get("accommodation_requirements"):
                items.append({
                    "category": "Hospitality & Lodging",
                    "resource_name": "Participant Accommodation & Welcome Packs",
                    "quantity": max(10, int(details.get("participants_count") or attendees // 3)),
                    "unit": "packs",
                    "purpose": str(details.get("accommodation_requirements")),
                    "priority": "High",
                })
        elif cat_slug == "corporate-summits":
            items.append({
                "category": "Executive Staging",
                "resource_name": "Keynote Podium, Confidence Monitors & Hybrid Stream Kit",
                "quantity": 2,
                "unit": "sets",
                "purpose": details.get("speaker_details") or "Keynote presentation desk, timer display, and panel mic array.",
                "priority": "Critical",
            })
        elif cat_slug == "weddings":
            items.append({
                "category": "Wedding Media & Decor",
                "resource_name": "Floral Mandap / Reception Arch & Photo-Cinema Crew",
                "quantity": 1,
                "unit": "package",
                "purpose": f"Theme: {details.get('wedding_theme') or 'Floral Elegance'} | Media: {details.get('photography_videography') or 'Candid Photo + 4K Film'}.",
                "priority": "Critical",
            })
        elif cat_slug == "music-concerts":
            items.append({
                "category": "Concert Production",
                "resource_name": "Concert Line-Array Subwoofer & Truss Rig + Stage Monitors",
                "quantity": max(4, math.ceil(attendees / 120) * 2),
                "unit": "stacks",
                "purpose": f"Genre: {details.get('music_genre') or 'Live Concert'} | Performers: {details.get('artist_details') or 'Main stage headliner'}.",
                "priority": "Critical",
            })
        elif cat_slug == "birthday-galas":
            items.append({
                "category": "Celebration & Cake",
                "resource_name": "Designer Cake Display, Photo Booth & Entertainment Rig",
                "quantity": 1,
                "unit": "setup",
                "purpose": f"Cake: {details.get('cake_requirements') or 'Custom tiered celebration cake'} | Entertainment: {details.get('entertainment') or 'Emcee & DJ'}.",
                "priority": "High",
            })
        elif cat_slug == "catering-decor-venues":
            items.append({
                "category": "Specialized Service Setup",
                "resource_name": f"{details.get('service_type') or 'Full Package'} Operational Setup",
                "quantity": max(2, math.ceil(attendees / 75)),
                "unit": "stations",
                "purpose": f"Food: {details.get('food_preferences') or 'Curated menu'} | Decor: {details.get('decoration_preferences') or 'Theme styling'}.",
                "priority": "Critical",
            })

        return {
            "items": items,
            "total_items_count": len(items),
            "summary": (
                f"Calculated {len(items)} operational resource categories for {attendees} attendees "
                f"({event_type}, {duration} hrs), including {chairs} seats, {staff_members} staff, and {volunteers} volunteers."
            ),
        }
