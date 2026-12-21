"""Shared utility helpers for currency formatting, validation, and date handling."""

import re
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

CURRENCY_SYMBOLS = {
    "INR": "₹",
    "USD": "$",
    "EUR": "€",
    "GBP": "£",
}

EVENT_CATEGORIES = [
    "College Fest",
    "Technical Symposium",
    "Workshop",
    "Conference",
    "Corporate Meeting",
    "Wedding",
    "Birthday",
    "Music Concert",
    "Seminar",
    "Charity Event",
    "Other",
]


def get_currency_symbol(currency: str) -> str:
    return CURRENCY_SYMBOLS.get((currency or "INR").upper(), currency.upper() + " ")


def format_money(amount: float, currency: str = "INR") -> str:
    sym = get_currency_symbol(currency)
    return f"{sym}{amount:,.2f}"


def currency_multiplier(currency: str) -> float:
    """Convert base INR benchmark figures roughly into target currency scale."""
    code = (currency or "INR").upper()
    rates = {
        "INR": 1.0,
        "USD": 0.012,
        "EUR": 0.011,
        "GBP": 0.0095,
    }
    return rates.get(code, 1.0)


MIN_EVENT_BUDGET_INR = 100.0
MAX_EVENT_BUDGET_INR = 10_000_000.0


def classify_budget_tier(budget: float, currency: str = "INR") -> Dict[str, Any]:
    """Map any budget (₹100 to ₹1,00,00,000) into a consistent planning tier across all 7 AI agents."""
    mult = currency_multiplier(currency) or 1.0
    inr_equiv = float(budget or 0.0) / mult if mult > 0 else float(budget or 0.0)
    if inr_equiv < 1000:
        return {
            "key": "basic",
            "label": "Basic / DIY Plan",
            "inr_equivalent": round(inr_equiv, 2),
            "target_utilization": 0.94,
            "venue_share": 0.20,
            "catering_style": "Light refreshments, homemade snacks & shared water dispensers",
            "decor_style": "DIY paper garlands, digital poster/screen welcome & minimalist backdrop",
            "equipment_style": "Portable Bluetooth speaker, smartphone tripod & indoor room lighting",
            "photo_style": "Designated volunteer smartphone/mirrorless candid coverage",
            "staff_style": "Host + 1-2 volunteer helpers",
            "transport_style": "Public transit / shared carpool coordination",
        }
    if inr_equiv < 10000:
        return {
            "key": "small",
            "label": "Small Value Plan",
            "inr_equivalent": round(inr_equiv, 2),
            "target_utilization": 0.95,
            "venue_share": 0.24,
            "catering_style": "Curated snack boxes, tea/coffee counter & budget platter servings",
            "decor_style": "Compact balloon/floral arch, welcome standee & warm string lights",
            "equipment_style": "Compact active PA speaker with 1 wireless mic & portable projector",
            "photo_style": "Part-time freelance photographer + digital photo folder",
            "staff_style": "Compact 2-3 person coordination & hospitality crew",
            "transport_style": "Local auto/cab shuttle reimbursement & equipment van",
        }
    if inr_equiv < 100000:
        return {
            "key": "medium",
            "label": "Medium Balanced Plan",
            "inr_equivalent": round(inr_equiv, 2),
            "target_utilization": 0.96,
            "venue_share": 0.27,
            "catering_style": "Balanced single-entree buffet, mocktails & welcome refreshments",
            "decor_style": "Themed stage backdrop, floral centerpieces & branded entrance",
            "equipment_style": "Dual PA speakers, 2 wireless mics, projector & ambient LED wash",
            "photo_style": "Professional event photography & highlight photo gallery",
            "staff_style": "Dedicated event lead, registration desk & logistics crew",
            "transport_style": "Local van transport & guest speaker cab transfers",
        }
    if inr_equiv < 1000000:
        return {
            "key": "premium",
            "label": "Premium Curated Plan",
            "inr_equivalent": round(inr_equiv, 2),
            "target_utilization": 0.96,
            "venue_share": 0.28,
            "catering_style": "Multi-cuisine gourmet buffet, live snack counters & dessert bar",
            "decor_style": "Bespoke floral & LED arch installations with curated lounge styling",
            "equipment_style": "Pro line-array audio, DMX stage lighting, dual 4K screens & live mix",
            "photo_style": "Candid photography + HD highlight film & same-day edits",
            "staff_style": "Full-service production crew, ushers & licensed security marshals",
            "transport_style": "Dedicated guest sedans & attendee shuttle transfers",
        }
    return {
        "key": "luxury",
        "label": "Luxury Grand Plan",
        "inr_equivalent": round(inr_equiv, 2),
        "target_utilization": 0.97,
        "venue_share": 0.30,
        "catering_style": "Chef-curated royal banquet, artisanal live kitchens & beverage concierges",
        "decor_style": "Signature architectural stage, luxury florals, chandeliers & interactive zones",
        "equipment_style": "Concert-grade line-array, panoramic LED wall, laser rig & broadcast feeds",
        "photo_style": "Editorial photography team, 4K cinema crew & aerial drone coverage",
        "staff_style": "Executive concierge team, multi-zone stage managers & VIP security detail",
        "transport_style": "Chauffeur-driven VIP sedans, AC charter coaches & cargo fleet",
    }


def parse_event_date(date_str: str) -> Optional[date]:
    if not date_str:
        return None
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(date_str.strip(), fmt).date()
        except ValueError:
            continue
    return None


def parse_time_components(raw_time: str) -> Optional[datetime]:
    """Parse either 12-hour (e.g. 09:30 AM, 2:30 PM) or 24-hour (09:30, 14:30) time strings cleanly."""
    if not raw_time or not isinstance(raw_time, str):
        return None
    s = re.sub(r"\s+", " ", raw_time.strip().upper())
    for fmt in ("%I:%M %p", "%I:%M%p", "%H:%M", "%H:%M:%S"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    return None


def normalize_12h_time(raw_time: str, default_time: str = "09:30 AM") -> str:
    """Normalize any valid time input into strict 12-hour AM/PM format (e.g. '09:30 AM', '02:30 PM')."""
    parsed = parse_time_components(raw_time)
    if parsed is None:
        fallback = parse_time_components(default_time)
        return fallback.strftime("%I:%M %p") if fallback else "09:30 AM"
    return parsed.strftime("%I:%M %p")


def parse_event_datetime(event_date_val: date, raw_time: str, default_time: str = "09:30 AM") -> datetime:
    """Combine event date + 12h/24h start time into a full datetime for accurate AM/PM duration math."""
    parsed_t = parse_time_components(raw_time) or parse_time_components(default_time) or datetime.strptime("09:30 AM", "%I:%M %p")
    return datetime(
        year=event_date_val.year,
        month=event_date_val.month,
        day=event_date_val.day,
        hour=parsed_t.hour,
        minute=parsed_t.minute,
    )


def compute_event_status(event_date_val: date, current_status: str = "draft") -> str:
    """Return dynamic status honoring 'draft' vs 'planned'/'upcoming'/'completed'."""
    if current_status == "draft":
        return "draft"
    today = date.today()
    if event_date_val < today:
        return "completed"
    return "upcoming"


def validate_event_payload(data: Dict[str, Any], partial: bool = False) -> Tuple[bool, List[str]]:
    errors: List[str] = []
    if not partial:
        required_fields = ["title", "event_type", "description", "event_date", "location", "attendees", "duration_hours", "budget"]
        for field in required_fields:
            val = data.get(field)
            if val is None or (isinstance(val, str) and not val.strip()):
                errors.append(f"Field '{field}' is required.")

    if "attendees" in data and data["attendees"] is not None:
        try:
            att = int(data["attendees"])
            if att <= 0 or att > 500000:
                errors.append("Attendees must be between 1 and 500,000.")
        except (TypeError, ValueError):
            errors.append("Attendees must be a valid integer.")

    if "duration_hours" in data and data["duration_hours"] is not None:
        try:
            dur = float(data["duration_hours"])
            if dur <= 0 or dur > 240:
                errors.append("Duration hours must be between 0.5 and 240.")
        except (TypeError, ValueError):
            errors.append("Duration hours must be a valid number.")

    if "budget" in data and data["budget"] is not None:
        try:
            b = float(data["budget"])
            cur = str(data.get("currency") or "INR").upper()
            mult = currency_multiplier(cur) or 1.0
            b_inr = b / mult if mult > 0 else b
            if b <= 0 or b_inr < MIN_EVENT_BUDGET_INR - 0.01:
                errors.append("Budget must be at least ₹100.")
            elif b_inr > MAX_EVENT_BUDGET_INR + 0.01:
                errors.append("Budget cannot exceed ₹1,00,00,000 (1 Crore).")
        except (TypeError, ValueError):
            errors.append("Budget must be a valid number.")

    if "event_date" in data and data["event_date"]:
        if parse_event_date(str(data["event_date"])) is None:
            errors.append("Invalid event_date format. Expected YYYY-MM-DD.")

    if "event_time" in data and data["event_time"] not in (None, ""):
        if parse_time_components(str(data["event_time"])) is None:
            errors.append("Invalid event_time format. Expected 12-hour AM/PM time (e.g. 09:30 AM).")

    return len(errors) == 0, errors


E164_REGEX = re.compile(r"^\+[1-9]\d{6,14}$")
INDIA_LOCAL_REGEX = re.compile(r"^0?([6-9]\d{9})$")


def normalize_e164_phone(raw_phone: str, default_country_code: str = "+91") -> Tuple[Optional[str], Optional[str]]:
    """Validate and normalize Indian or international phone numbers into strict E.164 format."""
    if not raw_phone or not isinstance(raw_phone, str):
        return None, "Mobile number is required."
    cleaned = re.sub(r"[\s\-().]", "", raw_phone.strip())
    if cleaned.startswith("00"):
        cleaned = "+" + cleaned[2:]

    if cleaned.startswith("+"):
        if not E164_REGEX.match(cleaned):
            return None, "Enter a valid mobile number with country code (e.g., +919876543210 or +14155552671)."
        return cleaned, None

    # Allow 10-digit Indian mobile numbers (e.g., 9876543210 or 09876543210)
    m_in = INDIA_LOCAL_REGEX.match(cleaned)
    if m_in:
        candidate = f"{default_country_code}{m_in.group(1)}"
        if E164_REGEX.match(candidate):
            return candidate, None

    # Allow bare 91XXXXXXXXXX
    if cleaned.startswith("91") and len(cleaned) == 12 and cleaned[2] in "6789" and cleaned.isdigit():
        return "+" + cleaned, None

    return None, "Invalid mobile number. Enter a 10-digit mobile number (e.g. 9876543210) or include country code (+91... / +1...)."


def mask_email(email: str) -> str:
    if not email or "@" not in email:
        return "***"
    local, domain = email.split("@", 1)
    if len(local) <= 2:
        masked_local = local[0] + "*"
    else:
        masked_local = local[:2] + "*" * min(5, len(local) - 2)
    return f"{masked_local}@{domain}"


def mask_phone(phone: str) -> str:
    if not phone or len(phone) < 6:
        return "***"
    return phone[:3] + "*" * max(3, len(phone) - 7) + phone[-4:]
