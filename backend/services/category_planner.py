"""Category-specific normalization and AI planning execution service."""

import json
from typing import Any, Dict, List, Tuple

from backend.agents.coordinator_agent import CoordinatorAgent
from backend.extensions import db
from backend.models.event import Event, EventRequirement
from backend.utils.helpers import normalize_12h_time, parse_event_date, validate_event_payload


VALID_CATEGORY_SLUGS = {
    "college-fests",
    "corporate-summits",
    "weddings",
    "music-concerts",
    "birthday-galas",
    "catering-decor-venues",
}


def build_event_payload_from_category(slug: str, data: Dict[str, Any]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Map category-specific form fields into canonical event + requirements structures."""
    slug = slug.strip().lower()
    currency = str(data.get("currency") or "INR").upper()
    ev_date = str(data.get("event_date") or "").strip()
    ev_time_raw = str(data.get("event_time") or "").strip()
    ev_time = normalize_12h_time(ev_time_raw, "10:00 AM") if ev_time_raw else ""
    duration = float(data.get("duration_hours") or 6.0)
    budget = float(data.get("budget") or 0)

    if slug == "college-fests":
        college_name = str(data.get("college_name") or "").strip()
        event_name = str(data.get("event_name") or "").strip()
        participants = int(data.get("participants_count") or 100)
        audience = int(data.get("expected_audience") or participants)
        stages = int(data.get("number_of_stages") or 1)
        tech_req = str(data.get("technical_requirements") or "").strip()
        food_accomm = str(data.get("food_accommodation") or "").strip()
        venue = str(data.get("venue_details") or "").strip()
        title = f"{event_name} — {college_name}" if college_name and event_name else (event_name or "College Fest & Symposium")
        event_data = {
            "title": title,
            "event_type": "College Fest",
            "description": f"Inter-college fest & technical symposium hosted by {college_name or 'Campus'} featuring {stages} stage(s), {participants} active participants, and {audience} expected audience.",
            "event_date": ev_date,
            "event_time": ev_time or "10:00 AM",
            "location": venue or f"{college_name} Campus Auditorium".strip(),
            "attendees": max(participants, audience),
            "duration_hours": duration,
            "budget": budget,
            "currency": currency,
        }
        req_data = {
            "category_slug": slug,
            "required_services": ["Venue", "Catering", "Decoration", "Sound systems", "Lighting", "Photography", "Event management"],
            "food_requirements": food_accomm,
            "decoration_requirements": f"Multi-stage fest branding across {stages} stage(s) at {college_name}".strip(),
            "av_requirements": tech_req or f"Stage PA, projectors & tech setups for {stages} stage(s)",
            "seating_requirements": f"Auditorium & open fest seating for {max(participants, audience)} guests",
            "transportation_requirements": "Campus shuttle & guest speaker transit",
            "target_audience": "College Students & Faculty",
            "category_details": {
                "college_name": college_name,
                "event_name": event_name,
                "participants_count": participants,
                "expected_audience": audience,
                "number_of_stages": stages,
                "technical_requirements": tech_req,
                "accommodation_requirements": food_accomm,
                "venue_details": venue,
            },
        }
    elif slug == "corporate-summits":
        company = str(data.get("company_name") or "").strip()
        corp_type = str(data.get("event_type") or "Conference").strip()
        attendees = int(data.get("attendees") or 150)
        hall_req = str(data.get("hall_requirements") or "").strip()
        av_req = str(data.get("av_requirements") or "").strip()
        catering_req = str(data.get("catering_requirements") or "").strip()
        speakers = str(data.get("speaker_details") or "").strip()
        title = f"{company} {corp_type}".strip() if company else corp_type
        event_data = {
            "title": title,
            "event_type": corp_type if corp_type in ("Conference", "Corporate Meeting", "Seminar", "Workshop") else "Conference",
            "description": f"Corporate {corp_type} organized by {company or 'Enterprise Host'} with speakers: {speakers or 'Executive Leadership Panel'}.",
            "event_date": ev_date,
            "event_time": ev_time or "09:30 AM",
            "location": hall_req or f"{company} Convention Hall".strip(),
            "attendees": attendees,
            "duration_hours": duration or 7.0,
            "budget": budget,
            "currency": currency,
        }
        req_data = {
            "category_slug": slug,
            "required_services": ["Venue", "Catering", "Sound systems", "Photography", "Event management"],
            "food_requirements": catering_req or "Executive buffet lunch & barista coffee breaks",
            "decoration_requirements": f"Branded corporate stage & keynote podium for {company or 'Summit'}",
            "av_requirements": av_req or "Dual HD LED screens, lapel mics, hybrid streaming",
            "seating_requirements": hall_req or "Theater & roundtable conference hall layout",
            "transportation_requirements": "Executive airport transfers for keynote speakers",
            "target_audience": "Corporate Executives, Industry Leaders & Delegates",
            "category_details": {
                "company_name": company,
                "corp_event_type": corp_type,
                "hall_requirements": hall_req,
                "speaker_details": speakers,
            },
        }
    elif slug == "weddings":
        ceremony = str(data.get("ceremony_type") or "Wedding & Reception").strip()
        guests = int(data.get("attendees") or 300)
        theme = str(data.get("wedding_theme") or "Royal Floral Elegance").strip()
        decor_pref = str(data.get("decoration_preferences") or "").strip()
        cater_pref = str(data.get("catering_preferences") or "").strip()
        photo_video = str(data.get("photography_videography") or "").strip()
        venue_req = str(data.get("venue_requirements") or "").strip()
        event_data = {
            "title": f"{ceremony} — {theme}",
            "event_type": "Wedding",
            "description": f"{ceremony} celebration styled in '{theme}' theme for {guests} guests with {photo_video or 'candid photography & 4K cinema coverage'}.",
            "event_date": ev_date,
            "event_time": ev_time or "06:00 PM",
            "location": venue_req or "Grand Banquet & Lawn Venue",
            "attendees": guests,
            "duration_hours": duration or 6.0,
            "budget": budget,
            "currency": currency,
        }
        req_data = {
            "category_slug": slug,
            "required_services": ["Venue", "Catering", "Decoration", "Photography", "Videography", "Lighting", "Sound systems"],
            "food_requirements": cater_pref or "Multi-cuisine wedding banquet & live dessert counters",
            "decoration_requirements": decor_pref or f"{theme} floral mandap, chandeliers & aisle decor",
            "av_requirements": photo_video or "Ceremony acoustic PA, warm uplighting & 4K drone cinema",
            "seating_requirements": f"Round banquet seating + VIP family lounge for {guests} guests",
            "transportation_requirements": "Bridal car & family guest shuttle vans",
            "target_audience": "Families, Relatives & Invited Wedding Guests",
            "category_details": {
                "ceremony_type": ceremony,
                "wedding_theme": theme,
                "decoration_preferences": decor_pref,
                "catering_preferences": cater_pref,
                "photography_videography": photo_video,
                "venue_requirements": venue_req,
            },
        }
    elif slug == "music-concerts":
        concert_name = str(data.get("concert_name") or "Live Music Night").strip()
        genre = str(data.get("music_genre") or "Live Fusion & Indie").strip()
        audience = int(data.get("attendees") or 800)
        stage_req = str(data.get("stage_requirements") or "").strip()
        sound_light = str(data.get("sound_lighting") or "").strip()
        artists = str(data.get("artist_details") or "").strip()
        security = str(data.get("security_requirements") or "").strip()
        event_data = {
            "title": concert_name,
            "event_type": "Music Concert",
            "description": f"{genre} concert featuring {artists or 'live headliner band'} for {audience} fans. Stage: {stage_req or 'Main outdoor concert truss'}.",
            "event_date": ev_date,
            "event_time": ev_time or "06:30 PM",
            "location": stage_req or "Open-Air Concert Arena",
            "attendees": audience,
            "duration_hours": duration or 4.5,
            "budget": budget,
            "currency": currency,
        }
        req_data = {
            "category_slug": slug,
            "required_services": ["Venue", "Sound systems", "Lighting", "Videography", "Photography", "Event management"],
            "food_requirements": "Artist green-room hospitality + food truck & beverage stalls",
            "decoration_requirements": f"{genre} LED backdrop & VIP fan-pit branding",
            "av_requirements": sound_light or "Line-array PA, subwoofers, DMX lasers & stage monitors",
            "seating_requirements": "Standing fan pit + VIP seated deck",
            "transportation_requirements": "Artist convoy & production gear trucks",
            "target_audience": f"{genre} Music Fans & Youth Audience",
            "category_details": {
                "concert_name": concert_name,
                "music_genre": genre,
                "stage_requirements": stage_req,
                "sound_lighting": sound_light,
                "artist_details": artists,
                "security_requirements": security,
            },
        }
    elif slug == "birthday-galas":
        person = str(data.get("person_name") or "Guest of Honor").strip()
        occasion = str(data.get("occasion_type") or "Birthday").strip()
        guests = int(data.get("attendees") or 80)
        theme = str(data.get("theme_preferences") or "").strip()
        decor = str(data.get("decoration_preferences") or "").strip()
        cake = str(data.get("cake_requirements") or "").strip()
        catering = str(data.get("catering_preferences") or "").strip()
        photo_ent = str(data.get("entertainment") or "").strip()
        event_data = {
            "title": f"{person}'s {occasion} Celebration",
            "event_type": "Birthday",
            "description": f"{occasion} gala honoring {person} for {guests} guests. Theme: {theme or 'Modern Lounge Glow'}. Entertainment: {photo_ent or 'DJ, photo booth & host games'}.",
            "event_date": ev_date,
            "event_time": ev_time or "07:00 PM",
            "location": str(data.get("location") or "Private Banquet Lounge").strip(),
            "attendees": guests,
            "duration_hours": duration or 4.0,
            "budget": budget,
            "currency": currency,
        }
        req_data = {
            "category_slug": slug,
            "required_services": ["Venue", "Catering", "Decoration", "Photography", "Sound systems", "Lighting"],
            "food_requirements": catering or f"Party buffet, mocktails & {cake or 'custom celebration cake'}",
            "decoration_requirements": decor or f"{theme or 'Modern Neon & Floral'} backdrop & balloon arch",
            "av_requirements": photo_ent or "Party DJ console, warm mood lighting & candid photography",
            "seating_requirements": f"Lounge sofa clusters & dining tables for {guests} guests",
            "transportation_requirements": "Valet parking coordination",
            "target_audience": "Friends, Family & Close Guests",
            "category_details": {
                "person_name": person,
                "occasion_type": occasion,
                "theme_preferences": theme,
                "decoration_preferences": decor,
                "cake_requirements": cake,
                "catering_preferences": catering,
                "entertainment": photo_ent,
            },
        }
    else:
        # catering-decor-venues
        service_type = str(data.get("service_type") or "Full Package (Catering, Decor & Venue)").strip()
        base_event_type = str(data.get("event_type") or "Other").strip()
        guests = int(data.get("attendees") or 150)
        food_pref = str(data.get("food_preferences") or "").strip()
        decor_pref = str(data.get("decoration_preferences") or "").strip()
        venue_loc = str(data.get("venue_location") or "").strip()
        extra = str(data.get("additional_requirements") or "").strip()
        req_services: List[str] = []
        low = service_type.lower()
        if "catering" in low or "full" in low:
            req_services.append("Catering")
        if "decor" in low or "full" in low:
            req_services.append("Decoration")
        if "venue" in low or "full" in low:
            req_services.append("Venue")
        if not req_services:
            req_services = ["Catering", "Decoration", "Venue"]

        event_data = {
            "title": f"{service_type} — {base_event_type}",
            "event_type": base_event_type if base_event_type in ("College Fest", "Technical Symposium", "Workshop", "Conference", "Corporate Meeting", "Wedding", "Birthday", "Music Concert", "Seminar", "Charity Event", "Other") else "Other",
            "description": f"Specialized {service_type} package for a {base_event_type} of {guests} guests at {venue_loc or 'Client Venue'}. {extra}".strip(),
            "event_date": ev_date,
            "event_time": ev_time or "11:00 AM",
            "location": venue_loc or "City Convention / Banquet Venue",
            "attendees": guests,
            "duration_hours": duration or 5.0,
            "budget": budget,
            "currency": currency,
        }
        req_data = {
            "category_slug": "catering-decor-venues",
            "required_services": req_services,
            "food_requirements": food_pref or "Curated multi-cuisine buffet & beverage stations",
            "decoration_requirements": decor_pref or "Floral centerpieces, entrance arch & ambient lighting",
            "av_requirements": "Ambient sound speakers & announcement microphone",
            "seating_requirements": f"Banquet seating for {guests} guests",
            "transportation_requirements": "Catering & decor logistics vans",
            "additional_requirements": extra,
            "target_audience": "Event Guests & Hosts",
            "category_details": {
                "service_type": service_type,
                "food_preferences": food_pref,
                "decoration_preferences": decor_pref,
                "venue_location": venue_loc,
                "additional_requirements": extra,
            },
        }

    return event_data, req_data


def execute_category_plan(category_slug: str, raw_data: Dict[str, Any], user=None) -> Tuple[Dict[str, Any], int]:
    """Persist under authenticated user and run full CoordinatorAgent pipeline."""
    if category_slug not in VALID_CATEGORY_SLUGS:
        return {"error": "Unknown event category."}, 404

    event_data, req_data = build_event_payload_from_category(category_slug, raw_data)
    ok, errors = validate_event_payload(event_data, partial=False)
    if not ok:
        return {"error": "Validation failed", "details": errors}, 400

    ev_date = parse_event_date(event_data["event_date"])
    event = Event(
        user_id=user.id,
        title=event_data["title"],
        event_type=event_data["event_type"],
        description=event_data["description"],
        event_date=ev_date,
        event_time=event_data["event_time"],
        location=event_data["location"],
        attendees=event_data["attendees"],
        duration_hours=event_data["duration_hours"],
        budget=event_data["budget"],
        currency=event_data["currency"],
        status="draft",
        current_version=1,
    )
    db.session.add(event)
    db.session.flush()

    req = EventRequirement(
        event_id=event.id,
        required_services=req_data.get("required_services") or [],
        food_requirements=req_data.get("food_requirements") or "",
        decoration_requirements=req_data.get("decoration_requirements") or "",
        av_requirements=req_data.get("av_requirements") or "",
        seating_requirements=req_data.get("seating_requirements") or "",
        transportation_requirements=req_data.get("transportation_requirements") or "",
        additional_requirements=json.dumps({
            "category_slug": req_data.get("category_slug"),
            "category_details": req_data.get("category_details") or {},
        }),
        target_audience=req_data.get("target_audience") or "General Attendees",
    )
    db.session.add(req)
    db.session.commit()

    coordinator = CoordinatorAgent()
    result = coordinator.run_full_plan(event, user_email=user.email, extra_requirements=req_data)
    return {
        "message": "Customized event plan generated successfully.",
        "event_id": event.id,
        "payment_url": f"/payment?event_id={event.id}",
        "dashboard_url": f"/agents?event_id={event.id}",
        "result": result,
    }, 201
