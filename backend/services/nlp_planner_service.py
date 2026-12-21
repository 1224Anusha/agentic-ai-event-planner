"""NLP Event Understanding, Missing-Info Detection, and Customizable AI Workflow Service."""

import copy
import json
import logging
import math
import re
import urllib.parse
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from flask import current_app
import requests
from sqlalchemy.orm.attributes import flag_modified

from backend.database.catalog import DEMO_VENUES_CATALOG
from backend.extensions import db
from backend.models.event import Event, EventRequirement
from backend.models.planning import (
    AIPlannerState,
    BudgetPlan,
    EventExpense,
    EventPlan,
    EventSchedule,
    Payment,
    ResourcePlan,
    VenueRecommendation,
)
from backend.services.ai_service import AIService
from backend.services.notification_service import create_notification
from backend.utils.helpers import (
    MAX_EVENT_BUDGET_INR,
    MIN_EVENT_BUDGET_INR,
    classify_budget_tier,
    currency_multiplier,
    format_money,
    normalize_12h_time,
    parse_event_date,
)

logger = logging.getLogger(__name__)

EVENT_SELECTION_CATEGORIES = [
    {
        "name": "Birthday Party",
        "backend_type": "Birthday",
        "image": "/static/assets/images/birthday-party.jpg",
        "tagline": "Themes, cake, decor, DJ & curated hospitality",
    },
    {
        "name": "Wedding",
        "backend_type": "Wedding",
        "image": "/static/assets/images/wedding-stage.jpg",
        "tagline": "Banquets, floral mandap, catering & cinema crew",
    },
    {
        "name": "Engagement",
        "backend_type": "Wedding",
        "image": "/static/assets/images/event-decoration.jpg",
        "tagline": "Ring ceremony stage, lounge seating & photography",
    },
    {
        "name": "Corporate Event",
        "backend_type": "Corporate Event",
        "image": "/static/assets/images/corporate-seminar.jpg",
        "tagline": "Conference halls, AV rigging & executive dining",
    },
    {
        "name": "College Fest",
        "backend_type": "College Fest",
        "image": "/static/assets/images/college-fest.jpg",
        "tagline": "Campus arenas, concert sound & student catering",
    },
    {
        "name": "Anniversary",
        "backend_type": "Birthday",
        "image": "/static/assets/images/venue-hall.jpg",
        "tagline": "Candlelight dining, acoustic band & candid portraits",
    },
    {
        "name": "Private Party",
        "backend_type": "Other",
        "image": "/static/assets/images/music-concert.jpg",
        "tagline": "Rooftop terrace, cocktail buffet & DJ lighting",
    },
    {
        "name": "Other Events",
        "backend_type": "Other",
        "image": "/static/assets/images/catering-buffet.jpg",
        "tagline": "Custom workshops, charity galas & community events",
    },
]

CITY_COORDS = {
    "hyderabad": (17.3850, 78.4867),
    "bengaluru": (12.9716, 77.5946),
    "bangalore": (12.9716, 77.5946),
    "mumbai": (19.0760, 72.8777),
    "delhi": (28.6139, 77.2090),
    "new delhi": (28.6139, 77.2090),
    "chennai": (13.0827, 80.2707),
    "pune": (18.5204, 73.8567),
    "kolkata": (22.5726, 88.3639),
    "jaipur": (26.9124, 75.7873),
    "ahmedabad": (23.0225, 72.5714),
    "goa": (15.2993, 74.1240),
    "vijayawada": (16.5062, 80.6480),
    "visakhapatnam": (17.6868, 83.2185),
    "vizag": (17.6868, 83.2185),
    "warangal": (17.9689, 79.5941),
}


def _map_urls_for_location(venue_name: str, city: str) -> Dict[str, Any]:
    clean_city = (city or "India").strip()
    query = urllib.parse.quote(f"{venue_name}, {clean_city}")
    maps_search_url = f"https://www.google.com/maps/search/?api=1&query={query}"

    lat, lon = None, None
    city_lower = clean_city.lower()
    for key, coords in CITY_COORDS.items():
        if key in city_lower:
            lat, lon = coords
            break

    embed_url = None
    if lat is not None and lon is not None:
        bbox = f"{lon - 0.045:.4f},{lat - 0.03:.4f},{lon + 0.045:.4f},{lat + 0.03:.4f}"
        embed_url = f"https://www.openstreetmap.org/export/embed.html?bbox={bbox}&layer=mapnik&marker={lat:.4f},{lon:.4f}"

    return {
        "maps_search_url": maps_search_url,
        "osm_embed_url": embed_url,
        "lat": lat,
        "lon": lon,
    }


def _detect_event_type_from_text(text: str, fallback: str = "") -> str:
    low = (text or "").lower()
    rules = [
        ("Birthday Party", ["birthday", "bday", "b'day", "1st birthday", "25th birthday", "50th birthday"]),
        ("Engagement", ["engagement", "sangeet", "ring ceremony", "roka"]),
        ("Wedding", ["wedding", "marriage", "reception", "shaadi", "nikah", "matrimony"]),
        ("Anniversary", ["anniversary", "silver jubilee", "golden jubilee"]),
        ("College Fest", ["college fest", "tech fest", "symposium", "hackathon", "campus fest", "cultural fest", "freshers", "farewell"]),
        ("Corporate Event", ["corporate", "conference", "seminar", "summit", "product launch", "offsite", "team building", "workshop", "board meeting"]),
        ("Private Party", ["private party", "cocktail", "house party", "dj night", "afterparty", "reunion", "get together", "get-together", "baby shower"]),
    ]
    for label, keywords in rules:
        if any(kw in low for kw in keywords):
            return label
    if fallback:
        return fallback
    if "party" in low:
        return "Private Party"
    if "fest" in low:
        return "College Fest"
    if "event" in low or "function" in low or "celebration" in low:
        return "Other Events"
    return ""


def _backend_type_for_display(display_category: str) -> str:
    for item in EVENT_SELECTION_CATEGORIES:
        if item["name"].lower() == (display_category or "").strip().lower():
            return item["backend_type"]
    return display_category or "Other"


def _extract_budget_inr(text: str) -> Optional[float]:
    low = (text or "").lower().replace(",", "")
    # Match patterns like: ₹2 lakhs, Rs 5.5 lakh, 2.5 crore, 1 cr, budget of 50000, 75k
    patterns = [
        r"(?:₹|rs\.?|inr|budget(?:\s*(?:is|of|:))?|around|within|under)?\s*(\d+(?:\.\d+)?)\s*(crores?|cr)\b",
        r"(?:₹|rs\.?|inr|budget(?:\s*(?:is|of|:))?|around|within|under)?\s*(\d+(?:\.\d+)?)\s*(lakhs?|lacs?|l)\b",
        r"(?:₹|rs\.?|inr|budget(?:\s*(?:is|of|:))?|around|within|under)?\s*(\d+(?:\.\d+)?)\s*k\b",
        r"(?:₹|rs\.?|inr|budget(?:\s*(?:is|of|:))?)\s*(\d{3,8}(?:\.\d+)?)\b",
    ]
    for idx, pat in enumerate(patterns):
        m = re.search(pat, low, re.IGNORECASE)
        if m:
            val = float(m.group(1))
            if idx == 0:
                val *= 10_000_000.0
            elif idx == 1:
                val *= 100_000.0
            elif idx == 2:
                val *= 1_000.0
            if val >= 50:
                return round(val, 2)
    return None


def _extract_attendees(text: str) -> Optional[int]:
    low = (text or "").lower().replace(",", "")
    patterns = [
        r"(?:for|around|about|approx\.?|approximately|with)?\s*(\d{1,5})\s*(?:people|guests?|attendees?|members?|pax|persons?|students?|delegates?)\b",
        r"(?:guests?|attendees?|headcount|crowd|people)\s*(?:of|is|:|=)?\s*(\d{1,5})\b",
    ]
    for pat in patterns:
        m = re.search(pat, low)
        if m:
            n = int(m.group(1))
            if 1 <= n <= 100000:
                return n
    return None


def _extract_location(text: str) -> str:
    # Stop capture before connecting words like 'for 100', 'with a budget', 'on 2026', etc.
    pat = r"\b(?:in|at|around|near)\s+([A-Za-z][A-Za-z\s,.-]{1,50}?)(?=\s+(?:for|with|on|from|budget|under|around|having|this|next|tomorrow|\d)|[.,!?]|$)"
    for m in re.finditer(pat, text or "", re.IGNORECASE):
        candidate = m.group(1).strip(" ,.-")
        low = candidate.lower()
        # Reject temporal or generic non-location nouns
        if any(bad in low for bad in ("own words", "budget", "mind", "advance", "evening", "morning", "night", "april", "may", "june", "july", "december", "january", "february", "march", "august", "september", "october", "november", "hotel", "lakh", "crore")):
            continue
        if len(candidate) >= 3:
            return candidate.title() if candidate.islower() else candidate
    # Known city scan fallback
    low_full = (text or "").lower()
    for city_key in CITY_COORDS:
        if re.search(rf"\b{re.escape(city_key)}\b", low_full):
            return city_key.title()
    return ""


def _extract_date(text: str) -> str:
    raw = text or ""
    today = date.today()
    low = raw.lower()

    if "day after tomorrow" in low:
        return (today + timedelta(days=2)).isoformat()
    if "tomorrow" in low:
        return (today + timedelta(days=1)).isoformat()
    if "next week" in low:
        return (today + timedelta(days=7)).isoformat()
    if "next month" in low:
        return (today + timedelta(days=30)).isoformat()

    weekday_names = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
    for idx, wd in enumerate(weekday_names):
        if f"next {wd}" in low or f"this {wd}" in low or f"on {wd}" in low:
            days_ahead = (idx - today.weekday()) % 7
            if days_ahead == 0:
                days_ahead = 7
            return (today + timedelta(days=days_ahead)).isoformat()

    # ISO YYYY-MM-DD or DD-MM-YYYY or DD/MM/YYYY
    for pat in (r"\b(\d{4}[-/]\d{1,2}[-/]\d{1,2})\b", r"\b(\d{1,2}[-/]\d{1,2}[-/]\d{4})\b"):
        m = re.search(pat, raw)
        if m:
            parsed = parse_event_date(m.group(1).replace("/", "-"))
            if parsed:
                return parsed.isoformat()

    # Text month patterns: "15th Dec 2026", "December 28 2026", "15 January", "28th Dec"
    months_pat = r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
    m1 = re.search(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+({months_pat})(?:\s*,?\s*(\d{{4}}))?\b", low)
    if m1:
        day_s, mon_s, yr_s = m1.group(1), m1.group(2)[:3], m1.group(3) or str(today.year)
        try:
            d = datetime.strptime(f"{day_s} {mon_s} {yr_s}", "%d %b %Y").date()
            if not m1.group(3) and d < today:
                d = d.replace(year=today.year + 1)
            return d.isoformat()
        except ValueError:
            pass

    m2 = re.search(rf"\b({months_pat})\s+(\d{{1,2}})(?:st|nd|rd|th)?(?:\s*,?\s*(\d{{4}}))?\b", low)
    if m2:
        mon_s, day_s, yr_s = m2.group(1)[:3], m2.group(2), m2.group(3) or str(today.year)
        try:
            d = datetime.strptime(f"{day_s} {mon_s} {yr_s}", "%d %b %Y").date()
            if not m2.group(3) and d < today:
                d = d.replace(year=today.year + 1)
            return d.isoformat()
        except ValueError:
            pass

    return ""


def _extract_time_12h(text: str, event_type: str) -> str:
    m = re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b", text or "", re.IGNORECASE)
    if m:
        hh = int(m.group(1))
        mm = int(m.group(2) or "0")
        per = m.group(3).upper()
        if 1 <= hh <= 12 and 0 <= mm <= 59:
            return f"{hh:02d}:{mm:02d} {per}"
    low = (text or "").lower()
    if "evening" in low or "night" in low or "dinner" in low:
        return "07:00 PM"
    if "afternoon" in low or "lunch" in low:
        return "01:00 PM"
    if "morning" in low or "breakfast" in low:
        return "09:30 AM"
    if event_type in ("Birthday Party", "Wedding", "Engagement", "Anniversary", "Private Party"):
        return "06:30 PM"
    return "09:30 AM"


def _extract_preferences(text: str) -> Dict[str, str]:
    low = (text or "").lower()
    food_pref = "Both Veg & Non-Veg"
    if "pure veg" in low or "only veg" in low or "vegetarian only" in low or ("veg" in low and "non-veg" not in low and "non veg" not in low):
        food_pref = "Vegetarian Only"
    elif "non-veg" in low or "non veg" in low or "biryani" in low or "barbecue" in low:
        food_pref = "Both Veg & Non-Veg"

    theme = "Modern Royal Blue & Floral Glow"
    for kw, label in [
        ("floral", "Grand Floral & Pastel Lights"),
        ("royal", "Royal Heritage & Chandelier Theme"),
        ("neon", "Neon Cyberpunk & LED Stage"),
        ("outdoor", "Garden Canopy & Fairy Lights"),
        ("beach", "Coastal Sunset & Boho Lounge"),
        ("retro", "Retro Glow & Photo Backdrop"),
        ("minimal", "Sleek Minimalist Contemporary"),
    ]:
        if kw in low:
            theme = label
            break

    music_pref = "Curated DJ & Ambient Sound"
    if "live band" in low:
        music_pref = "Live Band & Acoustic Stage"
    elif "dhol" in low or "sangeet" in low:
        music_pref = "DJ + Traditional Dhol & Dance Floor"
    elif "dj" in low:
        music_pref = "Pro Event DJ & DMX Dance Lighting"

    photo_pref = "Candid Photography + Highlights"
    if "drone" in low or "4k" in low or "cinema" in low:
        photo_pref = "4K Videography + Drone & Candid Crew"

    return {
        "food_preference": food_pref,
        "decoration_theme": theme,
        "music_preference": music_pref,
        "photography_preference": photo_pref,
    }


def detect_missing_fields(extracted: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Return ONLY fields that are genuinely missing after NLP extraction + user edits."""
    missing: List[Dict[str, Any]] = []

    if not str(extracted.get("event_type") or "").strip():
        missing.append(
            {
                "field": "event_type",
                "label": "Event Category",
                "question": "What kind of event are you planning?",
                "input_type": "select",
                "options": [c["name"] for c in EVENT_SELECTION_CATEGORIES],
            }
        )
    if not str(extracted.get("event_date") or "").strip():
        missing.append(
            {
                "field": "event_date",
                "label": "Event Date",
                "question": "When is your event scheduled?",
                "input_type": "date",
                "min": date.today().isoformat(),
            }
        )
    if not str(extracted.get("location") or "").strip():
        missing.append(
            {
                "field": "location",
                "label": "Event Location / City",
                "question": "Which city or area would you like to host the event in?",
                "input_type": "text",
                "placeholder": "e.g. Hyderabad, Bengaluru, Mumbai",
            }
        )
    attendees_val = extracted.get("attendees")
    try:
        attendees_int = int(attendees_val) if attendees_val not in (None, "") else 0
    except (TypeError, ValueError):
        attendees_int = 0
    if attendees_int <= 0:
        missing.append(
            {
                "field": "attendees",
                "label": "Number of Guests",
                "question": "Approximately how many guests will attend?",
                "input_type": "number",
                "min": 10,
                "max": 50000,
                "placeholder": "e.g. 100",
            }
        )

    budget_val = extracted.get("budget")
    try:
        budget_num = float(budget_val) if budget_val not in (None, "") else 0.0
    except (TypeError, ValueError):
        budget_num = 0.0
    if budget_num < MIN_EVENT_BUDGET_INR:
        missing.append(
            {
                "field": "budget",
                "label": "Total Budget (INR ₹)",
                "question": "What is your total estimated budget for this event? (₹100 – ₹1,00,00,000)",
                "input_type": "number",
                "min": 100,
                "max": 10000000,
                "placeholder": "e.g. 200000",
            }
        )

    return missing


def analyze_event_prompt(
    prompt_text: str,
    preferred_category: str = "",
    existing_fields: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Extract structured event requirements from natural language and detect missing fields."""
    existing = dict(existing_fields or {})
    cleaned_prompt = (prompt_text or "").strip()

    def deterministic_parse() -> Dict[str, Any]:
        ev_type = str(existing.get("event_type") or "").strip() or _detect_event_type_from_text(
            cleaned_prompt, fallback=preferred_category
        )
        loc = str(existing.get("location") or "").strip() or _extract_location(cleaned_prompt)
        ev_date = str(existing.get("event_date") or "").strip() or _extract_date(cleaned_prompt)
        att = existing.get("attendees")
        if att in (None, "", 0):
            att = _extract_attendees(cleaned_prompt)
        bud = existing.get("budget")
        if bud in (None, "", 0):
            bud = _extract_budget_inr(cleaned_prompt)

        ev_time = normalize_12h_time(str(existing.get("event_time") or _extract_time_12h(cleaned_prompt, ev_type)))
        prefs = _extract_preferences(cleaned_prompt)
        if existing.get("food_preference"):
            prefs["food_preference"] = str(existing["food_preference"])
        if existing.get("decoration_theme"):
            prefs["decoration_theme"] = str(existing["decoration_theme"])

        dur = float(existing.get("duration_hours") or 5.0)
        m_dur = re.search(r"(\d+(?:\.\d+)?)\s*(?:hours?|hrs?)", cleaned_prompt.lower())
        if m_dur and not existing.get("duration_hours"):
            dur = min(24.0, max(1.0, float(m_dur.group(1))))

        title = str(existing.get("title") or "").strip()
        if not title:
            base_cat = ev_type or "Custom Event"
            title = f"{loc} {base_cat}".strip() if loc else f"AI {base_cat}"

        return {
            "title": title[:180],
            "event_type": ev_type,
            "event_date": ev_date,
            "event_time": ev_time,
            "location": loc,
            "attendees": int(att) if att else None,
            "budget": float(bud) if bud else None,
            "currency": str(existing.get("currency") or "INR").upper(),
            "duration_hours": dur,
            "food_preference": prefs["food_preference"],
            "decoration_theme": prefs["decoration_theme"],
            "music_preference": prefs["music_preference"],
            "photography_preference": prefs["photography_preference"],
            "additional_preferences": cleaned_prompt,
        }

    ai = AIService()
    system_prompt = (
        "You are an NLP Requirement Extraction Agent for Agentic AI Event Planner. "
        "Parse the user's natural language event description and merge any pre-supplied fields. "
        "Map event_type to one of: ['Birthday Party','Wedding','Engagement','Corporate Event',"
        "'College Fest','Anniversary','Private Party','Other Events'] or '' if unclear. "
        "Return ONLY valid JSON with keys: title, event_type, event_date (YYYY-MM-DD or ''), "
        "event_time (12h AM/PM e.g. '07:00 PM'), location (city/area or ''), attendees (int or null), "
        "budget (numeric INR float or null, converting lakhs=100000, crore=10000000), currency ('INR'), "
        "duration_hours (float), food_preference, decoration_theme, music_preference, photography_preference, "
        "additional_preferences. Never invent missing date/location/attendees/budget—leave null/'' if absent."
    )
    user_prompt = json.dumps(
        {
            "description": cleaned_prompt,
            "preferred_category": preferred_category,
            "existing_fields": existing,
            "today_date": date.today().isoformat(),
        }
    )

    parsed_raw, ai_mode, provider = ai.generate_structured_json(
        system_prompt, user_prompt, deterministic_parse, strict=False
    )

    # Merge deterministic safety nets for non-LLM missing values
    det = deterministic_parse()
    extracted = {
        "title": str(parsed_raw.get("title") or det["title"]).strip(),
        "event_type": str(parsed_raw.get("event_type") or det["event_type"]).strip(),
        "event_date": str(parsed_raw.get("event_date") or det["event_date"]).strip(),
        "event_time": normalize_12h_time(str(parsed_raw.get("event_time") or det["event_time"])),
        "location": str(parsed_raw.get("location") or det["location"]).strip(),
        "attendees": parsed_raw.get("attendees") if parsed_raw.get("attendees") not in (None, "", 0) else det["attendees"],
        "budget": parsed_raw.get("budget") if parsed_raw.get("budget") not in (None, "", 0) else det["budget"],
        "currency": str(parsed_raw.get("currency") or det["currency"]).upper(),
        "duration_hours": float(parsed_raw.get("duration_hours") or det["duration_hours"] or 5.0),
        "food_preference": str(parsed_raw.get("food_preference") or det["food_preference"]),
        "decoration_theme": str(parsed_raw.get("decoration_theme") or det["decoration_theme"]),
        "music_preference": str(parsed_raw.get("music_preference") or det["music_preference"]),
        "photography_preference": str(parsed_raw.get("photography_preference") or det["photography_preference"]),
        "additional_preferences": str(parsed_raw.get("additional_preferences") or cleaned_prompt),
    }

    # Explicit overrides from existing_fields win unconditionally when supplied
    for k in ("event_type", "event_date", "event_time", "location", "attendees", "budget", "title", "food_preference", "decoration_theme"):
        if existing.get(k) not in (None, ""):
            extracted[k] = existing[k]

    if extracted.get("budget") not in (None, ""):
        b_num = float(extracted["budget"])
        extracted["budget"] = max(MIN_EVENT_BUDGET_INR, min(MAX_EVENT_BUDGET_INR, round(b_num, 2)))
    if extracted.get("attendees") not in (None, ""):
        extracted["attendees"] = max(1, int(extracted["attendees"]))

    missing = detect_missing_fields(extracted)
    return {
        "extracted": extracted,
        "missing_fields": missing,
        "is_complete": len(missing) == 0,
        "ai_mode": ai_mode,
        "ai_provider": provider,
        "categories": EVENT_SELECTION_CATEGORIES,
    }


def _live_search_city_places(query: str, limit: int = 2) -> List[Dict[str, str]]:
    try:
        api_key = current_app.config.get("EXTERNAL_SEARCH_API_KEY", "")
    except RuntimeError:
        api_key = ""
    if not api_key:
        return []
    try:
        resp = requests.get(
            "https://serpapi.com/search.json",
            params={"q": query, "api_key": api_key, "num": limit},
            timeout=6,
        )
        resp.raise_for_status()
        out = []
        for item in (resp.json().get("organic_results") or [])[:limit]:
            out.append(
                {
                    "title": str(item.get("title") or "").strip(),
                    "snippet": str(item.get("snippet") or "").strip(),
                    "link": str(item.get("link") or "").strip(),
                }
            )
        return out
    except Exception as exc:
        logger.info("External search skipped for '%s': %s", query, exc)
        return []


def _image_for_service(section: str, event_type: str) -> str:
    low = (event_type or "").lower()
    if section == "venue":
        if "wedding" in low or "engagement" in low:
            return "/static/assets/images/wedding-stage.jpg"
        if "birthday" in low:
            return "/static/assets/images/birthday-party.jpg"
        if "college" in low:
            return "/static/assets/images/college-fest.jpg"
        if "corporate" in low:
            return "/static/assets/images/corporate-seminar.jpg"
        return "/static/assets/images/venue-hall.jpg"
    if section == "food":
        return "/static/assets/images/catering-buffet.jpg"
    if section == "decoration":
        if "wedding" in low or "engagement" in low:
            return "/static/assets/images/wedding-stage.jpg"
        return "/static/assets/images/event-decoration.jpg"
    if section == "music":
        return "/static/assets/images/music-concert.jpg"
    if section == "photography":
        if "corporate" in low:
            return "/static/assets/images/corporate-seminar.jpg"
        return "/static/assets/images/wedding-stage.jpg"
    return "/static/assets/images/venue-hall.jpg"


def _category_weight_profile(event_type: str) -> Dict[str, float]:
    low = str(event_type or "").lower()
    if "wedding" in low or "engagement" in low:
        return {"venue": 0.30, "food": 0.35, "decoration": 0.18, "music": 0.07, "photography": 0.10}
    if "anniversary" in low:
        return {"venue": 0.25, "food": 0.37, "decoration": 0.17, "music": 0.10, "photography": 0.11}
    if "birthday" in low:
        return {"venue": 0.21, "food": 0.36, "decoration": 0.20, "music": 0.13, "photography": 0.10}
    if "corporate" in low or "conference" in low or "seminar" in low or "workshop" in low:
        return {"venue": 0.34, "food": 0.31, "decoration": 0.12, "music": 0.13, "photography": 0.10}
    if "fest" in low or "hackathon" in low or "concert" in low:
        return {"venue": 0.27, "food": 0.24, "decoration": 0.15, "music": 0.24, "photography": 0.10}
    if "private" in low or "party" in low:
        return {"venue": 0.22, "food": 0.35, "decoration": 0.16, "music": 0.18, "photography": 0.09}
    return {"venue": 0.28, "food": 0.34, "decoration": 0.15, "music": 0.10, "photography": 0.10}


def _category_scale_bias(event_type: str) -> float:
    low = str(event_type or "").lower()
    if "wedding" in low:
        return 0.96
    if "corporate" in low or "conference" in low:
        return 0.91
    if "engagement" in low:
        return 0.89
    if "fest" in low or "concert" in low:
        return 0.93
    if "anniversary" in low:
        return 0.84
    if "birthday" in low:
        return 0.79
    if "private" in low or "party" in low:
        return 0.82
    return 0.86


def _compute_active_service_caps(
    total_budget: float,
    selected_services: List[str],
    active_addon_keys: Optional[List[str]] = None,
    event_type: str = "",
) -> Dict[str, float]:
    """Proportionally split total_budget across active YES services based on event_type so their sum never exceeds total_budget."""
    base_weights = _category_weight_profile(event_type)
    ordered = [k for k in ("venue", "food", "decoration", "music", "photography") if k in selected_services]
    addons = [ak for ak in (active_addon_keys or []) if ak]
    all_active = ordered + addons
    if not all_active:
        return {}

    total_w = sum(base_weights.get(k, 0.06) for k in all_active) or 1.0
    caps: Dict[str, float] = {}
    running = 0.0
    for idx, k in enumerate(all_active):
        w = base_weights.get(k, 0.06)
        if idx == len(all_active) - 1:
            caps[k] = round(max(1.0, total_budget - running), 2)
        else:
            val = math.floor(((total_budget * w) / total_w) * 100.0) / 100.0
            caps[k] = round(max(1.0, val), 2)
            running += caps[k]
    return caps


def _build_venue_options(summary: Dict[str, Any], seed_offset: int = 0, service_cap: Optional[float] = None) -> List[Dict[str, Any]]:
    city = str(summary.get("location") or "Hyderabad").strip()
    attendees = max(10, int(summary.get("attendees") or 100))
    budget = max(MIN_EVENT_BUDGET_INR, float(summary.get("budget") or 100000))
    currency = str(summary.get("currency") or "INR").upper()
    event_type = str(summary.get("event_type") or "Birthday Party")
    backend_type = _backend_type_for_display(event_type)
    mult = currency_multiplier(currency)
    tier = classify_budget_tier(budget, currency)
    target_venue_budget = float(service_cap) if service_cap is not None else round(budget * tier["venue_share"], 2)
    target_venue_budget = max(10.0, target_venue_budget)

    options: List[Dict[str, Any]] = []

    # Live external places if EXTERNAL_SEARCH_API_KEY is configured
    live_places = _live_search_city_places(f"{event_type} banquet hall venue in {city}", limit=2)
    for idx, lp in enumerate(live_places):
        map_meta = _map_urls_for_location(lp["title"], city)
        est = round(min(target_venue_budget * (0.78 + idx * 0.14), target_venue_budget), 2)
        options.append(
            {
                "id": f"venue_live_{idx + 1}",
                "name": lp["title"][:90],
                "location": city,
                "city": city,
                "capacity": max(attendees + 30, 150),
                "facilities": ["Banquet Hall", "Guest Seating", "Lighting & Power", "Parking"],
                "estimated_price": est,
                "price_label": "Estimated Market Range (Contact for Quote)",
                "rating": "Web Listing",
                "contact_info": lp["link"] or "See listing link for contact",
                "image_url": _image_for_service("venue", event_type),
                "map_url": map_meta["maps_search_url"],
                "map_embed_url": map_meta["osm_embed_url"],
                "availability_status": "Live Web Listing (Verify Dates Directly)",
                "is_over_budget": est > target_venue_budget * 1.001,
                "is_demo": False,
                "source": "external_search",
            }
        )

    # Sample catalog venues calibrated to event_type, attendees & strict budget cap
    scored = []
    scale_factors = [0.64, 0.78, 0.90, 0.98]
    bias = _category_scale_bias(event_type)
    low_ev = event_type.lower()
    for idx, v in enumerate(DEMO_VENUES_CATALOG):
        raw_est = round(v["base_price"] * mult, 2)
        if raw_est > target_venue_budget:
            scaled_est = round(max(10.0, target_venue_budget * scale_factors[idx % len(scale_factors)] * bias), 2)
        else:
            scaled_est = raw_est
        fit_bonus = 60 if backend_type in v["supported_types"] else 0
        if ("wedding" in low_ev or "anniversary" in low_ev or "engagement" in low_ev) and "cowork" in v["name"].lower():
            fit_bonus -= 50
        if ("anniversary" in low_ev or "birthday" in low_ev) and "skyline" in v["name"].lower():
            fit_bonus += 25
        if ("wedding" in low_ev or "engagement" in low_ev) and ("emerald crown" in v["name"].lower() or "palace" in v["name"].lower()):
            fit_bonus += 30
        if ("corporate" in low_ev or "conference" in low_ev) and ("nexus" in v["name"].lower() or "grand meridian" in v["name"].lower()):
            fit_bonus += 30
        cap_diff = abs(v["capacity"] - attendees)
        scored.append((-(fit_bonus) + cap_diff / 100.0 + scaled_est / max(budget, 1.0), idx, v, min(scaled_est, target_venue_budget)))

    scored.sort(key=lambda t: t[0])
    if seed_offset:
        scored = scored[seed_offset % len(scored):] + scored[: seed_offset % len(scored)]

    imgs = [
        _image_for_service("venue", event_type),
        "/static/assets/images/venue-hall.jpg",
        "/static/assets/images/wedding-stage.jpg",
        "/static/assets/images/corporate-seminar.jpg",
    ]
    for i, (_, idx, v, est) in enumerate(scored[:4]):
        vid = f"venue_sample_{idx}_{seed_offset}"
        map_meta = _map_urls_for_location(v["name"], city)
        cap = max(v["capacity"], attendees)
        options.append(
            {
                "id": vid,
                "name": f"{v['name']} ({city})",
                "location": f"{v['city_hint']}, {city}",
                "city": city,
                "capacity": cap,
                "facilities": list(v["facilities"]),
                "estimated_price": round(est, 2),
                "price_label": "Estimated Price (Not a Confirmed Quotation)",
                "rating": f"Sample Estimate ★ {4.4 + (i % 4) * 0.1:.1f}",
                "contact_info": "Demo Catalog Listing (Unverified Contact)",
                "image_url": imgs[i % len(imgs)],
                "map_url": map_meta["maps_search_url"],
                "map_embed_url": map_meta["osm_embed_url"],
                "availability_status": "Estimate Only — Availability Unverified",
                "is_over_budget": est > budget * 0.42,
                "is_demo": True,
                "source": "demo_catalog",
            }
        )

    options.sort(key=lambda o: (o["is_demo"], o["estimated_price"]))
    return options[:4]


INDIAN_WEDDING_FOOD_CATALOG = [
    ("welcome_drinks", "A. Welcome Drinks", ["Fresh Lime Juice", "Mango Juice", "Badam Milk", "Rose Milk", "Fruit Punch", "Buttermilk", "Soft Drinks"]),
    ("starters_veg", "B. Starters – Vegetarian", ["Veg Manchuria", "Gobi Manchuria", "Paneer Tikka", "Crispy Corn", "Spring Rolls", "Baby Corn Fry", "Veg Kebabs"]),
    ("starters_nonveg", "C. Starters – Non-Vegetarian", ["Chicken 65", "Chicken Manchuria", "Chicken Tikka", "Chicken Lollipop", "Fish Fry", "Apollo Fish", "Prawns Fry"]),
    ("main_veg", "D. Main Course – Vegetarian", ["Paneer Butter Masala", "Kadai Paneer", "Dal Tadka", "Mixed Vegetable Curry", "Chole Masala", "Mushroom Curry", "Aloo Gobi"]),
    ("main_nonveg", "E. Main Course – Non-Vegetarian", ["Chicken Curry", "Butter Chicken", "Mutton Curry", "Fish Curry", "Egg Curry"]),
    ("rice_biryani", "F. Rice & Biryani", ["Steamed Rice", "Jeera Rice", "Veg Biryani", "Chicken Biryani", "Mutton Biryani", "Fried Rice", "Pulao"]),
    ("indian_breads", "G. Indian Breads", ["Chapati", "Butter Naan", "Garlic Naan", "Tandoori Roti", "Poori", "Paratha"]),
    ("sweets_desserts", "H. Sweets & Desserts", ["Gulab Jamun", "Rasmalai", "Double Ka Meetha", "Qubani Ka Meetha", "Payasam", "Kheer", "Jalebi", "Ice Cream", "Cakes"]),
    ("live_counters", "I. Live Food Counters", ["Dosa Counter", "Pani Puri", "Chaat Counter", "Chinese Counter", "Pasta Counter", "Tandoori Counter", "Live Jalebi Counter"]),
    ("accompaniments", "J. Accompaniments", ["Papad", "Pickle", "Raita", "Salad", "Chutneys"]),
]

PER_PLATE_PRESETS = [150, 200, 250, 300, 350, 400, 500]


def _flatten_food_categories(selected_categories: Dict[str, List[str]]) -> List[str]:
    seen = set()
    items = []
    for cat_key, _, _ in INDIAN_WEDDING_FOOD_CATALOG:
        for dish in (selected_categories.get(cat_key) or []):
            clean = str(dish).strip()
            if clean and clean.lower() not in seen:
                seen.add(clean.lower())
                items.append(clean)
    return items


def _build_food_options(
    summary: Dict[str, Any],
    food_preference: str,
    seed_offset: int = 0,
    service_cap: Optional[float] = None,
) -> Dict[str, Any]:
    attendees = max(1, int(summary.get("attendees") or 100))
    budget = max(MIN_EVENT_BUDGET_INR, float(summary.get("budget") or 100000))
    city = str(summary.get("location") or "Hyderabad").strip()
    catering_cap = float(service_cap) if service_cap is not None else max(10.0, round(budget * 0.34, 2))
    catering_cap = max(10.0, catering_cap)
    bias = _category_scale_bias(str(summary.get("event_type") or ""))
    effective_cap = max(10.0, round(catering_cap * bias, 2))
    # Keep per-plate rates strictly within allocated effective_cap (<= catering_cap total across guests)
    raw_max_plate = effective_cap / max(attendees, 1)
    max_plate = max(1.0, float(int(raw_max_plate))) if raw_max_plate >= 5.0 else round(max(1.0, raw_max_plate), 2)

    restaurant_catalog = [
        {
            "id": f"rest_1_{seed_offset}",
            "name": "Paradise Grand Catering & Kitchen",
            "cuisine_type": "Veg & Non-Veg • Hyderabadi & North Indian",
            "manager_name": "Rajesh Khanna",
            "phone_number": "+91 98490 45120",
            "email": "catering@paradisekitchen-demo.example",
            "branch_address": f"MG Road Culinary Hub, {city}",
            "specialty": "Royal Dum Biryani, Kebabs, Paneer Gravies & Signature Desserts",
            "signature_dishes": ["Hyderabadi Dum Biryani", "Paneer Butter Masala", "Butter Chicken", "Double Ka Meetha", "Live Chaat Counter"],
            "staff_setup": "18 Uniformed Stewards • Complete Buffet Chafing Dishes & Porcelain Crockery",
            "experience": "14+ Years Event Catering",
            "service_hours": "07:00 AM – 11:30 PM",
            "capacity_range": "50 – 2,500 Guests",
            "rating": "Sample Partner ★ 4.8",
            "plate_mult": 0.92,
            "combos": [
                ("Classic Dum Biryani Combo", 0.78, ["Fresh Lime Juice", "Paneer Tikka", "Chicken 65", "Hyderabadi Dum Biryani", "Mirchi Ka Salan & Raita", "Gulab Jamun"]),
                ("Royal Mughlai Feast Combo", 0.90, ["Badam Milk", "Paneer Tikka", "Chicken 65", "Paneer Butter Masala", "Butter Chicken", "Hyderabadi Dum Biryani", "Butter Naan", "Double Ka Meetha", "Ice Cream"]),
                ("Grand Nizam Banquet Combo", 1.00, ["Rose Milk & Mocktails", "Paneer Tikka & Crispy Corn", "Chicken 65 & Apollo Fish", "Paneer Butter Masala", "Mutton Curry", "Hyderabadi Dum Biryani & Jeera Rice", "Butter Naan & Garlic Naan", "Live Chaat Counter", "Double Ka Meetha & Rasmalai", "Ice Cream"]),
            ],
        },
        {
            "id": f"rest_2_{seed_offset}",
            "name": "Minerva Dakshin Feast Caterers",
            "cuisine_type": "Pure Vegetarian • South & North Indian",
            "manager_name": "Srinivas Rao",
            "phone_number": "+91 98482 33219",
            "email": "events@minervadakshin-demo.example",
            "branch_address": f"Banjara Central Arcade, {city}",
            "specialty": "Traditional Banana-Leaf Feast, Jain Counters & Live Dosa Stations",
            "signature_dishes": ["Paneer Tikka", "Veg Dum Biryani", "Dal Makhani", "Live Dosa Counter", "Gulab Jamun & Rasmalai"],
            "staff_setup": "14 Dedicated Servers • Traditional Brassware & Pure-Veg Kitchen Setup",
            "experience": "18+ Years Event Catering",
            "service_hours": "06:30 AM – 11:00 PM",
            "capacity_range": "40 – 2,000 Guests",
            "rating": "Sample Partner ★ 4.7",
            "plate_mult": 0.85,
            "combos": [
                ("Classic Dakshin Veg Combo", 0.76, ["Buttermilk", "Crispy Corn", "Dal Tadka", "Aloo Gobi", "Veg Biryani & Steamed Rice", "Chapati & Poori", "Payasam", "Papad & Raita"]),
                ("Royal Vegetarian Celebration Combo", 0.90, ["Rose Milk & Fresh Lime Juice", "Paneer Tikka & Veg Manchuria", "Paneer Butter Masala", "Dal Makhani", "Veg Dum Biryani", "Butter Naan", "Live Dosa Counter", "Gulab Jamun & Rasmalai", "Papad & Salad"]),
                ("Grand Banana-Leaf & Live Counter Combo", 1.00, ["Badam Milk & Fruit Punch", "Paneer Tikka, Gobi Manchuria & Spring Rolls", "Kadai Paneer & Chole Masala", "Veg Dum Biryani & Jeera Rice", "Garlic Naan & Tandoori Roti", "Live Dosa & Pani Puri Counters", "Qubani Ka Meetha & Ice Cream"]),
            ],
        },
        {
            "id": f"rest_3_{seed_offset}",
            "name": "Taj Darbar Heritage Banquet Catering",
            "cuisine_type": "Gourmet Multi-Cuisine • Live Counters",
            "manager_name": "Imran Siddiqui",
            "phone_number": "+91 97015 62844",
            "email": "bookings@tajdarbarcatering-demo.example",
            "branch_address": f"Tank Bund Heritage Lane, {city}",
            "specialty": "Luxury Live Grill, Mughlai Curries, Oriental Wok & Artisan Desserts",
            "signature_dishes": ["Chicken 65", "Mutton Rogan Josh", "Kadai Paneer", "Garlic Naan", "Live Jalebi & Ice Cream Counter"],
            "staff_setup": "24 Hospitality Crew & Master Chefs • Live Counters & Silver Platter Service",
            "experience": "12+ Years Event Catering",
            "service_hours": "08:00 AM – 12:00 AM",
            "capacity_range": "100 – 4,000 Guests",
            "rating": "Sample Partner ★ 4.9",
            "plate_mult": 1.00,
            "combos": [
                ("Classic Darbar Buffet Combo", 0.78, ["Fruit Punch", "Veg Kebabs", "Chicken Tikka", "Kadai Paneer", "Chicken Curry", "Jeera Rice & Chicken Biryani", "Tandoori Roti", "Gulab Jamun"]),
                ("Royal Heritage Multi-Cuisine Combo", 0.90, ["Mango Juice & Mocktails", "Paneer Tikka", "Chicken 65", "Kadai Paneer", "Mutton Rogan Josh", "Hyderabadi Biryani & Fried Rice", "Garlic Naan", "Live Pasta Counter", "Live Jalebi & Ice Cream Counter"]),
                ("Imperial Grand Gala Combo", 1.00, ["Welcome Mocktail Bar", "Crispy Corn, Paneer Tikka & Spring Rolls", "Chicken 65, Prawns Fry & Chicken Lollipop", "Paneer Butter Masala & Mutton Rogan Josh", "Mutton Biryani & Veg Biryani", "Butter Naan & Garlic Naan", "Live Grill, Chaat & Jalebi Counters", "Rasmalai & Gelato"]),
            ],
        },
        {
            "id": f"rest_4_{seed_offset}",
            "name": "Bikanervala Festive Sweets & Catering",
            "cuisine_type": "Pure Veg • North Indian & Chaat Specialists",
            "manager_name": "Anil Agarwal",
            "phone_number": "+91 99123 78450",
            "email": "festive@bikanercatering-demo.example",
            "branch_address": f"Hi-Tech Plaza Road, {city}",
            "specialty": "Value Family Buffets, Street Chaat Counters & Fresh Festive Mithai",
            "signature_dishes": ["Pani Puri & Chaat Counter", "Crispy Corn", "Chole & Kulcha", "Jeera Rice & Dal Tadka", "Hot Jalebi & Kaju Katli"],
            "staff_setup": "12 Serving Assistants • Standard Steel & Melamine Buffet Setup",
            "experience": "20+ Years Event Catering",
            "service_hours": "07:00 AM – 11:00 PM",
            "capacity_range": "30 – 1,500 Guests",
            "rating": "Sample Partner ★ 4.6",
            "plate_mult": 0.72,
            "combos": [
                ("Family Chaat & Snacks Combo", 0.75, ["Fresh Lime Juice", "Pani Puri & Chaat Counter", "Crispy Corn", "Chole & Kulcha", "Jeera Rice & Dal Tadka", "Hot Jalebi", "Papad & Pickle"]),
                ("Festive Mithai Celebration Combo", 0.90, ["Badam Milk & Lassi", "Veg Manchuria & Paneer Tikka", "Paneer Butter Masala & Dal Tadka", "Chole Masala & Kulcha", "Pulao", "Tandoori Roti & Butter Naan", "Pani Puri Counter", "Kaju Katli & Hot Jalebi"]),
                ("Grand Rajasthani & North Indian Combo", 1.00, ["Rose Milk & Masala Chaas", "Crispy Corn, Spring Rolls & Paneer Tikka", "Kadai Paneer & Dal Makhani", "Veg Biryani & Jeera Rice", "Butter Naan & Paratha", "Live Chaat, Dosa & Jalebi Counters", "Rasmalai, Kaju Katli & Ice Cream"]),
            ],
        },
    ]

    options = []
    for item in restaurant_catalog:
        rest_max_plate = max(1.0, min(max_plate, math.floor(max_plate * item["plate_mult"] * 100.0) / 100.0))
        if rest_max_plate >= 5.0:
            rest_max_plate = float(int(rest_max_plate))
        combos = []
        for c_idx, (c_name, c_mult, c_items) in enumerate(item["combos"], start=1):
            c_raw = rest_max_plate * c_mult
            c_plate = float(int(c_raw)) if c_raw >= 5.0 else round(c_raw, 2)
            c_plate = max(1.0, min(c_plate, max_plate))
            combos.append(
                {
                    "id": f"{item['id']}_combo_{c_idx}",
                    "name": c_name,
                    "price_per_plate": c_plate,
                    "items": c_items,
                }
            )
        default_combo = combos[1]
        est_total = round(min(catering_cap, default_combo["price_per_plate"] * attendees), 2)
        options.append(
            {
                "id": item["id"],
                "name": item["name"],
                "cuisine_type": item["cuisine_type"],
                "manager_name": item["manager_name"],
                "phone_number": item["phone_number"],
                "email": item["email"],
                "branch_address": item["branch_address"],
                "specialty": item["specialty"],
                "signature_dishes": item["signature_dishes"],
                "combos": combos,
                "staff_setup": item["staff_setup"],
                "experience": item["experience"],
                "service_hours": item["service_hours"],
                "capacity_range": item["capacity_range"],
                "rating": item["rating"],
                "price_per_plate": default_combo["price_per_plate"],
                "estimated_cost": est_total,
                "is_demo": True,
            }
        )

    selected = options[0]
    ev_low = str(summary.get("event_type") or "").lower()
    if "anniversary" in ev_low or "corporate" in ev_low:
        selected = options[1]
    elif "wedding" in ev_low or "engagement" in ev_low:
        selected = options[2]
    elif "birthday" in ev_low or "fest" in ev_low:
        selected = options[3]
    default_combo = selected["combos"][1]
    return {
        "preference": food_preference or "Both Vegetarian and Non-Vegetarian",
        "custom_preference_note": "",
        "price_per_plate": default_combo["price_per_plate"],
        "selected_combo_id": default_combo["id"],
        "selected_combo_name": default_combo["name"],
        "is_custom_per_plate": False,
        "guest_count": attendees,
        "estimated_cost": selected["estimated_cost"],
        "custom_menu": list(default_combo["items"]),
        "options": options,
        "selected_id": selected["id"],
    }


def _build_decoration_options(
    summary: Dict[str, Any],
    theme: str,
    seed_offset: int = 0,
    service_cap: Optional[float] = None,
) -> Dict[str, Any]:
    budget = max(MIN_EVENT_BUDGET_INR, float(summary.get("budget") or 100000))
    city = str(summary.get("location") or "Hyderabad").strip()
    event_type = str(summary.get("event_type") or "Birthday Party")
    decor_cap = max(10.0, float(service_cap) if service_cap is not None else round(budget * 0.16, 2))
    decor_cap = max(10.0, round(decor_cap * _category_scale_bias(event_type), 2))

    stage_options = [
        "Royal Blue & Cyan LED Halo Stage with Custom Name Board",
        "Grand Floral Archway & Warm Fairy-Light Backdrop",
        "Sleek Minimalist Podium & Accent Uplighting Setup",
        "Themed Canopy Tent Pavilion & Photo Booth Tunnel",
    ]
    seating_options = [
        "Banquet Round Tables with Draped Covers",
        "Cocktail Lounge Clusters + VIP Sofa Zone",
        "Theater Row Seating with Center Aisle",
        "Garden Canopy Tent with Mixed Lounge & Dining",
    ]

    vendors = [
        {
            "id": f"decor_1_{seed_offset}",
            "name": f"Aurora Tent House & Floral Studios ({city})",
            "style": theme,
            "stage_option": stage_options[0],
            "seating_option": seating_options[0],
            "estimated_cost": round(decor_cap * 0.86, 2),
            "description": f"Complete waterproof canopy tent, stage truss backdrop, entrance arch & ambient lighting tailored for {event_type}.",
            "contact_info": "Demo Catalog Listing (Unverified)",
            "image_url": _image_for_service("decoration", event_type),
            "is_demo": True,
        },
        {
            "id": f"decor_2_{seed_offset}",
            "name": f"Velvet & Bloom Event Decorators ({city})",
            "style": "Grand Floral & Pastel Lights",
            "stage_option": stage_options[1],
            "seating_option": seating_options[1],
            "estimated_cost": round(decor_cap * 1.00, 2),
            "description": "Designer floral walls, balloon/neon arches, table centerpieces & welcome selfie corner.",
            "contact_info": "Demo Catalog Listing (Unverified)",
            "image_url": "/static/assets/images/event-decoration.jpg",
            "is_demo": True,
        },
        {
            "id": f"decor_3_{seed_offset}",
            "name": f"Shubh Shamiyana & Stageworks ({city})",
            "style": "Budget Smart Canopy & Clean Backdrops",
            "stage_option": stage_options[2],
            "seating_option": seating_options[2],
            "estimated_cost": round(decor_cap * 0.68, 2),
            "description": "Reliable tent house seating, carpets, cooling fans/misters, and crisp printed event backdrop.",
            "contact_info": "Demo Catalog Listing (Unverified)",
            "image_url": "/static/assets/images/birthday-party.jpg",
            "is_demo": True,
        },
    ]
    if seed_offset % 2 == 1:
        vendors = [vendors[1], vendors[2], vendors[0]]

    ev_low = event_type.lower()
    default_idx = 0
    if "anniversary" in ev_low or "engagement" in ev_low:
        default_idx = 1
    elif "birthday" in ev_low or "corporate" in ev_low:
        default_idx = 2

    return {
        "selected_style": theme,
        "selected_stage": stage_options[default_idx % len(stage_options)],
        "selected_seating": seating_options[default_idx % len(seating_options)],
        "stage_options": stage_options,
        "seating_options": seating_options,
        "options": vendors,
        "selected_id": vendors[default_idx]["id"],
    }


def _build_music_options(
    summary: Dict[str, Any],
    music_pref: str,
    seed_offset: int = 0,
    service_cap: Optional[float] = None,
) -> Dict[str, Any]:
    budget = max(MIN_EVENT_BUDGET_INR, float(summary.get("budget") or 100000))
    city = str(summary.get("location") or "Hyderabad").strip()
    event_type = str(summary.get("event_type") or "Birthday Party")
    music_cap = max(10.0, float(service_cap) if service_cap is not None else round(budget * 0.10, 2))

    def _make_instruments(base_total: float, specs: List[tuple]) -> List[Dict[str, Any]]:
        weights = sum(s[2] for s in specs) or 1.0
        items = []
        running = 0.0
        for idx, (iname, icat, w) in enumerate(specs):
            if idx == len(specs) - 1:
                pay = round(max(1.0, base_total - running), 2)
            else:
                pay = round(max(1.0, (base_total * w) / weights), 2)
                running += pay
            items.append({"name": iname, "category": icat, "payment": pay})
        return items

    catalog = [
        {
            "id": f"music_1_{seed_offset}",
            "name": f"PulseBeat Pro DJ & Sound Crew ({city})",
            "entertainment_type": music_pref or "Pro DJ & Club Sound",
            "manager_name": "Vikramaditya Mehta",
            "phone_number": "+91 98491 77210",
            "email": "bookings@pulsebeatdj-demo.example",
            "studio_address": f"Jubilee Sound Studio, {city}",
            "experience": "11+ Years DJ & Live Event Audio",
            "service_hours": "09:00 AM – 11:30 PM",
            "crew_setup": "Lead DJ + 2 Audio Engineers + Lighting Technician",
            "rating": "Sample Partner ★ 4.9",
            "description": f"Curated {event_type} mixes, Pioneer club console, active PA speakers, wireless mics & LED dance floor wash.",
            "team_mult": 0.88,
            "packages": [
                ("Essential DJ & Dual PA Setup", 0.72, [
                    ("Pioneer DDJ Console & Laptop Rig", "DJ Deck", 0.28),
                    ("Dual 1500W Active PA Speakers + Stands", "Main Sound", 0.30),
                    ("2 UHF Wireless Handheld Microphones", "Mics", 0.14),
                    ("4 LED Par Wash Floor Lights", "Lighting", 0.16),
                    ("Sound Engineer & On-Site Setup", "Crew", 0.12),
                ]),
                ("Pro DJ, Subwoofers & LED Dance Rig", 0.88, [
                    ("Pioneer CDJ-3000 Pro DJ Console + Mixer", "DJ Deck", 0.26),
                    ("Dual 2000W Line-Array Top Speakers", "Main Sound", 0.22),
                    ("Dual 18-inch High-Bass Subwoofers", "Bass Sub", 0.18),
                    ("3 Wireless Mics + Lapel Presenter Mic", "Mics", 0.10),
                    ("6 Moving-Head Beam Lights + Smoke/Haze", "Stage Lights", 0.14),
                    ("Lead DJ & 2 Audio/Light Technicians", "Crew", 0.10),
                ]),
                ("Concert Truss, Cold Sparks & Full Club Rig", 1.00, [
                    ("Pioneer CDJ-3000 Club Console + Backup Deck", "DJ Deck", 0.22),
                    ("4 Line-Array PA Tops + 4 Dual Bass Bins", "Main Sound", 0.26),
                    ("8 Moving-Head Spotlights + Truss Rigging", "Truss Lights", 0.20),
                    ("Cold Sparklers + CO2 Jet Effects", "FX Gear", 0.12),
                    ("4 UHF Wireless Mics + Stage Monitors", "Mics", 0.10),
                    ("Senior DJ + 3 Audio & Lighting Crew", "Crew", 0.10),
                ]),
            ],
        },
        {
            "id": f"music_2_{seed_offset}",
            "name": f"Harmonic Vibes Live Band & Emcee ({city})",
            "entertainment_type": "Live Acoustic / Bollywood Band + Host",
            "manager_name": "Neha Sharma",
            "phone_number": "+91 97045 81320",
            "email": "events@harmonicvibes-demo.example",
            "studio_address": f"Banjara Acoustic Loft, {city}",
            "experience": "9+ Years Live Bands & Stage Hosting",
            "service_hours": "10:00 AM – 11:00 PM",
            "crew_setup": "4-Piece Live Musicians + Emcee Host + Sound Tech",
            "rating": "Sample Partner ★ 4.8",
            "description": "Live vocalists, acoustic/electric guitars, percussion, keyboard & interactive crowd Emcee for weddings & parties.",
            "team_mult": 1.00,
            "packages": [
                ("Acoustic Duo + Emcee Host Setup", 0.72, [
                    ("Lead Vocalist & Acoustic Guitarist", "Artists", 0.34),
                    ("Cajon / Percussion Kit + Mic Stands", "Instruments", 0.20),
                    ("12-Channel Digital Mixer + Monitor Wedge", "Audio Console", 0.18),
                    ("Compact 1500W PA Pair + Warm Stage Wash", "PA & Lights", 0.16),
                    ("Interactive Emcee & Games Hosting", "Emcee", 0.12),
                ]),
                ("4-Piece Live Fusion Band + Full PA", 0.88, [
                    ("Lead Male & Female Vocalists", "Vocalists", 0.24),
                    ("Electric Lead Guitar + Bass Guitar Rig", "String Instruments", 0.20),
                    ("Electronic Drum Pad / Acoustic Drum Kit", "Percussion", 0.18),
                    ("Yamaha 88-Key Synthesizer Workstation", "Keyboard", 0.14),
                    ("24-Channel Soundboard + Stage Monitors", "Audio Console", 0.14),
                    ("Emcee Host & Dedicated Sound Engineer", "Crew", 0.10),
                ]),
                ("Grand 6-Piece Bollywood Show & Percussion", 1.00, [
                    ("Full 6-Piece Live Band + Brass Section", "Full Ensemble", 0.32),
                    ("Dhol Players & Electronic Percussion Rig", "Percussion", 0.16),
                    ("Roland Workstation Keyboard & Grand Synth", "Keyboard", 0.14),
                    ("Digital Mixing Console + In-Ear Monitors", "Audio Console", 0.16),
                    ("Concert PA Array + Moving-Head Stage Lights", "PA & Lights", 0.12),
                    ("Celebrity Emcee & 3 Backstage Crew", "Crew", 0.10),
                ]),
            ],
        },
        {
            "id": f"music_3_{seed_offset}",
            "name": f"SonicLite Compact PA & Karaoke ({city})",
            "entertainment_type": "Compact Sound System + Karaoke & Emcee",
            "manager_name": "Karthik Nair",
            "phone_number": "+91 99852 60418",
            "email": "desk@soniclitepa-demo.example",
            "studio_address": f"Madhapur Audio Hub, {city}",
            "experience": "8+ Years Corporate AV & Karaoke Events",
            "service_hours": "07:00 AM – 10:30 PM",
            "crew_setup": "Audio Operator + On-Site Setup Crew",
            "rating": "Sample Partner ★ 4.6",
            "description": "Budget-smart high-clarity PA system, wireless mics, karaoke screen & seamless Bluetooth/USB playback.",
            "team_mult": 0.68,
            "packages": [
                ("Smart PA & Twin Wireless Mic Pack", 0.72, [
                    ("Dual 1200W JBL Powered PA Speakers", "Speakers", 0.36),
                    ("Twin Wireless Handheld Microphones", "Mics", 0.24),
                    ("8-Channel Bluetooth & USB Mixing Desk", "Mixer", 0.22),
                    ("Delivery, Cabling & Sound Operator", "Crew", 0.18),
                ]),
                ("Karaoke Party & Ambient Music Rig", 0.88, [
                    ("40-inch Karaoke Lyric Display + Stand", "Karaoke Rig", 0.22),
                    ("Dual 1500W Speakers + 1 Compact Subwoofer", "PA System", 0.34),
                    ("3 Wireless Karaoke Mics + Reverb Effects", "Mics", 0.20),
                    ("Compact Mixer + Ambient Disco Ball Wash", "Mixer & FX", 0.14),
                    ("Dedicated Karaoke VJ / Sound Operator", "Crew", 0.10),
                ]),
                ("Conference + Evening Party Dual AV Setup", 1.00, [
                    ("4 Active PA Speakers (Indoor + Lawn Split)", "Speakers", 0.32),
                    ("2 Podium Mics + 4 Handheld Wireless Mics", "Mics", 0.24),
                    ("16-Channel Digital Sound Console", "Mixer", 0.20),
                    ("DJ Controller + Party Uplights Package", "DJ & Lights", 0.14),
                    ("2 Technicians Throughout Event", "Crew", 0.10),
                ]),
            ],
        },
        {
            "id": f"music_4_{seed_offset}",
            "name": f"Raga & Symphony Fusion Ensemble ({city})",
            "entertainment_type": "Classical Shehnai, Sitar, Violin & Instrumental",
            "manager_name": "Rohan Kapoor",
            "phone_number": "+91 98664 19530",
            "email": "concierge@ragasymphony-demo.example",
            "studio_address": f"Film Nagar Ensemble Stage, {city}",
            "experience": "15+ Years Royal Wedding & Classical Sets",
            "service_hours": "06:30 AM – 11:00 PM",
            "crew_setup": "Classical Instrumentalists + Acoustic Mic Engineer",
            "rating": "Sample Partner ★ 4.8",
            "description": "Elegant live instrumental ensemble featuring Violin, Flute, Sitar, Tabla & Shehnai with subtle acoustic amplification.",
            "team_mult": 0.94,
            "packages": [
                ("Welcome Instrumental Duo (Flute & Tabla)", 0.72, [
                    ("Classical Bansuri Flute Maestro", "Wind Instrument", 0.34),
                    ("Tabla & Percussion Accompaniment", "Percussion", 0.28),
                    ("Condenser Instrument Mics + Mini Mixer", "Acoustic Mics", 0.22),
                    ("Acoustic Floor Monitor & Setup", "Sound", 0.16),
                ]),
                ("Royal Wedding Quartet (Sitar, Violin, Tabla, Shehnai)", 0.88, [
                    ("Sitar & Acoustic Violin Duet", "String Instruments", 0.32),
                    ("Traditional Shehnai & Mangala Vadya", "Wind Instrument", 0.24),
                    ("Tabla & Dholak Rhythm Section", "Percussion", 0.18),
                    ("Multi-Mic Acoustic Console + Warm Stage Amps", "Audio Console", 0.16),
                    ("Sound Technician & Attire Setup", "Crew", 0.10),
                ]),
                ("Grand Symphony & Sufi Qawwali Night", 1.00, [
                    ("Harmonium, Santoor, Sitar & Violin Ensemble", "Classical Rig", 0.30),
                    ("Sufi Vocalists + Dholak & Tabla Group", "Vocals & Rhythm", 0.28),
                    ("Grand Acoustic PA + Stage Monitoring", "Sound", 0.22),
                    ("Warm Amber Uplights + Carpets/Diwan Stage", "Ambience", 0.10),
                    ("Lead Sound Engineer & Stage Manager", "Crew", 0.10),
                ]),
            ],
        },
    ]

    options = []
    for item in catalog:
        team_cap = round(max(10.0, music_cap * item["team_mult"]), 2)
        built_pkgs = []
        for p_idx, (p_name, p_mult, inst_specs) in enumerate(item["packages"], start=1):
            pkg_total = round(min(music_cap, max(10.0, team_cap * p_mult)), 2)
            instruments = _make_instruments(pkg_total, inst_specs)
            built_pkgs.append(
                {
                    "id": f"{item['id']}_pkg_{p_idx}",
                    "name": p_name,
                    "price": round(sum(i["payment"] for i in instruments), 2),
                    "instruments": instruments,
                }
            )
        default_pkg = built_pkgs[1]
        options.append(
            {
                "id": item["id"],
                "name": item["name"],
                "entertainment_type": item["entertainment_type"],
                "manager_name": item["manager_name"],
                "phone_number": item["phone_number"],
                "email": item["email"],
                "studio_address": item["studio_address"],
                "experience": item["experience"],
                "service_hours": item["service_hours"],
                "crew_setup": item["crew_setup"],
                "rating": item["rating"],
                "estimated_cost": default_pkg["price"],
                "description": item["description"],
                "packages": built_pkgs,
                "contact_info": f"{item['manager_name']} • {item['phone_number']}",
                "image_url": "/static/assets/images/music-concert.jpg",
                "is_demo": True,
            }
        )

    if seed_offset % 2 == 1:
        options = [options[1], options[0], options[2], options[3]]

    ev_low = event_type.lower()
    sel_team = options[0]
    if "anniversary" in ev_low or "engagement" in ev_low:
        sel_team = options[1]
    elif "corporate" in ev_low or "conference" in ev_low:
        sel_team = options[2]
    elif "wedding" in ev_low:
        sel_team = options[3]
    sel_pkg = sel_team["packages"][1]
    return {
        "arrangement_note": f"Recommended for {event_type}: {music_pref} with smooth acoustic balance during dining.",
        "options": options,
        "selected_id": sel_team["id"],
        "selected_package_id": sel_pkg["id"],
        "selected_package_name": sel_pkg["name"],
        "duration_hours": 5,
        "estimated_cost": sel_pkg["price"],
        "instruments": list(sel_pkg["instruments"]),
    }


def _build_photo_options(
    summary: Dict[str, Any],
    photo_pref: str,
    seed_offset: int = 0,
    service_cap: Optional[float] = None,
) -> Dict[str, Any]:
    budget = max(MIN_EVENT_BUDGET_INR, float(summary.get("budget") or 100000))
    city = str(summary.get("location") or "Hyderabad").strip()
    event_type = str(summary.get("event_type") or "Birthday Party")
    photo_cap = max(10.0, float(service_cap) if service_cap is not None else round(budget * 0.10, 2))

    def _make_deliverables(base_total: float, specs: List[tuple]) -> List[Dict[str, Any]]:
        weights = sum(s[2] for s in specs) or 1.0
        items = []
        running = 0.0
        for idx, (dname, dcat, w) in enumerate(specs):
            if idx == len(specs) - 1:
                pay = round(max(1.0, base_total - running), 2)
            else:
                pay = round(max(1.0, (base_total * w) / weights), 2)
                running += pay
            items.append({"name": dname, "category": dcat, "payment": pay})
        return items

    catalog = [
        {
            "id": f"photo_1_{seed_offset}",
            "name": f"Lumiere Candid Studio ({city})",
            "specialty": photo_pref or "Candid Storytelling & Highlight Reels",
            "manager_name": "Arjun Malhotra",
            "phone_number": "+91 98495 22180",
            "email": "bookings@lumierecandid-demo.example",
            "studio_address": f"Jubilee Lens Loft, {city}",
            "experience": "10+ Years Candid & Editorial Events",
            "service_hours": "07:00 AM – 11:30 PM",
            "crew_setup": "1 Lead Candid Photographer + 1 Reels Videographer",
            "delivery_timeline": "48-Hour Preview + 10-Day Full Digital Gallery",
            "rating": "Sample Partner ★ 4.8",
            "description": "Natural candid moments, color-graded digital gallery, and vertical + widescreen highlight reels.",
            "team_mult": 0.86,
            "packages": [
                ("Candid Stills & Fast Cloud Gallery", 0.75, [
                    ("Lead Candid DSLR Photographer (5 Hrs)", "Photography", 0.42),
                    ("Sony Full-Frame Prime Lens Kit & Flash Rig", "Camera Gear", 0.24),
                    ("250+ Edited High-Res Digital Photos", "Editing & Gallery", 0.22),
                    ("48-Hour Cloud Link & Stage Portraits", "Delivery", 0.12),
                ]),
                ("Candid Photo + Highlight Reel (2 Crew)", 0.90, [
                    ("Lead Candid Photographer + Videographer", "2-Person Crew", 0.34),
                    ("3-Minute Cinematic & Instagram Reels Cut", "Video Editing", 0.24),
                    ("Full Digital Stills + Family Group Portraits", "Photography", 0.22),
                    ("Gimbal Stabilizer + Ambient Fill Lights", "Gear", 0.20),
                ]),
                ("Signature Candid + Pre-Event & Photobook", 1.00, [
                    ("2 Candid Photographers + 1 Cinematographer", "3-Person Crew", 0.34),
                    ("2-Hour Pre-Event Couple / Host Portrait Shoot", "Pre-Event", 0.22),
                    ("4K Cinematic Teaser + 15-Min Feature Film", "Cinema Film", 0.24),
                    ("40-Sheet Layflat Matte Printed Album Box", "Print Album", 0.20),
                ]),
            ],
        },
        {
            "id": f"photo_2_{seed_offset}",
            "name": f"CinePulse 4K Cinema & Drone ({city})",
            "specialty": "4K Cinema Films, Gimbal Motion & Aerial Drone",
            "manager_name": "Meera Krishnan",
            "phone_number": "+91 97018 44910",
            "email": "studio@cinepulse4k-demo.example",
            "studio_address": f"Banjara Film Square, {city}",
            "experience": "12+ Years 4K Cinema & Aerial Productions",
            "service_hours": "06:30 AM – 12:00 AM",
            "crew_setup": "Cinema Cameraman + Drone Pilot + Candid Photographer",
            "delivery_timeline": "72-Hour Teaser + 14-Day 4K Master Film",
            "rating": "Sample Partner ★ 4.9",
            "description": "4K multi-cam cinematography, DJI aerial drone shots, gimbal motion sequences & live-screen ready edits.",
            "team_mult": 0.94,
            "packages": [
                ("4K Event Teaser & Candid Stills Pack", 0.74, [
                    ("4K Mirrorless Cinema Camera + Gimbal Rig", "Cinema Gear", 0.32),
                    ("1 Candid Photographer + 1 Videographer", "Crew", 0.34),
                    ("Curated 3-Minute 4K Highlight Film", "Post-Production", 0.20),
                    ("300+ Color-Toned Digital Photos", "Stills", 0.14),
                ]),
                ("4K Photo, Cinematic Video + Drone Package", 0.88, [
                    ("Dual 4K Cinema Cameras + Ronin Gimbal", "Cinema Rig", 0.28),
                    ("Licensed Aerial Drone Operator & 4K Footage", "Drone Crew", 0.24),
                    ("Candid + Traditional Photographer Duo", "Photography", 0.26),
                    ("5-Min Teaser + Full Documentary Film + Cloud Drive", "Editing & Delivery", 0.22),
                ]),
                ("Grand Multi-Cam Broadcast + Same-Day Edit", 1.00, [
                    ("3 4K Cinema Cameras + Live LED Feed Sync", "Multi-Cam", 0.30),
                    ("DJI Inspire / Mavic Pro Aerial Drone Coverage", "Aerial Drone", 0.20),
                    ("Same-Day Reception Highlight Edit (90 Sec)", "Same-Day Edit", 0.20),
                    ("2 Candid + 2 Traditional Photographers", "Photo Crew", 0.18),
                    ("Luxury Hardcover Album + Custom USB Keepsake", "Deliverables", 0.12),
                ]),
            ],
        },
        {
            "id": f"photo_3_{seed_offset}",
            "name": f"SnapCraft Essential Moments ({city})",
            "specialty": "Budget-Smart Stage Portraits & Quick Delivery",
            "manager_name": "Deepak Verma",
            "phone_number": "+91 99490 61735",
            "email": "hello@snapcraftmoments-demo.example",
            "studio_address": f"Madhapur Portrait Hub, {city}",
            "experience": "7+ Years Birthdays, Corporate & Parties",
            "service_hours": "08:00 AM – 11:00 PM",
            "crew_setup": "Dedicated DSLR Photographer + Assistant",
            "delivery_timeline": "24-Hour Express Digital Link",
            "rating": "Sample Partner ★ 4.6",
            "description": "Crisp DSLR event coverage, instant QR cloud gallery sharing & reliable traditional stage portraits.",
            "team_mult": 0.68,
            "packages": [
                ("Essential Digital Photography (4 Hours)", 0.72, [
                    ("Senior DSLR Photographer + Fast Zoom Lens", "Photography", 0.44),
                    ("On-Camera TTL Flash & Diffuser Kit", "Lighting", 0.20),
                    ("200+ Corrected Stage & Crowd Shots", "Editing", 0.22),
                    ("24-Hour Express WhatsApp & Drive Link", "Delivery", 0.14),
                ]),
                ("Photo + Traditional Full Video Coverage", 0.86, [
                    ("Traditional Photographer + HD Video Cameraman", "2-Person Crew", 0.38),
                    ("Dedicated Softbox Studio Light on Stage", "Lighting", 0.18),
                    ("Full-Length Event Video Edit (MP4)", "Video Edit", 0.26),
                    ("350+ High-Resolution Digital Pictures", "Stills", 0.18),
                ]),
                ("Deluxe Party Photo + Instant Print Booth", 1.00, [
                    ("2 Photographers (Stage + Candid Crowd)", "Crew", 0.32),
                    ("On-Site 4x6 Instant Photo Print Counter (150 Prints)", "Print Booth", 0.30),
                    ("Full HD Highlight Video + Raw Footage", "Video", 0.22),
                    ("Custom Branded Digital Event Frames", "Extras", 0.16),
                ]),
            ],
        },
        {
            "id": f"photo_4_{seed_offset}",
            "name": f"Royal Frame Wedding Documentary ({city})",
            "specialty": "Traditional + Candid + Luxury Printed Albums",
            "manager_name": "Kavya Reddy",
            "phone_number": "+91 98854 30912",
            "email": "concierge@royalframewed-demo.example",
            "studio_address": f"Film Nagar Heritage Gallery, {city}",
            "experience": "14+ Years Luxury Weddings & Milestones",
            "service_hours": "06:00 AM – 11:30 PM",
            "crew_setup": "4-Member Documentary, Candid & Album Design Crew",
            "delivery_timeline": "5-Day First Look + 20-Day Master Album",
            "rating": "Sample Partner ★ 4.9",
            "description": "Timeless heirloom albums, dual traditional + candid lenses, family portrait direction & documentary cinema.",
            "team_mult": 1.00,
            "packages": [
                ("Heritage Portrait & Ceremony Pack", 0.72, [
                    ("Traditional Photographer + Candid Assistant", "Crew", 0.36),
                    ("Dual-Light Portrait Backdrop & Umbrella Kit", "Studio Lighting", 0.22),
                    ("25-Sheet Classic Printed Photobook", "Album", 0.26),
                    ("400+ Color-Graded Stills Online", "Digital", 0.16),
                ]),
                ("Royal Candid, Cinema & Designer Album", 0.88, [
                    ("Lead Candid + Traditional + 4K Cinematographer", "3-Person Crew", 0.34),
                    ("50-Sheet Handcrafted Leatherette Album", "Heirloom Album", 0.24),
                    ("Cinema Story Film + Teaser Trailer", "Video Production", 0.24),
                    ("LED Key Lighting + Audio Lapel Recorders", "Audio/Light", 0.18),
                ]),
                ("Emperor Multi-Day Documentary Suite", 1.00, [
                    ("5-Crew Suite (2 Candid, 1 Trad, 1 Cinema, 1 Drone)", "Full Crew", 0.36),
                    ("2 Premium 60-Sheet Crystal Albums + Parent Mini Books", "Luxury Albums", 0.26),
                    ("Feature Wedding Film + 3 Reels + Drone Cut", "Cinema Suite", 0.24),
                    ("Dedicated On-Site Pose & Family Director", "Direction", 0.14),
                ]),
            ],
        },
    ]

    options = []
    for item in catalog:
        team_cap = round(max(10.0, photo_cap * item["team_mult"]), 2)
        built_pkgs = []
        for p_idx, (p_name, p_mult, d_specs) in enumerate(item["packages"], start=1):
            pkg_total = round(min(photo_cap, max(10.0, team_cap * p_mult)), 2)
            deliverables = _make_deliverables(pkg_total, d_specs)
            built_pkgs.append(
                {
                    "id": f"{item['id']}_pkg_{p_idx}",
                    "name": p_name,
                    "price": round(sum(d["payment"] for d in deliverables), 2),
                    "deliverables": deliverables,
                }
            )
        default_pkg = built_pkgs[1]
        options.append(
            {
                "id": item["id"],
                "name": item["name"],
                "package_name": default_pkg["name"],
                "specialty": item["specialty"],
                "manager_name": item["manager_name"],
                "phone_number": item["phone_number"],
                "email": item["email"],
                "studio_address": item["studio_address"],
                "experience": item["experience"],
                "service_hours": item["service_hours"],
                "crew_setup": item["crew_setup"],
                "delivery_timeline": item["delivery_timeline"],
                "rating": item["rating"],
                "estimated_cost": default_pkg["price"],
                "description": item["description"],
                "packages": built_pkgs,
                "contact_info": f"{item['manager_name']} • {item['phone_number']}",
                "is_demo": True,
            }
        )

    if seed_offset % 2 == 1:
        options = [options[1], options[0], options[2], options[3]]

    ev_low = event_type.lower()
    sel_studio = options[0]
    if "corporate" in ev_low or "fest" in ev_low or "concert" in ev_low:
        sel_studio = options[1]
    elif "birthday" in ev_low or "anniversary" in ev_low:
        sel_studio = options[2]
    elif "wedding" in ev_low or "engagement" in ev_low:
        sel_studio = options[3]
    sel_pkg = sel_studio["packages"][1]
    return {
        "preference": photo_pref,
        "options": options,
        "selected_id": sel_studio["id"],
        "selected_package_id": sel_pkg["id"],
        "selected_package_name": sel_pkg["name"],
        "duration_hours": 5,
        "estimated_cost": sel_pkg["price"],
        "deliverables": list(sel_pkg["deliverables"]),
    }


def recalculate_budget_summary(state_dict: Dict[str, Any], event_budget: float, currency: str = "INR") -> Dict[str, Any]:
    services = list(state_dict.get("selected_services") or [])
    breakdown = []

    def _selected_item(section_data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        opts = section_data.get("options") or []
        sel_id = section_data.get("selected_id")
        return next((o for o in opts if o.get("id") == sel_id), opts[0] if opts else None)

    if "venue" in services:
        v_sel = _selected_item(state_dict.get("venue_data") or {})
        cost = round(float(v_sel.get("estimated_price", 0) or 0), 2) if v_sel else 0.0
        breakdown.append({"key": "venue", "name": "Venue Selection", "estimated_cost": cost, "vendor_name": v_sel.get("name", "") if v_sel else ""})
    if "food" in services:
        food_d = state_dict.get("food_data") or {}
        f_sel = _selected_item(food_d)
        if f_sel and not food_d.get("is_custom_per_plate"):
            cost = round(float(food_d.get("estimated_cost") or f_sel.get("estimated_cost", 0) or 0), 2)
            v_label = f"{f_sel.get('name', 'Restaurant Catering')} (Mgr: {f_sel.get('manager_name', 'Manager')})"
        elif food_d.get("estimated_cost") is not None:
            cost = round(float(food_d.get("estimated_cost") or 0), 2)
            plates = int(food_d.get("guest_count") or 0)
            per_plate = float(food_d.get("price_per_plate") or 0)
            v_label = f"{plates} Plates × {format_money(per_plate, currency)}/plate"
        else:
            cost = 0.0
            v_label = "Restaurant Catering"
        breakdown.append({"key": "food", "name": "Food & Catering", "estimated_cost": cost, "vendor_name": v_label})
    if "decoration" in services:
        d_sel = _selected_item(state_dict.get("decoration_data") or {})
        cost = round(float(d_sel.get("estimated_cost", 0) or 0), 2) if d_sel else 0.0
        breakdown.append({"key": "decoration", "name": "Tent House & Decoration", "estimated_cost": cost, "vendor_name": d_sel.get("name", "") if d_sel else ""})
    if "music" in services:
        music_d = state_dict.get("music_data") or {}
        m_sel = _selected_item(music_d)
        cost = round(float(music_d.get("estimated_cost") or (m_sel.get("estimated_cost", 0) if m_sel else 0) or 0), 2)
        if m_sel:
            pkg_tag = music_d.get("selected_package_name") or ""
            mgr_tag = m_sel.get("manager_name") or ""
            extra = f" — {pkg_tag}" if pkg_tag else ""
            if mgr_tag:
                extra += f" (Mgr: {mgr_tag})"
            v_label = f"{m_sel.get('name', 'Music & Sound')}{extra}"
        else:
            v_label = "Music & Entertainment"
        breakdown.append({"key": "music", "name": "Music & Entertainment", "estimated_cost": cost, "vendor_name": v_label})
    if "photography" in services:
        photo_d = state_dict.get("photography_data") or {}
        p_sel = _selected_item(photo_d)
        cost = round(float(photo_d.get("estimated_cost") or (p_sel.get("estimated_cost", 0) if p_sel else 0) or 0), 2)
        if p_sel:
            pkg_tag = photo_d.get("selected_package_name") or p_sel.get("package_name") or ""
            mgr_tag = p_sel.get("manager_name") or ""
            extra = f" — {pkg_tag}" if pkg_tag else ""
            if mgr_tag:
                extra += f" (Mgr: {mgr_tag})"
            v_label = f"{p_sel.get('name', 'Photography & Video')}{extra}"
        else:
            v_label = "Photography & Videography"
        breakdown.append({"key": "photography", "name": "Photography & Videography", "estimated_cost": cost, "vendor_name": v_label})

    # Include Additional Services (with selected vendor cost if chosen) ONLY if explicitly marked YES
    addons_data = (state_dict.get("extracted_summary") or {}).get("addons_data") or {}
    add_svcs = (state_dict.get("extracted_summary") or {}).get("additional_services_estimates") or []
    for add_item in add_svcs:
        add_key = add_item.get("key", "additional")
        a_section = addons_data.get(add_key) or {}
        a_opts = a_section.get("options") or []
        a_sel = next((o for o in a_opts if o.get("id") == a_section.get("selected_id")), a_opts[0] if a_opts else None)
        cost = round(float(a_sel.get("estimated_cost", 0) or 0), 2) if a_sel else round(float(add_item.get("estimated_cost", 0) or 0), 2)
        v_name = a_sel.get("name") if a_sel else add_item.get("detail", "Included Add-On")
        if cost > 0:
            breakdown.append(
                {
                    "key": add_key,
                    "name": add_item.get("label", "Additional Service"),
                    "estimated_cost": cost,
                    "vendor_name": v_name,
                }
            )

    total_est = round(sum(item["estimated_cost"] for item in breakdown), 2)
    remaining = round(event_budget - total_est, 2)
    usage_pct = round((total_est / event_budget) * 100.0, 1) if event_budget > 0 else 0.0
    is_over = total_est > event_budget

    over_services = []
    for item in breakdown:
        pct_total = round((item["estimated_cost"] / event_budget) * 100.0, 1) if event_budget > 0 else 0.0
        item["percentage_of_budget"] = pct_total
        item["percentage_of_est"] = round((item["estimated_cost"] / total_est) * 100.0, 1) if total_est > 0 else 0.0
        # Flag services taking disproportionate shares when over budget
        is_high = is_over and item["estimated_cost"] >= max(b["estimated_cost"] for b in breakdown) * 0.45
        item["exceeds_share"] = is_high
        if is_high:
            over_services.append(item["name"])

    alternatives = []
    if is_over:
        deficit = round(total_est - event_budget, 2)
        alternatives.append(
            f"Estimated total exceeds your {format_money(event_budget, currency)} budget by {format_money(deficit, currency)}."
        )
        sorted_desc = sorted(breakdown, key=lambda x: x["estimated_cost"], reverse=True)
        for s in sorted_desc[:2]:
            alternatives.append(
                f"Consider switching {s['name']} ({format_money(s['estimated_cost'], currency)}) to a value-tier option or toggling off non-essential add-ons."
            )
    else:
        alternatives.append(
            f"Within budget! You retain {format_money(remaining, currency)} ({max(0.0, round(100 - usage_pct, 1))}% buffer) for contingencies or upgrades."
        )

    return {
        "total_budget": round(event_budget, 2),
        "total_estimated_cost": total_est,
        "remaining_budget": remaining,
        "utilization_percent": usage_pct,
        "is_over_budget": is_over,
        "over_budget_services": over_services,
        "categories": breakdown,
        "cost_saving_alternatives": alternatives,
        "price_disclaimer": "All prices are AI-calculated sample estimates and not confirmed vendor quotations.",
        "currency": currency,
    }


def _default_checklist(summary: Dict[str, Any], services: List[str]) -> List[Dict[str, Any]]:
    items = [
        {"id": "chk_1", "task": f"Lock guest headcount ({summary.get('attendees', 100)} guests) and send invitations", "done": False},
    ]
    if "venue" in services:
        items.append({"id": "chk_2", "task": f"Schedule venue walkthrough in {summary.get('location', 'City')} & confirm booking slot", "done": False})
    if "food" in services:
        items.append({"id": "chk_3", "task": f"Confirm final {summary.get('food_preference', 'Veg & Non-Veg')} menu tasting & serving count", "done": False})
    if "decoration" in services:
        items.append({"id": "chk_4", "task": f"Approve tent house stage measurements & '{summary.get('decoration_theme', 'Custom')}' decor moodboard", "done": False})
    if "music" in services:
        items.append({"id": "chk_5", "task": "Share entry songs, dance playlist & microphone count with DJ/Music team", "done": False})
    if "photography" in services:
        items.append({"id": "chk_6", "task": "Confirm key ceremony/moment shot-list with Photographer", "done": False})
    items.append({"id": "chk_7", "task": "Review final budget & complete full event payment", "done": False})
    return items


def _build_addon_vendor_options(
    add_key: str,
    label: str,
    base_budget: float,
    attendees: int,
    event_type: str,
    city: str,
    seed_offset: int = 0,
) -> Dict[str, Any]:
    """Build 3 selectable vendor/package options with images & pricing for Gifts or Optional Extras."""
    img_map = {
        "add_return_gifts": "/static/assets/images/event-decoration.jpg",
        "add_transportation": "/static/assets/images/venue-hall.jpg",
        "add_accommodation": "/static/assets/images/wedding-stage.jpg",
        "add_invitations": "/static/assets/images/birthday-party.jpg",
        "add_security": "/static/assets/images/corporate-seminar.jpg",
        "add_other": "/static/assets/images/catering-buffet.jpg",
    }
    vendor_templates = {
        "add_return_gifts": [
            ("Royal Favors & Hampers Studio", "Curated Ethnic Sweet Boxes & Keepsake Hampers", 0.88),
            ("BloomCraft Gift Boutiques", "Personalized Souvenirs, Eco Pouches & Greeting Tags", 0.70),
            ("LuxePack Celebration Boxes", "Signature Premium Festive Gift Sets for All Guests", 1.00),
        ],
        "add_transportation": [
            ("SwiftFleet Guest Shuttles", "AC Mini-Coaches & Airport/Venue Shuttle Transfers", 0.88),
            ("CityRide Event Cabs", "On-Demand VIP Sedans & Guest Pickups", 0.70),
            ("RoyalChauffeur Coaches", "Executive Fleet Coaches + Dedicated Logistics Coordinator", 1.00),
        ],
        "add_accommodation": [
            ("Grand Meridian Stay Partner", "Group Hotel Room Block with Complimentary Breakfast", 0.88),
            ("ComfortInn Suites Collective", "Budget-Friendly Guest Rooms Near Event Location", 0.70),
            ("Crown Heritage Suites", "Luxury Guest Suites + Early Check-In Concierge", 1.00),
        ],
        "add_invitations": [
            ("PixelInvite Digital Studio", "Custom Animated WhatsApp & Digital E-Invite Suite", 0.82),
            ("PaperAura Royal Cards", "Textured Foil-Printed Keepsake Invitations + Digital Copy", 1.00),
            ("QuickCard Express Design", "Clean Modern E-Invite & RSVP Link", 0.60),
        ],
        "add_security": [
            ("Vanguard Event Marshals", "Uniformed Registration Ushers & Perimeter Marshals", 0.88),
            ("ShieldSafe Crowd Crew", "Trained Door Check-In & Parking Flow Assistants", 0.70),
            ("Apex VIP Protection Detail", "Full Crowd Control, VIP Escort & Backstage Security", 1.00),
        ],
        "add_other": [
            ("SparkLive Emcee & Host Co.", "Engaging Anchor, Interactive Games & Custom Add-On", 0.88),
            ("FestiveAssist Event Help", "Flexible On-Site Support & Custom Guest Experience", 0.70),
            ("Signature Experience Lab", "Bespoke Entertainment & Guest Engagement Setup", 1.00),
        ],
    }
    tpls = vendor_templates.get(add_key, vendor_templates["add_other"])
    img = img_map.get(add_key, "/static/assets/images/venue-hall.jpg")
    options = []
    for idx, (vname, desc, mult) in enumerate(tpls):
        est = round(min(base_budget, max(5.0, base_budget * mult)), 2)
        options.append(
            {
                "id": f"{add_key}_{idx + 1}_{seed_offset}",
                "name": f"{vname} ({city})",
                "package_name": desc,
                "estimated_cost": est,
                "per_guest_estimate": round(est / max(attendees, 1), 1),
                "rating": f"Sample Estimate ★ {4.5 + idx * 0.1:.1f}",
                "description": f"Tailored {label.lower()} option for {event_type} (~{attendees} guests).",
                "contact_info": "Demo Catalog Listing (Unverified)",
                "image_url": img,
                "is_demo": True,
            }
        )
    if seed_offset % 2 == 1:
        options = [options[1], options[2], options[0]]
    return {"key": add_key, "label": label, "options": options, "selected_id": options[0]["id"]}


def _sync_workflow_progress_counts(wf_prog: Dict[str, Any]) -> Dict[str, Any]:
    """Ensure workflow_progress always carries accurate completed_steps, total_steps, and progress_percent."""
    steps = wf_prog.get("steps") or []
    completed = sum(1 for s in steps if s.get("status") == "completed")
    total = len(steps)
    wf_prog["completed_steps"] = completed
    wf_prog["total_steps"] = total
    wf_prog["progress_percent"] = round((completed / total) * 100) if total else 0
    return wf_prog


def _build_workflow_steps(selected_services: List[str], add_estimates: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Generate ordered clickable stepper strictly from YES services only."""
    core_labels = {
        "venue": "Venue",
        "food": "Food & Catering",
        "decoration": "Tent House & Decoration",
        "music": "Music & Entertainment",
        "photography": "Photography & Video",
    }
    steps: List[Dict[str, Any]] = [
        {"key": "event_details", "label": "Event Details", "status": "completed"}
    ]
    for k in ("venue", "food", "decoration", "music", "photography"):
        if k in selected_services:
            steps.append({"key": k, "label": core_labels[k], "status": "pending"})
    for add_item in add_estimates:
        steps.append({"key": add_item["key"], "label": add_item["label"], "status": "pending"})
    steps.append({"key": "review_booking", "label": "Review & Booking", "status": "pending"})

    # Current step is the first selected service step (or review_booking if none selected)
    first_active_key = steps[1]["key"] if len(steps) > 1 else "review_booking"
    for st in steps:
        if st["key"] == first_active_key:
            st["status"] = "current"
            break
    return _sync_workflow_progress_counts({"steps": steps, "current_step_key": first_active_key})


def _sync_event_budget_plan(event: Event, budget_summary: Dict[str, Any]) -> None:
    """Keep BudgetPlan table in sync so Budget Overview page (/budget) and Dashboard KPIs reflect customizations."""
    cats = []
    total_est = max(budget_summary.get("total_estimated_cost", 0.0), 1.0)
    for item in budget_summary.get("categories") or []:
        cats.append(
            {
                "name": item["name"],
                "estimated_cost": item["estimated_cost"],
                "percentage": item.get("percentage_of_est") or round((item["estimated_cost"] / total_est) * 100.0, 1),
                "allocated_budget": item["estimated_cost"],
                "rationale": f"Selected: {item.get('vendor_name') or item['name']}",
            }
        )
    existing = BudgetPlan.query.filter_by(event_id=event.id, version=event.current_version or 1).first()
    if not existing:
        existing = BudgetPlan(event_id=event.id, version=event.current_version or 1)
        db.session.add(existing)
    existing.available_budget = float(event.budget)
    existing.total_estimated_cost = float(budget_summary.get("total_estimated_cost", 0.0))
    existing.remaining_budget = float(budget_summary.get("remaining_budget", 0.0))
    existing.utilization_percent = float(budget_summary.get("utilization_percent", 0.0))
    existing.is_over_budget = bool(budget_summary.get("is_over_budget", False))
    existing.currency = event.currency
    existing.categories_json = cats
    existing.savings_opportunities = list(budget_summary.get("cost_saving_alternatives") or [])
    existing.optimization_suggestions = list(budget_summary.get("cost_saving_alternatives") or [])
    existing.notes = (
        budget_summary["cost_saving_alternatives"][0]
        if budget_summary.get("cost_saving_alternatives")
        else "Budget synchronized from AI Event Planner."
    )


def create_or_update_planner_session(
    user_id: int,
    user_email: str,
    summary: Dict[str, Any],
    source_prompt: str,
    ai_meta: Dict[str, Any],
    conditional_config: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Persist confirmed event requirements & generate customizable workflow respecting Yes/No service choices."""
    cfg = conditional_config or {}
    service_decisions = cfg.get("service_decisions")
    # Default: all 5 core services active unless explicit Yes/No decisions provided
    core_keys = ["venue", "food", "decoration", "music", "photography"]
    if isinstance(service_decisions, dict):
        selected_services = [k for k in core_keys if bool(service_decisions.get(k, False))]
    else:
        selected_services = list(core_keys)

    ev_date = parse_event_date(str(summary.get("event_date") or "")) or (date.today() + timedelta(days=14))
    display_type = str(summary.get("event_type") or "Birthday Party").strip()
    attendees = max(1, int(summary.get("attendees") or 100))
    budget = max(MIN_EVENT_BUDGET_INR, min(MAX_EVENT_BUDGET_INR, float(summary.get("budget") or 100000)))
    currency = str(summary.get("currency") or "INR").upper()
    ev_time = normalize_12h_time(str(summary.get("event_time") or "06:30 PM"))
    location = str(summary.get("location") or "Hyderabad").strip()

    venue_prefs = cfg.get("venue_prefs") or {}
    food_prefs = cfg.get("food_prefs") or {}
    decor_prefs = cfg.get("decoration_prefs") or {}
    music_prefs = cfg.get("music_prefs") or {}
    photo_prefs = cfg.get("photography_prefs") or {}
    add_svcs_cfg = cfg.get("additional_services") or {}
    cat_details = cfg.get("category_details") or {}

    # Compute proportional per-service caps across ONLY active YES services so total never exceeds event budget
    active_addon_keys = [
        f"add_{key}"
        for key in ("return_gifts", "transportation", "accommodation", "invitations", "security", "other")
        if (add_svcs_cfg.get(key) or {}).get("needed") is True
    ]
    service_caps = _compute_active_service_caps(budget, selected_services, active_addon_keys, event_type=display_type)

    # Estimate proportional costs & vendor options ONLY for Additional Services selected YES
    add_estimates: List[Dict[str, Any]] = []
    addons_data: Dict[str, Any] = {}
    add_service_labels = {
        "return_gifts": ("Gifts / Return Favors", 0.04),
        "transportation": ("Transportation", 0.05),
        "accommodation": ("Guest Stay", 0.08),
        "invitations": ("Invitations", 0.015),
        "security": ("Security", 0.03),
        "other": ("Custom Additional Service", 0.03),
    }
    yes_additional_names = []
    for key, (label, share) in add_service_labels.items():
        item_cfg = add_svcs_cfg.get(key) or {}
        if item_cfg.get("needed") is True:
            yes_additional_names.append(label)
            add_key = f"add_{key}"
            custom_b = item_cfg.get("budget")
            default_cap = service_caps.get(add_key, round(max(10.0, budget * share), 2))
            est_cost = min(budget, float(custom_b)) if custom_b not in (None, "", 0) else default_cap
            detail = str(item_cfg.get("choice") or item_cfg.get("notes") or label).strip()
            add_estimates.append({"key": add_key, "label": label, "estimated_cost": est_cost, "detail": detail})
            addons_data[add_key] = _build_addon_vendor_options(
                add_key, label, est_cost, attendees, display_type, location
            )

    event = Event(
        user_id=user_id,
        title=str(summary.get("title") or f"{location} {display_type}").strip()[:200],
        event_type=display_type,
        description=str(source_prompt or summary.get("additional_preferences") or f"{display_type} for {attendees} guests in {location}.").strip(),
        event_date=ev_date,
        event_time=ev_time,
        location=location,
        attendees=attendees,
        duration_hours=float(summary.get("duration_hours") or 5.0),
        budget=budget,
        currency=currency,
        status="planned",
        current_version=1,
    )
    db.session.add(event)
    db.session.flush()

    req_service_names = []
    if "venue" in selected_services:
        req_service_names.append("Venue")
    if "food" in selected_services:
        req_service_names.append("Catering")
    if "decoration" in selected_services:
        req_service_names.append("Decoration")
    if "music" in selected_services:
        req_service_names.append("Sound systems")
    if "photography" in selected_services:
        req_service_names.append("Photography")
    req_service_names.extend(yes_additional_names)

    req = EventRequirement(
        event_id=event.id,
        required_services=req_service_names,
        preferred_city=location,
        venue_preferences=json.dumps(venue_prefs) if venue_prefs else "",
        food_requirements=str(food_prefs.get("food_type") or summary.get("food_preference") or ("Not Required" if "food" not in selected_services else "Both Veg & Non-Veg")),
        decoration_requirements=str(decor_prefs.get("decor_level") or summary.get("decoration_theme") or ("Not Required" if "decoration" not in selected_services else "Modern")),
        av_requirements=str(music_prefs.get("music_format") or summary.get("music_preference") or ("Not Required" if "music" not in selected_services else "DJ")),
        transportation_requirements=str((add_svcs_cfg.get("transportation") or {}).get("choice") or ""),
        additional_requirements=json.dumps(
            {
                "prompt": source_prompt,
                "category_details": cat_details,
                "service_decisions": service_decisions or {k: True for k in core_keys},
                "venue_prefs": venue_prefs,
                "food_prefs": food_prefs,
                "decoration_prefs": decor_prefs,
                "music_prefs": music_prefs,
                "photography_prefs": photo_prefs,
                "additional_services": add_svcs_cfg,
            }
        ),
        target_audience="Invited Guests",
    )
    db.session.add(req)

    # Strictly generate ONLY services selected YES; services selected NO remain empty/skipped!
    if "venue" in selected_services:
        venue_summary = dict(summary)
        if venue_prefs.get("preferred_area"):
            venue_summary["location"] = f"{venue_prefs['preferred_area']}, {location}"
        if venue_prefs.get("guest_capacity"):
            venue_summary["attendees"] = int(venue_prefs["guest_capacity"])
        v_cap = service_caps.get("venue")
        if venue_prefs.get("venue_budget") not in (None, "", 0):
            vb = float(venue_prefs["venue_budget"])
            v_cap = min(vb, budget) if vb > 0 else v_cap
        venue_options = _build_venue_options(venue_summary, service_cap=v_cap)
        venue_data = {
            "options": venue_options,
            "selected_id": venue_options[0]["id"] if venue_options else None,
            "compare_ids": [],
            "skipped": False,
            "preferences": venue_prefs,
        }
    else:
        venue_options = []
        venue_data = {"options": [], "selected_id": None, "compare_ids": [], "skipped": True, "preferences": {}}

    if "food" in selected_services:
        food_summary = dict(summary)
        if food_prefs.get("guest_count"):
            food_summary["attendees"] = int(food_prefs["guest_count"])
        f_cap = service_caps.get("food")
        if food_prefs.get("food_budget") not in (None, "", 0):
            fb = float(food_prefs["food_budget"])
            f_cap = min(fb, budget) if fb > 0 else f_cap
        chosen_food_type = str(food_prefs.get("food_type") or summary.get("food_preference") or "Both Veg & Non-Veg")
        food_data = _build_food_options(food_summary, chosen_food_type, service_cap=f_cap)
        food_data["skipped"] = False
        food_data["preferences"] = food_prefs
        if food_prefs.get("menu_notes"):
            food_data["custom_menu"] = [x.strip() for x in str(food_prefs["menu_notes"]).split(",") if x.strip()] or food_data["custom_menu"]
    else:
        food_data = {"preference": "Not Needed", "custom_menu": [], "options": [], "selected_id": None, "skipped": True, "preferences": {}}

    if "decoration" in selected_services:
        decor_summary = dict(summary)
        d_cap = service_caps.get("decoration")
        if decor_prefs.get("decor_budget") not in (None, "", 0):
            dbud = float(decor_prefs["decor_budget"])
            d_cap = min(dbud, budget) if dbud > 0 else d_cap
        chosen_theme = str(decor_prefs.get("theme_preference") or decor_prefs.get("decor_level") or summary.get("decoration_theme") or "Modern")
        decoration_data = _build_decoration_options(decor_summary, chosen_theme, service_cap=d_cap)
        if decor_prefs.get("stage_decoration"):
            decoration_data["selected_stage"] = str(decor_prefs["stage_decoration"])
        if decor_prefs.get("seating_arrangement"):
            decoration_data["selected_seating"] = str(decor_prefs["seating_arrangement"])
        decoration_data["skipped"] = False
        decoration_data["preferences"] = decor_prefs
    else:
        decoration_data = {"selected_style": "Not Needed", "options": [], "selected_id": None, "skipped": True, "preferences": {}}

    if "music" in selected_services:
        music_summary = dict(summary)
        m_cap = service_caps.get("music")
        if music_prefs.get("music_budget") not in (None, "", 0):
            mbud = float(music_prefs["music_budget"])
            m_cap = min(mbud, budget) if mbud > 0 else m_cap
        chosen_music = str(music_prefs.get("music_format") or summary.get("music_preference") or "DJ & Dance Setup")
        music_data = _build_music_options(music_summary, chosen_music, service_cap=m_cap)
        music_data["skipped"] = False
        music_data["preferences"] = music_prefs
    else:
        music_data = {"arrangement_note": "Skipped (Not Selected)", "options": [], "selected_id": None, "skipped": True, "preferences": {}}

    if "photography" in selected_services:
        photo_summary = dict(summary)
        p_cap = service_caps.get("photography")
        if photo_prefs.get("photo_budget") not in (None, "", 0):
            pbud = float(photo_prefs["photo_budget"])
            p_cap = min(pbud, budget) if pbud > 0 else p_cap
        chosen_photo = str(photo_prefs.get("coverage_type") or summary.get("photography_preference") or "Both Photo & Video")
        photography_data = _build_photo_options(photo_summary, chosen_photo, service_cap=p_cap)
        photography_data["skipped"] = False
        photography_data["preferences"] = photo_prefs
    else:
        photography_data = {"preference": "Not Needed", "options": [], "selected_id": None, "skipped": True, "preferences": {}}

    workflow_progress = _build_workflow_steps(selected_services, add_estimates)

    extracted_meta = {
        **summary,
        "category_details": cat_details,
        "service_decisions": service_decisions or {k: True for k in core_keys},
        "additional_services": add_svcs_cfg,
        "additional_services_estimates": add_estimates,
        "addons_data": addons_data,
        "workflow_progress": workflow_progress,
        "ai_mode": ai_meta.get("ai_mode", "fallback"),
        "ai_provider": ai_meta.get("ai_provider", "deterministic-engine"),
    }

    draft_state = {
        "extracted_summary": extracted_meta,
        "selected_services": selected_services,
        "venue_data": venue_data,
        "food_data": food_data,
        "decoration_data": decoration_data,
        "music_data": music_data,
        "photography_data": photography_data,
    }
    budget_summary = recalculate_budget_summary(draft_state, budget, currency)
    checklist = _default_checklist(summary, selected_services)
    for add_item in add_estimates:
        checklist.append({"id": f"chk_{add_item['key']}", "task": f"Confirm {add_item['label']} ({add_item['detail']})", "done": False})

    planner_state = AIPlannerState(
        event_id=event.id,
        source_prompt=source_prompt or event.description,
        extracted_summary=extracted_meta,
        selected_services=selected_services,
        venue_data=venue_data,
        food_data=food_data,
        decoration_data=decoration_data,
        music_data=music_data,
        photography_data=photography_data,
        budget_summary=budget_summary,
        checklist=checklist,
        is_saved=True,
    )
    db.session.add(planner_state)

    # Keep BudgetPlan + EventPlan + Multi-Agent Schedule/Resource tables synced immediately
    _sync_event_budget_plan(event, budget_summary)
    db.session.add(
        EventPlan(
            event_id=event.id,
            version=1,
            title=event.title,
            overview=f"AI-customized {display_type} in {location} for {attendees} guests within {format_money(budget, currency)}.",
            objectives_json=[
                f"Venue: {venue_options[0]['name']}" if venue_options else "Venue selected",
                f"Catering: {food_data['preference']}",
                f"Decor Style: {decoration_data['selected_style']}",
            ],
            requirements_summary=event.description,
            budget_summary_json=budget_summary,
            ai_recommendations_json=budget_summary.get("cost_saving_alternatives") or [],
            proposal_markdown=(
                f"# {event.title}\n\n"
                f"**Location:** {location} | **Guests:** {attendees} | **Budget:** {format_money(budget, currency)}\n\n"
                f"Generated via Interactive AI Event Planner ({extracted_meta['ai_provider']})."
            ),
            generation_mode=extracted_meta["ai_mode"],
        )
    )
    db.session.commit()

    try:
        from backend.agents.coordinator_agent import CoordinatorAgent
        CoordinatorAgent().ensure_event_agents_populated(event, user_email=user_email)
        # Re-assert the calibrated AIPlannerState BudgetPlan so tight budget allocations stay exact
        _sync_event_budget_plan(event, budget_summary)
    except Exception as exc:
        logger.warning("Post-session multi-agent sync skipped: %s", exc)

    create_notification(
        user_id=user_id,
        event_id=event.id,
        title=f"AI Event Plan Generated: {event.title}",
        message=f"Customizable 5-service workflow created for {attendees} guests in {location}.",
        category="success",
        user_email=user_email,
    )

    return get_full_planner_payload(event, planner_state)


def update_planner_customization(event: Event, planner_state: AIPlannerState, payload: Dict[str, Any]) -> Dict[str, Any]:
    """Update only the requested customization aspect while preserving all other user selections."""
    summary = copy.deepcopy(planner_state.extracted_summary or {})
    selected_services = (
        copy.deepcopy(planner_state.selected_services)
        if planner_state.selected_services is not None
        else ["venue", "food", "decoration", "music", "photography"]
    )
    venue_data = copy.deepcopy(planner_state.venue_data or {})
    food_data = copy.deepcopy(planner_state.food_data or {})
    decoration_data = copy.deepcopy(planner_state.decoration_data or {})
    music_data = copy.deepcopy(planner_state.music_data or {})
    photography_data = copy.deepcopy(planner_state.photography_data or {})
    checklist = copy.deepcopy(planner_state.checklist or [])

    # 1. Update core budget / preferences if changed
    if "budget" in payload and payload["budget"] not in (None, ""):
        new_budget = max(MIN_EVENT_BUDGET_INR, min(MAX_EVENT_BUDGET_INR, float(payload["budget"])))
        event.budget = new_budget
        summary["budget"] = new_budget
    if "location" in payload and str(payload["location"]).strip():
        event.location = str(payload["location"]).strip()
        summary["location"] = event.location
        # Rebuild venue options for new city if location changed explicitly
        if payload.get("refresh_venues_for_location", True):
            new_v = _build_venue_options(summary)
            venue_data = {"options": new_v, "selected_id": new_v[0]["id"] if new_v else None, "compare_ids": []}
    if "attendees" in payload and payload["attendees"] not in (None, ""):
        event.attendees = max(1, int(payload["attendees"]))
        summary["attendees"] = event.attendees

    # 2. Add/Remove Core & Additional Services via live YES/NO decisions (without losing unrelated edits)
    addon_service_meta = {
        "return_gifts": ("Gifts / Return Favors", 0.04),
        "transportation": ("Transportation", 0.05),
        "accommodation": ("Guest Stay", 0.08),
        "invitations": ("Invitations", 0.015),
        "security": ("Security", 0.03),
        "other": ("Custom Additional Service", 0.03),
    }
    core_order = ("venue", "food", "decoration", "music", "photography")
    services_changed = False

    incoming_decisions: Dict[str, bool] = {}
    if isinstance(payload.get("service_decisions"), dict):
        for k, v in payload["service_decisions"].items():
            incoming_decisions[str(k)] = bool(v)
    if isinstance(payload.get("toggle_service_decision"), dict):
        tk = str(payload["toggle_service_decision"].get("key") or "").strip()
        if tk:
            incoming_decisions[tk] = bool(payload["toggle_service_decision"].get("needed"))

    if incoming_decisions:
        core_set = set(selected_services)
        for ck in core_order:
            if ck in incoming_decisions:
                if incoming_decisions[ck]:
                    core_set.add(ck)
                else:
                    core_set.discard(ck)
        selected_services = [k for k in core_order if k in core_set]
        services_changed = True

        # Update additional services cleanly from YES/NO decisions
        add_estimates = list(summary.get("additional_services_estimates") or [])
        addons_data = copy.deepcopy(summary.get("addons_data") or {})
        cond_cfg = copy.deepcopy(summary.get("conditional_requirements") or {})
        add_cfg = copy.deepcopy(cond_cfg.get("additional_services") or {})
        core_cfg = copy.deepcopy(cond_cfg.get("service_decisions") or {})
        for ck in core_order:
            core_cfg[ck] = ck in core_set

        for ak, (alabel, ashare) in addon_service_meta.items():
            add_key = f"add_{ak}"
            if ak in incoming_decisions:
                is_yes = incoming_decisions[ak]
                prev_item = dict(add_cfg.get(ak) or {})
                prev_item["needed"] = is_yes
                add_cfg[ak] = prev_item
                if is_yes:
                    if not any(x.get("key") == add_key for x in add_estimates):
                        est_cost = round(max(10.0, float(event.budget or 100000) * ashare), 2)
                        add_estimates.append({"key": add_key, "label": alabel, "estimated_cost": est_cost, "detail": alabel})
                        addons_data[add_key] = _build_addon_vendor_options(
                            add_key, alabel, est_cost, int(event.attendees or 100), event.event_type, event.location
                        )
                else:
                    add_estimates = [x for x in add_estimates if x.get("key") != add_key]
                    addons_data.pop(add_key, None)

        # Keep canonical additional order
        order_keys = [f"add_{ak}" for ak in addon_service_meta]
        add_estimates.sort(key=lambda item: order_keys.index(item["key"]) if item["key"] in order_keys else 999)
        summary["additional_services_estimates"] = add_estimates
        summary["addons_data"] = addons_data
        cond_cfg["service_decisions"] = core_cfg
        cond_cfg["additional_services"] = add_cfg
        summary["conditional_requirements"] = cond_cfg

        if event.requirements:
            req_svc_labels = []
            if "venue" in selected_services:
                req_svc_labels.append("Venue")
            if "food" in selected_services:
                req_svc_labels.append("Catering")
            if "decoration" in selected_services:
                req_svc_labels.append("Decoration")
            if "music" in selected_services:
                req_svc_labels.append("Sound systems")
            if "photography" in selected_services:
                req_svc_labels.append("Photography")
            req_svc_labels.extend(x.get("label") for x in add_estimates if x.get("label"))
            event.requirements.required_services = req_svc_labels
            flag_modified(event.requirements, "required_services")
            try:
                add_req_blob = json.loads(event.requirements.additional_requirements or "{}")
            except Exception:
                add_req_blob = {}
            add_req_blob["service_decisions"] = core_cfg
            add_req_blob["additional_services"] = add_cfg
            event.requirements.additional_requirements = json.dumps(add_req_blob)

    if isinstance(payload.get("selected_services"), list):
        allowed = set(core_order)
        picked = set(s for s in payload["selected_services"] if s in allowed)
        selected_services = [s for s in core_order if s in picked]
        services_changed = True

    active_addon_keys_cur = [x.get("key") for x in (summary.get("additional_services_estimates") or []) if x.get("key")]
    active_caps = _compute_active_service_caps(
        float(event.budget or 100000),
        selected_services,
        active_addon_keys_cur,
        event_type=str(event.event_type or ""),
    )

    if services_changed:
        # Lazily populate newly enabled core sections within their proportional budget cap
        if "venue" in selected_services:
            if venue_data.get("skipped") or not venue_data.get("options"):
                new_v = _build_venue_options(summary, service_cap=active_caps.get("venue"))
                venue_data = {"options": new_v, "selected_id": new_v[0]["id"] if new_v else None, "compare_ids": [], "skipped": False}
        else:
            venue_data["skipped"] = True

        if "food" in selected_services:
            if food_data.get("skipped") or not food_data.get("options"):
                food_data = _build_food_options(summary, summary.get("food_preference", "Both Vegetarian and Non-Vegetarian"), service_cap=active_caps.get("food"))
                food_data["skipped"] = False
        else:
            food_data["skipped"] = True

        if "decoration" in selected_services:
            if decoration_data.get("skipped") or not decoration_data.get("options"):
                decoration_data = _build_decoration_options(summary, summary.get("decoration_theme", "Modern"), service_cap=active_caps.get("decoration"))
                decoration_data["skipped"] = False
        else:
            decoration_data["skipped"] = True

        if "music" in selected_services:
            if music_data.get("skipped") or not music_data.get("options"):
                music_data = _build_music_options(summary, summary.get("music_preference", "DJ & Dance Setup"), service_cap=active_caps.get("music"))
                music_data["skipped"] = False
        else:
            music_data["skipped"] = True

        if "photography" in selected_services:
            if photography_data.get("skipped") or not photography_data.get("options"):
                photography_data = _build_photo_options(summary, summary.get("photography_preference", "Both Photo & Video"), service_cap=active_caps.get("photography"))
                photography_data["skipped"] = False
        else:
            photography_data["skipped"] = True

    if payload.get("recalibrate_to_budget"):
        # Rebuild ALL active service vendor/package lists to fit strictly within event.budget
        if "venue" in selected_services:
            new_v = _build_venue_options(summary, service_cap=active_caps.get("venue"))
            venue_data = {"options": new_v, "selected_id": new_v[0]["id"] if new_v else None, "compare_ids": [], "skipped": False}
        if "food" in selected_services:
            food_data = _build_food_options(summary, food_data.get("preference", "Both Vegetarian and Non-Vegetarian"), service_cap=active_caps.get("food"))
            food_data["skipped"] = False
        if "decoration" in selected_services:
            rebuilt_d = _build_decoration_options(summary, decoration_data.get("selected_style", summary.get("decoration_theme", "Modern")), service_cap=active_caps.get("decoration"))
            rebuilt_d["selected_stage"] = decoration_data.get("selected_stage") or rebuilt_d["selected_stage"]
            rebuilt_d["selected_seating"] = decoration_data.get("selected_seating") or rebuilt_d["selected_seating"]
            rebuilt_d["skipped"] = False
            decoration_data = rebuilt_d
        if "music" in selected_services:
            music_data = _build_music_options(summary, summary.get("music_preference", "DJ & Dance Setup"), service_cap=active_caps.get("music"))
            music_data["skipped"] = False
        if "photography" in selected_services:
            photography_data = _build_photo_options(summary, summary.get("photography_preference", "Both Photo & Video"), service_cap=active_caps.get("photography"))
            photography_data["skipped"] = False
        add_ests = summary.get("additional_services_estimates") or []
        addons_d = copy.deepcopy(summary.get("addons_data") or {})
        for a_item in add_ests:
            ak = a_item.get("key")
            if ak in active_caps:
                a_item["estimated_cost"] = active_caps[ak]
                addons_d[ak] = _build_addon_vendor_options(ak, a_item.get("label", "Service"), active_caps[ak], int(event.attendees or 100), event.event_type, event.location)
        summary["additional_services_estimates"] = add_ests
        summary["addons_data"] = addons_d

    # 3. Section-specific customizations (preserving previous choices in other sections)
    if payload.get("select_venue_id"):
        venue_data["selected_id"] = str(payload["select_venue_id"])
    if isinstance(payload.get("compare_venue_ids"), list):
        venue_data["compare_ids"] = [str(x) for x in payload["compare_venue_ids"][:3]]

    if payload.get("select_food_id"):
        target_fid = str(payload["select_food_id"])
        opts_now = food_data.get("options") or []
        if not opts_now or not any(r.get("combos") for r in opts_now):
            food_data["options"] = _build_food_options(summary, food_data.get("preference", "Both Vegetarian and Non-Vegetarian"))["options"]
        food_data["selected_id"] = target_fid
        matched_rest = next((r for r in (food_data.get("options") or []) if r.get("id") == target_fid), None)
        if matched_rest:
            g_cnt = max(1, int(food_data.get("guest_count") or event.attendees or 100))
            combos = matched_rest.get("combos") or []
            chosen_combo = combos[1] if len(combos) > 1 else (combos[0] if combos else None)
            r_plate = max(1.0, float((chosen_combo or matched_rest).get("price_per_plate") or 250.0))
            food_data["price_per_plate"] = r_plate
            food_data["selected_combo_id"] = chosen_combo["id"] if chosen_combo else ""
            food_data["selected_combo_name"] = chosen_combo["name"] if chosen_combo else matched_rest.get("name", "")
            food_data["is_custom_per_plate"] = False
            food_data["custom_menu"] = list((chosen_combo or {}).get("items") or matched_rest.get("signature_dishes") or [])
            food_data["estimated_cost"] = round(g_cnt * r_plate, 2)
    if payload.get("select_food_combo_id"):
        target_cid = str(payload["select_food_combo_id"])
        opts_now = food_data.get("options") or []
        if not opts_now or not any(r.get("combos") for r in opts_now):
            food_data["options"] = _build_food_options(summary, food_data.get("preference", "Both Vegetarian and Non-Vegetarian"))["options"]
        sel_rid = food_data.get("selected_id")
        cur_rest = next((r for r in (food_data.get("options") or []) if r.get("id") == sel_rid), None)
        chosen_combo = None
        if cur_rest:
            chosen_combo = next((c for c in (cur_rest.get("combos") or []) if c.get("id") == target_cid), None)
        if not chosen_combo:
            for r in (food_data.get("options") or []):
                found = next((c for c in (r.get("combos") or []) if c.get("id") == target_cid), None)
                if found:
                    chosen_combo = found
                    food_data["selected_id"] = r["id"]
                    break
        if chosen_combo:
            g_cnt = max(1, int(food_data.get("guest_count") or event.attendees or 100))
            c_plate = max(1.0, float(chosen_combo.get("price_per_plate") or 250.0))
            food_data["selected_combo_id"] = chosen_combo["id"]
            food_data["selected_combo_name"] = chosen_combo["name"]
            food_data["price_per_plate"] = c_plate
            food_data["is_custom_per_plate"] = False
            food_data["custom_menu"] = list(chosen_combo.get("items") or [])
            food_data["estimated_cost"] = round(g_cnt * c_plate, 2)
    if payload.get("food_preference"):
        food_data["preference"] = str(payload["food_preference"])
        summary["food_preference"] = food_data["preference"]
    if "custom_preference_note" in payload:
        food_data["custom_preference_note"] = str(payload.get("custom_preference_note") or "").strip()
    if payload.get("price_per_plate") not in (None, ""):
        try:
            food_data["price_per_plate"] = max(50.0, float(payload["price_per_plate"]))
        except (TypeError, ValueError):
            pass
    if "is_custom_per_plate" in payload:
        food_data["is_custom_per_plate"] = bool(payload["is_custom_per_plate"])
    if payload.get("food_guest_count") not in (None, ""):
        try:
            food_data["guest_count"] = max(1, int(payload["food_guest_count"]))
        except (TypeError, ValueError):
            pass
    if isinstance(payload.get("selected_categories"), dict):
        cleaned_cats: Dict[str, List[str]] = {}
        for cat_key, _, _ in INDIAN_WEDDING_FOOD_CATALOG:
            raw_list = payload["selected_categories"].get(cat_key) or []
            seen_cat = set()
            deduped = []
            for item in raw_list:
                s_item = str(item).strip()
                if s_item and s_item.lower() not in seen_cat:
                    seen_cat.add(s_item.lower())
                    deduped.append(s_item)
            cleaned_cats[cat_key] = deduped
        food_data["selected_categories"] = cleaned_cats
        food_data["custom_menu"] = _flatten_food_categories(cleaned_cats)
    if isinstance(payload.get("custom_menu"), list):
        seen_m = set()
        dedup_m = []
        for x in payload["custom_menu"]:
            sx = str(x).strip()
            if sx and sx.lower() not in seen_m:
                seen_m.add(sx.lower())
                dedup_m.append(sx)
        food_data["custom_menu"] = dedup_m
    if food_data and not food_data.get("skipped"):
        g_cnt = max(1, int(food_data.get("guest_count") or event.attendees or 100))
        p_plate = max(1.0, float(food_data.get("price_per_plate") or 250.0))
        food_data["guest_count"] = g_cnt
        food_data["price_per_plate"] = p_plate
        food_data["estimated_cost"] = round(g_cnt * p_plate, 2)

    if payload.get("select_decoration_id"):
        decoration_data["selected_id"] = str(payload["select_decoration_id"])
    if payload.get("decoration_style"):
        decoration_data["selected_style"] = str(payload["decoration_style"])
        summary["decoration_theme"] = decoration_data["selected_style"]
    if payload.get("decoration_stage"):
        decoration_data["selected_stage"] = str(payload["decoration_stage"])
    if payload.get("decoration_seating"):
        decoration_data["selected_seating"] = str(payload["decoration_seating"])

    if payload.get("select_music_id"):
        target_mid = str(payload["select_music_id"])
        m_opts = music_data.get("options") or []
        if not m_opts or not any(m.get("packages") for m in m_opts):
            music_data["options"] = _build_music_options(summary, summary.get("music_preference", "Curated DJ"))["options"]
        music_data["selected_id"] = target_mid
        matched_m = next((m for m in (music_data.get("options") or []) if m.get("id") == target_mid), None)
        if matched_m:
            pkgs = matched_m.get("packages") or []
            chosen_pkg = pkgs[1] if len(pkgs) > 1 else (pkgs[0] if pkgs else None)
            hrs = int(music_data.get("duration_hours") or 5)
            mult = 1.0 if hrs <= 5 else (1.15 if hrs <= 7 else 1.30)
            base_price = float((chosen_pkg or {}).get("price") or matched_m.get("estimated_cost") or 0)
            music_data["selected_package_id"] = chosen_pkg["id"] if chosen_pkg else ""
            music_data["selected_package_name"] = chosen_pkg["name"] if chosen_pkg else matched_m.get("entertainment_type", "")
            music_data["instruments"] = list((chosen_pkg or {}).get("instruments") or [])
            music_data["estimated_cost"] = round(base_price * mult, 2)
    if payload.get("select_music_package_id"):
        target_pid = str(payload["select_music_package_id"])
        m_opts = music_data.get("options") or []
        if not m_opts or not any(m.get("packages") for m in m_opts):
            music_data["options"] = _build_music_options(summary, summary.get("music_preference", "Curated DJ"))["options"]
        sel_mid = music_data.get("selected_id")
        cur_m = next((m for m in (music_data.get("options") or []) if m.get("id") == sel_mid), None)
        chosen_pkg = next((pk for pk in ((cur_m or {}).get("packages") or []) if pk.get("id") == target_pid), None)
        if not chosen_pkg:
            for m in (music_data.get("options") or []):
                found = next((pk for pk in (m.get("packages") or []) if pk.get("id") == target_pid), None)
                if found:
                    chosen_pkg = found
                    music_data["selected_id"] = m["id"]
                    break
        if chosen_pkg:
            hrs = int(music_data.get("duration_hours") or 5)
            mult = 1.0 if hrs <= 5 else (1.15 if hrs <= 7 else 1.30)
            music_data["selected_package_id"] = chosen_pkg["id"]
            music_data["selected_package_name"] = chosen_pkg["name"]
            music_data["instruments"] = list(chosen_pkg.get("instruments") or [])
            music_data["estimated_cost"] = round(float(chosen_pkg.get("price") or 0) * mult, 2)
    if payload.get("music_duration_hours") not in (None, ""):
        try:
            hrs = max(2, min(16, int(payload["music_duration_hours"])))
            music_data["duration_hours"] = hrs
            sel_mid = music_data.get("selected_id")
            cur_m = next((m for m in (music_data.get("options") or []) if m.get("id") == sel_mid), None)
            sel_pid = music_data.get("selected_package_id")
            chosen_pkg = next((pk for pk in ((cur_m or {}).get("packages") or []) if pk.get("id") == sel_pid), None)
            base_price = float((chosen_pkg or {}).get("price") or (cur_m or {}).get("estimated_cost") or music_data.get("estimated_cost") or 0)
            mult = 1.0 if hrs <= 5 else (1.15 if hrs <= 7 else 1.30)
            music_data["estimated_cost"] = round(base_price * mult, 2)
        except (TypeError, ValueError):
            pass
    if payload.get("music_arrangement_note"):
        music_data["arrangement_note"] = str(payload["music_arrangement_note"])

    if payload.get("select_photo_id"):
        target_pid = str(payload["select_photo_id"])
        p_opts = photography_data.get("options") or []
        if not p_opts or not any(ph.get("packages") for ph in p_opts):
            photography_data["options"] = _build_photo_options(summary, summary.get("photography_preference", "Both Photo & Video"))["options"]
        photography_data["selected_id"] = target_pid
        matched_ph = next((ph for ph in (photography_data.get("options") or []) if ph.get("id") == target_pid), None)
        if matched_ph:
            pkgs = matched_ph.get("packages") or []
            chosen_pkg = pkgs[1] if len(pkgs) > 1 else (pkgs[0] if pkgs else None)
            hrs = int(photography_data.get("duration_hours") or 5)
            mult = 1.0 if hrs <= 5 else (1.15 if hrs <= 8 else 1.30)
            base_price = float((chosen_pkg or {}).get("price") or matched_ph.get("estimated_cost") or 0)
            photography_data["selected_package_id"] = chosen_pkg["id"] if chosen_pkg else ""
            photography_data["selected_package_name"] = chosen_pkg["name"] if chosen_pkg else matched_ph.get("package_name", "")
            photography_data["deliverables"] = list((chosen_pkg or {}).get("deliverables") or [])
            photography_data["estimated_cost"] = round(base_price * mult, 2)
    if payload.get("select_photo_package_id"):
        target_pkid = str(payload["select_photo_package_id"])
        p_opts = photography_data.get("options") or []
        if not p_opts or not any(ph.get("packages") for ph in p_opts):
            photography_data["options"] = _build_photo_options(summary, summary.get("photography_preference", "Both Photo & Video"))["options"]
        sel_phid = photography_data.get("selected_id")
        cur_ph = next((ph for ph in (photography_data.get("options") or []) if ph.get("id") == sel_phid), None)
        chosen_pkg = next((pk for pk in ((cur_ph or {}).get("packages") or []) if pk.get("id") == target_pkid), None)
        if not chosen_pkg:
            for ph in (photography_data.get("options") or []):
                found = next((pk for pk in (ph.get("packages") or []) if pk.get("id") == target_pkid), None)
                if found:
                    chosen_pkg = found
                    photography_data["selected_id"] = ph["id"]
                    break
        if chosen_pkg:
            hrs = int(photography_data.get("duration_hours") or 5)
            mult = 1.0 if hrs <= 5 else (1.15 if hrs <= 8 else 1.30)
            photography_data["selected_package_id"] = chosen_pkg["id"]
            photography_data["selected_package_name"] = chosen_pkg["name"]
            photography_data["deliverables"] = list(chosen_pkg.get("deliverables") or [])
            photography_data["estimated_cost"] = round(float(chosen_pkg.get("price") or 0) * mult, 2)
    if payload.get("photo_duration_hours") not in (None, ""):
        try:
            hrs = max(2, min(24, int(payload["photo_duration_hours"])))
            photography_data["duration_hours"] = hrs
            sel_phid = photography_data.get("selected_id")
            cur_ph = next((ph for ph in (photography_data.get("options") or []) if ph.get("id") == sel_phid), None)
            sel_pkid = photography_data.get("selected_package_id")
            chosen_pkg = next((pk for pk in ((cur_ph or {}).get("packages") or []) if pk.get("id") == sel_pkid), None)
            base_price = float((chosen_pkg or {}).get("price") or (cur_ph or {}).get("estimated_cost") or photography_data.get("estimated_cost") or 0)
            mult = 1.0 if hrs <= 5 else (1.15 if hrs <= 8 else 1.30)
            photography_data["estimated_cost"] = round(base_price * mult, 2)
        except (TypeError, ValueError):
            pass

    # 4. Regenerate suggestions ONLY for the specified section while preserving all other sections
    regen = str(payload.get("regenerate_section") or "").strip().lower()
    if regen:
        seed = int(datetime.utcnow().timestamp()) % 7 + 1
        if regen == "venue":
            new_v = _build_venue_options(summary, seed_offset=seed, service_cap=active_caps.get("venue"))
            venue_data = {"options": new_v, "selected_id": new_v[0]["id"] if new_v else None, "compare_ids": []}
        elif regen == "food":
            rebuilt = _build_food_options(summary, food_data.get("preference", "Both Vegetarian and Non-Vegetarian"), seed_offset=seed, service_cap=active_caps.get("food"))
            food_data = rebuilt
        elif regen == "decoration":
            rebuilt = _build_decoration_options(summary, decoration_data.get("selected_style", "Modern Royal Blue & Floral Glow"), seed_offset=seed, service_cap=active_caps.get("decoration"))
            rebuilt["selected_stage"] = decoration_data.get("selected_stage") or rebuilt["selected_stage"]
            rebuilt["selected_seating"] = decoration_data.get("selected_seating") or rebuilt["selected_seating"]
            decoration_data = rebuilt
        elif regen == "music":
            music_data = _build_music_options(summary, summary.get("music_preference", "Curated DJ"), seed_offset=seed, service_cap=active_caps.get("music"))
        elif regen == "photography":
            photography_data = _build_photo_options(summary, summary.get("photography_preference", "Candid Photography"), seed_offset=seed, service_cap=active_caps.get("photography"))
        elif regen.startswith("add_"):
            addons_data = copy.deepcopy(summary.get("addons_data") or {})
            add_item = next((x for x in (summary.get("additional_services_estimates") or []) if x.get("key") == regen), None)
            if add_item:
                addons_data[regen] = _build_addon_vendor_options(
                    regen,
                    add_item.get("label", "Service"),
                    float(active_caps.get(regen) or add_item.get("estimated_cost", 5000)),
                    int(event.attendees or 100),
                    event.event_type,
                    event.location,
                    seed_offset=seed,
                )
                summary["addons_data"] = addons_data

    # Select vendor for Gifts / Optional Extras
    if isinstance(payload.get("select_addon_vendor"), dict):
        ak = str(payload["select_addon_vendor"].get("addon_key") or "")
        vid = str(payload["select_addon_vendor"].get("vendor_id") or "")
        addons_data = copy.deepcopy(summary.get("addons_data") or {})
        if ak in addons_data and vid:
            addons_data[ak]["selected_id"] = vid
            summary["addons_data"] = addons_data

    # Update inline event details when edited from Event Details workflow step
    if isinstance(payload.get("event_details"), dict):
        ed = payload["event_details"]
        if str(ed.get("title") or "").strip():
            event.title = str(ed["title"]).strip()[:200]
            summary["title"] = event.title
        if ed.get("event_date"):
            parsed_d = parse_event_date(str(ed["event_date"]))
            if parsed_d:
                event.event_date = parsed_d
                summary["event_date"] = parsed_d.isoformat()
        if ed.get("event_time"):
            event.event_time = normalize_12h_time(str(ed["event_time"]))
            summary["event_time"] = event.event_time
        if str(ed.get("decoration_theme") or "").strip():
            summary["decoration_theme"] = str(ed["decoration_theme"]).strip()

    # Dynamic Workflow Stepper progression & navigation persistence
    wf_prog = summary.get("workflow_progress")
    if not wf_prog or not isinstance(wf_prog.get("steps"), list):
        wf_prog = _build_workflow_steps(selected_services, summary.get("additional_services_estimates") or [])

    if services_changed:
        # Rebuild stepper strictly from current YES services while keeping completed statuses & current focus valid
        prev_cur = wf_prog.get("current_step_key")
        prev_status = {s["key"]: s["status"] for s in wf_prog.get("steps", [])}
        wf_prog = _build_workflow_steps(selected_services, summary.get("additional_services_estimates") or [])
        valid_keys = [s["key"] for s in wf_prog["steps"]]
        for st in wf_prog["steps"]:
            if prev_status.get(st["key"]) == "completed":
                st["status"] = "completed"
            elif st["status"] == "current":
                st["status"] = "pending"
        target_cur = prev_cur if prev_cur in valid_keys else next(
            (s["key"] for s in wf_prog["steps"] if s["status"] != "completed"),
            wf_prog["steps"][-1]["key"],
        )
        wf_prog["current_step_key"] = target_cur
        for st in wf_prog["steps"]:
            if st["key"] == target_cur and st["status"] != "completed":
                st["status"] = "current"

    steps_list = wf_prog["steps"]
    if payload.get("complete_step_key"):
        ck = str(payload["complete_step_key"])
        cur_idx = -1
        for idx, st in enumerate(steps_list):
            if st["key"] == ck:
                st["status"] = "completed"
                cur_idx = idx
            elif st["status"] == "current":
                st["status"] = "pending"
        # Advance to the next uncompleted step in workflow order
        next_step = None
        for idx in range(cur_idx + 1, len(steps_list)):
            if steps_list[idx]["status"] != "completed":
                next_step = steps_list[idx]
                break
        if not next_step:
            next_step = next((s for s in steps_list if s["status"] != "completed"), steps_list[-1])
        if next_step["key"] != ck:
            next_step["status"] = "current"
        wf_prog["current_step_key"] = next_step["key"]
    elif payload.get("select_step_key"):
        sk = str(payload["select_step_key"])
        if any(s["key"] == sk for s in steps_list):
            for st in steps_list:
                if st["status"] == "current":
                    st["status"] = "pending"
                if st["key"] == sk and st["status"] != "completed":
                    st["status"] = "current"
            wf_prog["current_step_key"] = sk

    summary["workflow_progress"] = _sync_workflow_progress_counts(wf_prog)

    # 5. Checklist toggling or custom task addition
    if isinstance(payload.get("checklist"), list):
        checklist = payload["checklist"]
    elif payload.get("toggle_checklist_id"):
        tid = str(payload["toggle_checklist_id"])
        for item in checklist:
            if item.get("id") == tid:
                item["done"] = not bool(item.get("done"))

    # 6. Recalculate dynamic budget
    merged_draft = {
        "extracted_summary": summary,
        "selected_services": selected_services,
        "venue_data": venue_data,
        "food_data": food_data,
        "decoration_data": decoration_data,
        "music_data": music_data,
        "photography_data": photography_data,
    }
    budget_summary = recalculate_budget_summary(merged_draft, float(event.budget), event.currency)

    planner_state.extracted_summary = summary
    planner_state.selected_services = selected_services
    planner_state.venue_data = venue_data
    planner_state.food_data = food_data
    planner_state.decoration_data = decoration_data
    planner_state.music_data = music_data
    planner_state.photography_data = photography_data
    planner_state.budget_summary = budget_summary
    planner_state.checklist = checklist
    planner_state.is_saved = bool(payload.get("save_plan", True))
    for col_name in (
        "extracted_summary",
        "selected_services",
        "venue_data",
        "food_data",
        "decoration_data",
        "music_data",
        "photography_data",
        "budget_summary",
        "checklist",
    ):
        flag_modified(planner_state, col_name)

    _sync_event_budget_plan(event, budget_summary)
    db.session.commit()
    return get_full_planner_payload(event, planner_state)


def build_live_expense_tracker(event: Event, budget_summary: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Compute real-time financial tracking strictly from DB Payment + EventExpense records.

    Calculation rules:
    - Remaining estimated budget = Total Budget - Estimated Cost
    - Available budget = Total Budget - Actual Spent
    - Budget overrun = Actual Spent - Total Budget, only when positive
    - Never treat estimated costs as actual payments
    """
    b_sum = budget_summary or {}
    total_budget = round(float(event.budget or b_sum.get("total_budget") or 0.0), 2)
    estimated_total = round(float(b_sum.get("total_estimated_cost") or 0.0), 2)
    categories = list(b_sum.get("categories") or [])

    payments = (
        Payment.query.filter_by(event_id=event.id)
        .order_by(Payment.created_at.desc(), Payment.id.desc())
        .all()
    )
    expenses = (
        EventExpense.query.filter_by(event_id=event.id)
        .order_by(EventExpense.expense_date.desc(), EventExpense.id.desc())
        .all()
    )

    verified_pay_rows = [
        p for p in payments if (p.status or "").strip() in ("Fully Paid", "Paid", "Verified")
    ]
    awaiting_pay_rows = [
        p for p in payments if (p.status or "").strip() == "Awaiting Verification"
    ]

    verified_payments_total = round(sum(float(p.amount or 0.0) for p in verified_pay_rows), 2)
    awaiting_payments_total = round(sum(float(p.amount or 0.0) for p in awaiting_pay_rows), 2)

    paid_expenses_total = round(
        sum(float(e.amount or 0.0) for e in expenses if (e.status or "").strip().lower() == "paid"),
        2,
    )
    pending_expenses_db = round(
        sum(float(e.amount or 0.0) for e in expenses if (e.status or "").strip().lower() == "pending"),
        2,
    )

    actual_spent = round(verified_payments_total + paid_expenses_total, 2)
    pending_expenses = round(pending_expenses_db + awaiting_payments_total, 2)

    remaining_estimated_budget = round(total_budget - estimated_total, 2)
    available_budget = round(total_budget - actual_spent, 2)
    budget_overrun = round(actual_spent - total_budget, 2) if actual_spent > total_budget else 0.0
    estimated_overrun = round(estimated_total - total_budget, 2) if estimated_total > total_budget else 0.0

    # Group direct EventExpense records by service_key
    direct_paid_by_key: Dict[str, float] = {}
    direct_pending_by_key: Dict[str, float] = {}
    extra_keys: Dict[str, str] = {}
    known_keys = {str(c.get("key") or "") for c in categories}

    for exp in expenses:
        sk = str(exp.service_key or "other")
        amt = float(exp.amount or 0.0)
        if (exp.status or "").strip().lower() == "paid":
            direct_paid_by_key[sk] = direct_paid_by_key.get(sk, 0.0) + amt
        elif (exp.status or "").strip().lower() == "pending":
            direct_pending_by_key[sk] = direct_pending_by_key.get(sk, 0.0) + amt
        if sk not in known_keys and sk not in extra_keys:
            extra_keys[sk] = exp.service_name or sk.replace("_", " ").title()

    # Proportionally reflect verified/awaiting checkout Payment across planned services (for chart & table accuracy)
    cat_est_sum = sum(max(0.0, float(c.get("estimated_cost") or 0.0)) for c in categories)
    alloc_paid_by_key: Dict[str, float] = {}
    alloc_pend_by_key: Dict[str, float] = {}

    if categories and cat_est_sum > 0:
        if verified_payments_total > 0:
            running = 0.0
            for idx, cat in enumerate(categories):
                ck = str(cat.get("key") or f"svc_{idx}")
                ce = max(0.0, float(cat.get("estimated_cost") or 0.0))
                if idx == len(categories) - 1:
                    share = round(max(0.0, verified_payments_total - running), 2)
                else:
                    share = round(verified_payments_total * (ce / cat_est_sum), 2)
                    running += share
                alloc_paid_by_key[ck] = share
        if awaiting_payments_total > 0:
            running_p = 0.0
            for idx, cat in enumerate(categories):
                ck = str(cat.get("key") or f"svc_{idx}")
                ce = max(0.0, float(cat.get("estimated_cost") or 0.0))
                if idx == len(categories) - 1:
                    share_p = round(max(0.0, awaiting_payments_total - running_p), 2)
                else:
                    share_p = round(awaiting_payments_total * (ce / cat_est_sum), 2)
                    running_p += share_p
                alloc_pend_by_key[ck] = share_p

    service_rows: List[Dict[str, Any]] = []
    for cat in categories:
        sk = str(cat.get("key") or "service")
        est_cost = round(float(cat.get("estimated_cost") or 0.0), 2)
        svc_actual = round(direct_paid_by_key.get(sk, 0.0) + alloc_paid_by_key.get(sk, 0.0), 2)
        svc_pending = round(direct_pending_by_key.get(sk, 0.0) + alloc_pend_by_key.get(sk, 0.0), 2)
        variance = round(est_cost - svc_actual, 2)

        if svc_actual > est_cost and est_cost > 0:
            svc_status = "Over Estimate"
        elif svc_actual >= est_cost and est_cost > 0:
            svc_status = "Paid"
        elif svc_actual > 0:
            svc_status = "Partially Paid"
        elif svc_pending > 0:
            svc_status = "Pending"
        else:
            svc_status = "Not Paid"

        service_rows.append(
            {
                "service_key": sk,
                "service_name": cat.get("name", sk.title()),
                "vendor_name": cat.get("vendor_name") or "Planned Service",
                "estimated_cost": est_cost,
                "actual_spent": svc_actual,
                "pending_amount": svc_pending,
                "variance": variance,
                "status": svc_status,
            }
        )

    for ek, elabel in extra_keys.items():
        svc_actual = round(direct_paid_by_key.get(ek, 0.0), 2)
        svc_pending = round(direct_pending_by_key.get(ek, 0.0), 2)
        service_rows.append(
            {
                "service_key": ek,
                "service_name": elabel,
                "vendor_name": "Recorded Additional Expense",
                "estimated_cost": 0.0,
                "actual_spent": svc_actual,
                "pending_amount": svc_pending,
                "variance": round(-svc_actual, 2),
                "status": "Paid" if svc_actual > 0 else ("Pending" if svc_pending > 0 else "Not Paid"),
            }
        )

    # Fallback row if event has a verified/awaiting checkout payment before service categories exist
    if (not categories or cat_est_sum <= 0) and (verified_payments_total > 0 or awaiting_payments_total > 0):
        service_rows.append(
            {
                "service_key": "checkout_payment",
                "service_name": "Full Event Checkout Settlement",
                "vendor_name": "UPI Full Payment",
                "estimated_cost": estimated_total,
                "actual_spent": verified_payments_total,
                "pending_amount": awaiting_payments_total,
                "variance": round(estimated_total - verified_payments_total, 2),
                "status": "Paid" if verified_payments_total > 0 else "Pending",
            }
        )

    # Unified chronological expense & payment history from DB
    expense_history: List[Dict[str, Any]] = []
    for p in payments:
        p_d = p.to_dict()
        expense_history.append(
            {
                "entry_id": f"pay_{p.id}",
                "source": "payment",
                "record_id": p.id,
                "title": f"Full Event Checkout ({p.transaction_ref})",
                "service_name": "Complete Event Payment",
                "vendor_name": p.payment_method or "UPI QR",
                "amount": round(float(p.amount or 0.0), 2),
                "status": p_d["status"],
                "date": p_d.get("payment_date") or p_d.get("created_at"),
                "notes": p.rejection_reason if p.status == "Rejected" else "100% Full Transaction via UPI Checkout",
                "can_delete": False,
            }
        )
    for exp in expenses:
        expense_history.append(
            {
                "entry_id": f"exp_{exp.id}",
                "source": "expense",
                "record_id": exp.id,
                "title": exp.service_name,
                "service_name": exp.service_name,
                "vendor_name": exp.vendor_name or "Direct Vendor Expense",
                "amount": round(float(exp.amount or 0.0), 2),
                "status": exp.status,
                "date": exp.expense_date.isoformat() if exp.expense_date else (exp.created_at.isoformat() if exp.created_at else None),
                "notes": exp.notes or "",
                "can_delete": True,
            }
        )
    expense_history.sort(key=lambda x: str(x.get("date") or ""), reverse=True)

    return {
        "total_allocated_budget": total_budget,
        "estimated_total_cost": estimated_total,
        "remaining_estimated_budget": remaining_estimated_budget,
        "actual_amount_spent": actual_spent,
        "pending_expenses": pending_expenses,
        "available_budget": available_budget,
        "budget_overrun": budget_overrun,
        "is_actual_overrun": budget_overrun > 0,
        "estimated_overrun": estimated_overrun,
        "is_estimated_overrun": estimated_overrun > 0,
        "verified_payments_total": verified_payments_total,
        "paid_expenses_total": paid_expenses_total,
        "service_rows": service_rows,
        "expense_history": expense_history,
        "currency": event.currency or "INR",
    }


def get_full_planner_payload(event: Event, planner_state: AIPlannerState) -> Dict[str, Any]:
    planner_dict = planner_state.to_dict()
    expense_tracker = build_live_expense_tracker(event, planner_dict.get("budget_summary") or {})
    return {
        "event": event.to_dict(include_requirements=True),
        "planner": planner_dict,
        "expense_tracker": expense_tracker,
        "categories": EVENT_SELECTION_CATEGORIES,
    }
