"""Schedule Agent: generates chronological event schedules and pre-event preparation milestones."""

import json
from datetime import datetime, timedelta
from typing import Any, Dict, List, Tuple

from backend.services.ai_service import AIService
from backend.utils.helpers import classify_budget_tier, normalize_12h_time, parse_event_date, parse_event_datetime


class ScheduleAgent:
    agent_key = "schedule"
    agent_name = "Schedule Agent"
    responsibility = "Create chronological event schedules, preparation deadlines, sessions, breaks, and ceremonies."

    EVENT_MAIN_ACTIVITIES = {
        "College Fest": [
            ("Inaugural Cultural & Tech Showcase", "Main Stage showcase featuring student clubs, robotics demos, and cultural performances."),
            ("Flagship Competitions & Hack-Sprint", "Parallel inter-college competitions, coding sprints, and talent rounds."),
            ("Guest Artist / Pro-Show & Awards", "Featured guest performance, competition finals, and prize distribution."),
        ],
        "Technical Symposium": [
            ("Keynote Address: Emerging AI & Systems", "Industry keynote speaker on next-generation software and AI architectures."),
            ("Technical Paper Presentations & Tracks", "Peer-reviewed student and researcher presentations across parallel tracks."),
            ("Hands-On Innovation Lab & Panel", "Interactive live demos, judge evaluations, and industry Q&A panel."),
        ],
        "Workshop": [
            ("Core Concepts & Architecture Walkthrough", "Instructor-led deep dive into foundational concepts and live demos."),
            ("Guided Hands-On Lab Session", "Practical implementation sprint with mentor assistance."),
            ("Project Review & Certification", "Participant demos, feedback round, and completion certificates."),
        ],
        "Conference": [
            ("Keynote Vision Session", "Opening keynote address by chief guest and industry thought leader."),
            ("Executive Panel Discussion", "Cross-industry panel exploring strategic trends and audience Q&A."),
            ("Breakout Tracks & Networking", "Focused domain tracks and structured delegate networking."),
        ],
        "Wedding": [
            ("Bridal & Groom Procession / Rituals", "Traditional ceremony proceedings with live music and floral decor."),
            ("Couple Portrait & Family Photography", "Dedicated studio-lit photography session with close family and guests."),
            ("Grand Reception & Gala Dinner", "Couple entrance, toast speeches, live entertainment, and celebratory banquet."),
        ],
        "Birthday": [
            ("Guest Welcome & Photo Booth", "Themed welcome drinks, interactive photo corner, and ambient music."),
            ("Cake Cutting & Milestone Tribute", "Central celebration moment, speeches, and group photos."),
            ("Entertainment, Games & Dinner", "Curated host games, DJ/music set, and celebratory dinner buffet."),
        ],
        "Music Concert": [
            ("Opening Act & Soundcheck Transition", "Supporting artist warm-up set with dynamic lighting cues."),
            ("Headliner Live Performance", "Main concert set with synchronized stage visuals and laser/LED rig."),
            ("Encore Finale & Crowd Interaction", "High-energy finale number and artist acknowledgment."),
        ],
    }

    def run(self, event_data: Dict[str, Any], requirements_data: Dict[str, Any], strict_ai: bool = False) -> Tuple[Dict[str, Any], str, str]:
        ai = AIService()

        def fallback() -> Dict[str, Any]:
            return self._deterministic_schedule(event_data, requirements_data)

        system_prompt = (
            "You are the Schedule Agent inside an Agentic AI Event Planner. "
            "Return ONLY valid JSON with keys: items (list of {id, phase, title, start_time, end_time, "
            "duration_minutes, description, deadline, status, owner}), summary (string). "
            "Include preparation tasks, registration, opening ceremony, welcome speech, main activities, "
            "breaks, food arrangements, guest sessions, and closing ceremony strictly fitting the event duration. "
            "Format all start_time and end_time values in 12-hour AM/PM format (e.g. '09:30 AM', '02:30 PM')."
        )
        user_prompt = json.dumps({"event": event_data, "requirements": requirements_data})

        raw, mode, provider = ai.generate_structured_json(system_prompt, user_prompt, fallback, strict=strict_ai)
        if mode == "ai" and isinstance(raw.get("items"), list) and raw["items"]:
            items = []
            for idx, it in enumerate(raw["items"], start=1):
                items.append(
                    {
                        "id": it.get("id", idx),
                        "phase": str(it.get("phase", "Main Event")),
                        "title": str(it.get("title", "Session")),
                        "start_time": normalize_12h_time(str(it.get("start_time", "09:00 AM")), "09:00 AM"),
                        "end_time": normalize_12h_time(str(it.get("end_time", "10:00 AM")), "10:00 AM"),
                        "duration_minutes": int(it.get("duration_minutes", 45) or 45),
                        "description": str(it.get("description", "")),
                        "deadline": str(it.get("deadline", event_data.get("event_date", ""))),
                        "status": str(it.get("status", "Scheduled")),
                        "owner": str(it.get("owner", "Coordinator")),
                    }
                )
            return {
                "schedule_date": str(event_data.get("event_date", "")),
                "items": items,
                "total_tasks": len(items),
                "summary": str(raw.get("summary") or f"Generated {len(items)}-step event schedule."),
            }, mode, provider

        return fallback(), "fallback", "deterministic-engine"

    def _deterministic_schedule(self, event_data: Dict[str, Any], requirements_data: Dict[str, Any]) -> Dict[str, Any]:
        ev_date = parse_event_date(str(event_data.get("event_date", ""))) or datetime.today().date()
        start_str = str(event_data.get("event_time") or "09:30 AM")
        start_dt = parse_event_datetime(ev_date, start_str, default_time="09:30 AM")

        total_minutes = max(120, int(round(float(event_data.get("duration_hours", 6.0)) * 60)))
        event_type = str(event_data.get("event_type", "Conference"))
        cat_slug = str(requirements_data.get("category_slug") or "")
        details = requirements_data.get("category_details") or {}
        budget = max(100.0, float(event_data.get("budget", 100000)))
        currency = str(event_data.get("currency", "INR")).upper()
        tier = classify_budget_tier(budget, currency)

        # Preparation milestones scaled to budget tier
        if tier["key"] in ("basic", "small"):
            prep_tasks = [
                {
                    "phase": "Pre-Event Preparation",
                    "title": f"{tier['label']}: Confirm Venue Space & Supplies",
                    "start_time": "10:00 AM",
                    "end_time": "11:00 AM",
                    "duration_minutes": 60,
                    "description": f"Confirm affordable space booking and essentials ({tier['catering_style']}).",
                    "deadline": (ev_date - timedelta(days=3)).isoformat(),
                    "status": "Pending",
                    "owner": "Organizer & Helpers",
                },
                {
                    "phase": "Pre-Event Preparation",
                    "title": "DIY Setup & Audio Check",
                    "start_time": "05:00 PM",
                    "end_time": "06:00 PM",
                    "duration_minutes": 60,
                    "description": f"Arrange {tier['decor_style']} and test {tier['equipment_style']}.",
                    "deadline": (ev_date - timedelta(days=1)).isoformat(),
                    "status": "Pending",
                    "owner": "Organizer",
                },
            ]
        else:
            prep_tasks = [
                {
                    "phase": "Pre-Event Preparation",
                    "title": f"{tier['label']}: Venue & Operations Confirmation",
                    "start_time": "10:00 AM",
                    "end_time": "12:00 PM",
                    "duration_minutes": 120,
                    "description": f"Finalize venue contract, catering ({tier['catering_style']}), and production deposits.",
                    "deadline": (ev_date - timedelta(days=14)).isoformat(),
                    "status": "Pending",
                    "owner": "Lead Organizer",
                },
                {
                    "phase": "Pre-Event Preparation",
                    "title": "Stage Setup, Soundcheck & Volunteer Briefing",
                    "start_time": "04:00 PM",
                    "end_time": "07:00 PM",
                    "duration_minutes": 180,
                    "description": f"Complete {tier['equipment_style']}, {tier['decor_style']}, and {tier['staff_style']}.",
                    "deadline": (ev_date - timedelta(days=1)).isoformat(),
                    "status": "Pending",
                    "owner": "Operations & AV Lead",
                },
            ]

        main_blocks = self.EVENT_MAIN_ACTIVITIES.get(
            event_type,
            [
                ("Keynote / Main Feature Session", "Primary programmed session aligned with event theme and objectives."),
                ("Interactive Guest Session & Collaboration", "Featured guest showcase, Q&A, and participant engagement."),
                ("Closing Highlights & Recognition", "Summary showcase, acknowledgments, and networking."),
            ],
        )
        if cat_slug == "college-fests":
            stages = details.get("number_of_stages") or 1
            main_blocks = [
                (f"Multi-Stage Tech & Cultural Launch ({stages} Stage(s))", f"Simultaneous events at {details.get('college_name') or 'Campus'} featuring {details.get('technical_requirements') or 'coding & cultural tracks'}."),
                ("Inter-College Competitions & Expo", f"Participant showcases ({details.get('participants_count') or event_data.get('attendees')} participants) & jury rounds."),
                ("Pro-Show Finale & Prize Distribution", "Evening main-stage showcase, winner felicitation, and vote of thanks."),
            ]
        elif cat_slug == "corporate-summits":
            main_blocks = [
                (f"Executive Keynote — {details.get('company_name') or 'Leadership'}", f"Opening vision session: {details.get('speaker_details') or 'CXO keynote address'}."),
                ("Industry Panel & Breakout Tracks", f"Deep-dive roundtables inside {details.get('hall_requirements') or 'Main Conference Hall'}."),
                ("Executive Networking & Closing Takeaways", "Action summary, delegate Q&A, and high-tea networking."),
            ]
        elif cat_slug == "weddings":
            ceremony_mode = details.get("ceremony_type") or "Wedding & Reception"
            main_blocks = [
                (f"{ceremony_mode} Grand Entrance & Rituals", f"Theme: {details.get('wedding_theme') or 'Royal Floral'} at {details.get('venue_requirements') or event_data.get('location')}."),
                ("Couple Portrait & Family Cinema Session", f"Coverage by {details.get('photography_videography') or 'Photo & 4K Video team'}."),
                ("Celebration Banquet, Toasts & Dance", f"Catering: {details.get('catering_preferences') or 'Multi-cuisine wedding feast'}."),
            ]
        elif cat_slug == "music-concerts":
            main_blocks = [
                (f"Opening Act ({details.get('music_genre') or 'Live'} Warm-Up)", f"Stage & sound rig check: {details.get('sound_lighting') or 'Line-array + DMX rig'}."),
                (f"Headliner Live Set — {details.get('artist_details') or 'Featured Artists'}", f"Main concert performance for {event_data.get('attendees')} fans under {details.get('security_requirements') or 'perimeter crowd security'}."),
                ("Encore Finale & Safe Dispersal", "Laser finale, artist sign-off, and staggered gate egress."),
            ]
        elif cat_slug == "birthday-galas":
            person = details.get("person_name") or "Guest of Honor"
            occ = details.get("occasion_type") or "Milestone Celebration"
            main_blocks = [
                (f"Welcome Lounge & Photo Corner for {person}", f"Theme: {details.get('theme_preferences') or 'Modern Glow'} | Decor: {details.get('decoration_preferences') or 'Floral & Balloon Arch'}."),
                (f"{occ} Cake Cutting & Tribute", f"Centerpiece moment featuring {details.get('cake_requirements') or 'custom designer cake'}."),
                ("Entertainment, Games & Gala Dinner", f"{details.get('entertainment') or 'Live DJ & host games'} alongside {details.get('catering_preferences') or 'gourmet buffet'}."),
            ]
        elif cat_slug == "catering-decor-venues":
            svc = details.get("service_type") or "Catering, Decor & Venue"
            main_blocks = [
                (f"{svc} Setup & Inspection", f"On-site staging at {event_data.get('location')} covering {details.get('decoration_preferences') or 'venue styling'}."),
                ("Guest Arrival & Hospitality Service", f"Catering flow: {details.get('food_preferences') or 'Curated buffet & beverage counters'}."),
                ("Event Wrap-Up & Venue Handover", "Service teardown, quality sign-off, and post-event clearance."),
            ]

        # Proportional allocation of event-day minutes across required phases
        raw_slots = [
            ("Registration", "Attendee Registration & Welcome Desk", 0.10, "Badge check-in, welcome kit handover, and hospitality desk.", "Registration Team"),
            ("Opening Ceremony", "Opening Ceremony & Lamp Lighting / Inauguration", 0.08, "Official launch of the event and introduction of dignitaries.", "Emcee & Stage Team"),
            ("Welcome Speech", "Welcome Address & Event Overview", 0.07, "Host welcome speech outlining objectives, schedule, and event highlights.", "Host / Chair"),
            ("Main Event", main_blocks[0][0], 0.20, main_blocks[0][1], "Program Lead"),
            ("Break & Refreshments", "Networking Tea / Coffee Break", 0.08, "Guided networking alongside light refreshments and interactive lounge.", "Catering Team"),
            ("Guest Session", main_blocks[1][0], 0.18, main_blocks[1][1], "Guest Speakers & Moderator"),
            ("Food Arrangements", "Main Meal / Banquet Buffet Service", 0.12, requirements_data.get("food_requirements") or "Full buffet meal service with dietary counter management.", "Catering & Hospitality"),
            ("Main Event", main_blocks[2][0], 0.10, main_blocks[2][1], "Program Lead"),
            ("Closing Ceremony", "Closing Ceremony, Vote of Thanks & Wrap-Up", 0.07, "Valedictory remarks, memento presentation, feedback collection, and safe dispersal.", "Lead Organizer"),
        ]

        items: List[Dict[str, Any]] = []
        task_id = 1
        for pt in prep_tasks:
            items.append({"id": task_id, **pt})
            task_id += 1

        cursor = start_dt
        allocated_so_far = 0
        for idx, (phase, title, weight, desc, owner) in enumerate(raw_slots):
            if idx == len(raw_slots) - 1:
                dur = max(15, total_minutes - allocated_so_far)
            else:
                dur = max(15, int(round((total_minutes * weight) / 5.0) * 5))
                allocated_so_far += dur
            end_dt = cursor + timedelta(minutes=dur)
            items.append(
                {
                    "id": task_id,
                    "phase": phase,
                    "title": title,
                    "start_time": cursor.strftime("%I:%M %p"),
                    "end_time": end_dt.strftime("%I:%M %p"),
                    "duration_minutes": dur,
                    "description": desc,
                    "deadline": ev_date.isoformat(),
                    "status": "Scheduled",
                    "owner": owner,
                }
            )
            task_id += 1
            cursor = end_dt

        return {
            "schedule_date": ev_date.isoformat(),
            "items": items,
            "total_tasks": len(items),
            "summary": (
                f"Structured {len(items)}-task schedule for {ev_date.isoformat()} starting at {start_dt.strftime('%I:%M %p')} "
                f"across {float(event_data.get('duration_hours', 6.0))} hours, ending at {cursor.strftime('%I:%M %p')}."
            ),
        }
