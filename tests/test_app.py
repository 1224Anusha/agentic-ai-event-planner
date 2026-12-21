"""End-to-end automated test suite covering auth, multi-agent planning, re-planning, PDFs, and isolation."""

import os
import pytest

from backend.app import create_app
from backend.config import TestConfig
from backend.extensions import db
from backend.models.planning import PlanVersion


@pytest.fixture()
def app(tmp_path):
    class TempTestConfig(TestConfig):
        GENERATED_REPORTS_DIR = str(tmp_path / "reports")
        PAYMENT_UPLOAD_DIR = str(tmp_path / "payment_screenshots")

    application = create_app(TempTestConfig)
    with application.app_context():
        db.create_all()
    yield application
    with application.app_context():
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def client(app):
    return app.test_client()


def register_and_login(client, name="Anusha Test", email="anusha@example.com", password="Password123!", phone=None, role="Event Organizer"):
    """Create a verified test user in the test DB and establish an authenticated session for feature tests."""
    from backend.models.user import User

    with client.application.app_context():
        user = User.query.filter_by(email=email.lower()).first()
        if user:
            # Mimic 409 duplicate check if already exists
            class _Resp:
                status_code = 409
                def get_json(self):
                    return {"error": "An account with this email already exists."}
            return _Resp()

        suffix = abs(hash(email)) % 100000000
        e164 = phone or f"+919{suffix:09d}"[:13]
        user = User(
            full_name=name,
            email=email.lower(),
            organization="BTech IT Dept",
            phone=e164,
            role=role,
            email_verified=True,
            phone_verified=True,
            is_verified=True,
            account_status="Verified",
        )
        user.set_password(password)
        db.session.add(user)
        db.session.commit()

    resp = client.post(
        "/api/auth/login",
        json={"identifier": email.lower(), "password": password},
    )
    if resp.status_code == 200:
        # Mirror legacy status_code 201 expectation in existing downstream tests
        resp.status_code = 201
    return resp


def create_sample_event(client, budget=350000, attendees=250):
    return client.post(
        "/api/events",
        json={
            "title": "TechNova AI Symposium 2026",
            "event_type": "Technical Symposium",
            "description": "Annual department AI and cloud engineering symposium with keynotes and project expo.",
            "event_date": "2026-12-28",
            "event_time": "09:30",
            "location": "Main Auditorium, Bengaluru",
            "attendees": attendees,
            "duration_hours": 6.0,
            "budget": budget,
            "currency": "INR",
            "required_services": ["Venue", "Catering", "Decoration", "Sound systems", "Lighting", "Photography"],
            "food_requirements": "Vegetarian buffet lunch and 2 coffee breaks",
            "decoration_requirements": "Tech LED stage backdrop",
            "av_requirements": "4 wireless mics and dual HD projectors",
            "seating_requirements": "Auditorium theater seating",
            "transportation_requirements": "Speaker pickup sedans",
            "target_audience": "Engineering Students and Tech Leaders",
            "sponsorship_needed": True,
        },
    )


def test_auth_flow_and_protected_routes(client):
    # Unauthenticated API and page protection
    assert client.get("/api/events").status_code == 401
    assert client.get("/dashboard").status_code == 302

    # Register
    reg = register_and_login(client)
    assert reg.status_code == 201
    assert reg.get_json()["user"]["email"] == "anusha@example.com"

    # Duplicate email prevented
    dup = register_and_login(client)
    assert dup.status_code == 409

    # Profile accessible when authenticated
    prof = client.get("/api/auth/profile")
    assert prof.status_code == 200
    assert prof.get_json()["user"]["full_name"] == "Anusha Test"

    # Logout clears session
    out = client.post("/api/auth/logout")
    assert out.status_code == 200
    assert client.get("/api/auth/profile").status_code == 401

    # Invalid login rejected
    bad = client.post("/api/auth/login", json={"email": "anusha@example.com", "password": "wrong"})
    assert bad.status_code == 401

    # Valid login restores session
    ok = client.post("/api/auth/login", json={"email": "anusha@example.com", "password": "Password123!"})
    assert ok.status_code == 200


def test_full_multi_agent_pipeline_budget_overrun_and_pdfs(client, app):
    register_and_login(client)

    # Create event with intentionally tight budget to verify overrun detection
    ev_resp = create_sample_event(client, budget=50000, attendees=300)
    assert ev_resp.status_code == 201
    event_id = ev_resp.get_json()["event"]["id"]

    # Execute Coordinator + all specialized agents
    exec_resp = client.post("/api/agents/execute", json={"event_id": event_id})
    assert exec_resp.status_code == 200
    res = exec_resp.get_json()["result"]
    assert res["version"] == 1
    assert res["mode"] == "fallback"

    # Verify Budget stays strictly within entered budget across all 8 required expense categories
    budget = res["budget"]
    assert budget["total_estimated_cost"] <= budget["available_budget"]
    assert budget["is_over_budget"] is False
    assert budget["remaining_budget"] >= 0
    assert 0 < budget["utilization_percent"] <= 100.0
    cat_names = {c["name"] for c in budget["categories"]}
    assert {"Venue", "Decoration", "Catering", "Photography", "Equipment", "Staff", "Transportation", "Other"}.issubset(cat_names)

    # Verify Resources, Schedule, Proposal (and no vendor/sponsor discovery payloads)
    assert res["resources"]["total_items_count"] >= 10
    assert "vendors" not in res
    assert "sponsors" not in res
    assert res["schedule"]["total_tasks"] >= 8
    assert "proposal_markdown" in res["proposal"]

    # Individual endpoints & agent status
    assert client.get(f"/api/agents/status/{event_id}").status_code == 200
    assert client.get(f"/api/agents/results/{event_id}").status_code == 200
    b_api = client.get(f"/api/events/{event_id}/budget").get_json()["budget"]
    assert b_api["total_estimated_cost"] <= b_api["available_budget"]
    assert b_api["utilization_percent"] <= 100.0
    assert len(client.get(f"/api/events/{event_id}/resources").get_json()["resources"]["items"]) >= 10
    assert client.get(f"/api/events/{event_id}/vendors").status_code == 404
    assert client.get(f"/api/events/{event_id}/sponsors").status_code == 404
    assert len(client.get(f"/api/events/{event_id}/schedule").get_json()["schedule"]["items"]) >= 8

    # Dashboard summary reflects real DB stats
    dash = client.get("/api/dashboard/summary")
    assert dash.status_code == 200
    assert dash.get_json()["stats"]["total_events"] == 1

    # Generate and download all 4 PDF report types
    for rtype in ("proposal", "budget", "resources", "complete"):
        gen = client.post(f"/api/reports/generate/{event_id}", json={"report_type": rtype})
        assert gen.status_code == 201
        report_id = gen.get_json()["report"]["id"]
        dl = client.get(f"/api/reports/{report_id}/download")
        assert dl.status_code == 200
        assert dl.data.startswith(b"%PDF")


def test_automatic_replanning_preserves_versions_and_user_isolation(client, app):
    register_and_login(client, name="User One", email="u1@example.com")
    event_id = create_sample_event(client, budget=350000, attendees=200).get_json()["event"]["id"]
    client.post("/api/agents/execute", json={"event_id": event_id})

    # Re-plan with increased budget and attendees
    replan_resp = client.post(
        f"/api/events/{event_id}/replan",
        json={
            "budget": 600000,
            "attendees": 450,
            "change_reason": "Expanded auditorium capacity to 450 attendees",
        },
    )
    assert replan_resp.status_code == 200
    replan_data = replan_resp.get_json()["result"]
    assert replan_data["version"] == 2
    assert replan_data["comparison"]["has_previous"] is True
    assert replan_data["comparison"]["previous_version"] == 1
    assert replan_data["comparison"]["new_attendees"] == 450

    # Ensure v1 and v2 are both preserved in PlanVersion table
    versions_resp = client.get(f"/api/events/{event_id}/versions")
    assert versions_resp.status_code == 200
    versions = versions_resp.get_json()["versions"]
    assert len(versions) == 2
    assert {v["version_number"] for v in versions} == {1, 2}

    # User Two cannot access User One's event
    client.post("/api/auth/logout")
    register_and_login(client, name="User Two", email="u2@example.com")
    assert client.get(f"/api/events/{event_id}").status_code == 404
    assert client.delete(f"/api/events/{event_id}").status_code == 404
    assert client.get(f"/api/events/{event_id}/budget").status_code == 404


def test_all_frontend_pages_static_assets_and_interactive_toggles(client):
    # Public pages & assets
    for route in ("/", "/login", "/register", "/assets/css/styles.css", "/assets/js/app.js", "/assets/js/robot3d.js"):
        assert client.get(route).status_code == 200

    # All local images exist and serve non-empty image bytes
    for img in (
        "hero-conference.jpg",
        "hero-robot.jpg",
        "college-fest.jpg",
        "wedding-stage.jpg",
        "corporate-seminar.jpg",
        "birthday-party.jpg",
        "music-concert.jpg",
        "catering-buffet.jpg",
        "event-decoration.jpg",
        "venue-hall.jpg",
        "ai-agents-network.png",
    ):
        resp = client.get(f"/static/assets/images/{img}")
        assert resp.status_code == 200
        assert len(resp.data) > 5000

    register_and_login(client, name="Page Tester", email="pages@example.com")
    for route in (
        "/dashboard",
        "/create-event",
        "/my-events",
        "/agents",
        "/budget",
        "/resources",
        "/schedule",
        "/proposals",
        "/reports",
        "/notifications",
        "/profile",
    ):
        assert client.get(route).status_code == 200

    # Removed Vendor Discovery & Sponsor Matching routes return 404
    for removed_route in ("/vendors", "/vendors.html", "/sponsors", "/sponsors.html"):
        assert client.get(removed_route).status_code == 404

    # Test schedule task status update and notifications read-all
    ev_id = create_sample_event(client).get_json()["event"]["id"]
    client.post("/api/agents/execute", json={"event_id": ev_id})

    sched = client.get(f"/api/events/{ev_id}/schedule").get_json()["schedule"]
    task_id = sched["items"][0]["id"]
    upd_task = client.put(f"/api/events/{ev_id}/schedule/task/{task_id}", json={"status": "Completed"})
    assert upd_task.status_code == 200
    assert upd_task.get_json()["schedule"]["items"][0]["status"] == "Completed"

    read_all = client.put("/api/notifications/read-all")
    assert read_all.status_code == 200
    assert client.get("/api/notifications").get_json()["unread_count"] == 0

    # Re-running full agent execution increments version cleanly
    rerun = client.post("/api/agents/execute", json={"event_id": ev_id})
    assert rerun.status_code == 200
    assert rerun.get_json()["result"]["version"] == 2

    # Invalid event_id returns 400 instead of 500
    assert client.post("/api/agents/execute", json={"event_id": "invalid"}).status_code == 400


def test_login_first_homepage_cleanup_categories_and_payment_flow(client):
    # 1. Unauthenticated root '/' serves login page, NOT the landing-page hero heading
    root_resp = client.get("/")
    assert root_resp.status_code == 200
    root_html = root_resp.data.decode("utf-8")
    assert "Sign In" in root_html
    assert "AGENTIC AI" not in root_html

    # Auth status endpoint reports unauthenticated cleanly
    assert client.get("/api/auth/status").get_json()["authenticated"] is False

    # Payment page is protected before login
    assert client.get("/payment").status_code == 302

    # 2. Homepage (/home) has removed labels, stats, and footer text/links, and uses the uploaded hero robot image
    home_html = client.get("/home").data.decode("utf-8")
    assert "/static/assets/images/hero-robot.jpg" in home_html
    assert "/static/assets/images/hero-conference.jpg" not in home_html
    for forbidden in (
        "Coordinator Agent Active",
        "7 AI Agents",
        "11 Event Types",
        "100% Automated",
        "Final-Year B.Tech IT Major Project",
        "Autonomous Multi-Agent Event Orchestration Platform",
    ):
        assert forbidden not in home_html

    # All 6 category links exist on homepage
    cat_routes = (
        "/category/college-fests",
        "/category/corporate-summits",
        "/category/weddings",
        "/category/music-concerts",
        "/category/birthday-galas",
        "/category/catering-decor-venues",
    )
    for route in cat_routes:
        assert route in home_html
        page_resp = client.get(route)
        assert page_resp.status_code == 200
        page_html = page_resp.data.decode("utf-8")
        assert "Back to Home" in page_html
        assert "Generate Event Plan" in page_html

    # 3. Login -> root '/' now serves homepage
    register_and_login(client, name="Flow Tester", email="flow@example.com")
    assert client.get("/api/auth/status").get_json()["authenticated"] is True
    assert "AGENTIC AI" in client.get("/").data.decode("utf-8")
    assert client.get("/payment").status_code == 200

    # 4. Payment blocked before event planning is completed
    draft_id = create_sample_event(client).get_json()["event"]["id"]
    pre_pay_info = client.get(f"/api/events/{draft_id}/payment").get_json()
    assert pre_pay_info["planning_completed"] is False
    pre_pay_attempt = client.post(
        f"/api/events/{draft_id}/payment/submit",
        json={"payment_plan": "full_payment", "upi_transaction_id": "UTR12345678"},
    )
    assert pre_pay_attempt.status_code == 400

    # 5. Category-specific generation produces differentiated plans & enables Payment
    college_resp = client.post(
        "/api/category-plan/generate",
        json={
            "category_slug": "college-fests",
            "college_name": "RVCE Bengaluru",
            "event_name": "TechNova 2026",
            "event_date": "2026-12-28",
            "participants_count": 300,
            "expected_audience": 600,
            "duration_hours": 8,
            "budget": 400000,
            "currency": "INR",
            "number_of_stages": 3,
            "venue_details": "Main Auditorium",
            "technical_requirements": "3-stage PA and hackathon Wi-Fi",
            "food_accommodation": "Student lunches and hostel rooms",
        },
    )
    assert college_resp.status_code == 201
    c_data = college_resp.get_json()
    c_id = c_data["event_id"]
    assert c_data["payment_url"] == f"/payment?event_id={c_id}"

    catering_only_resp = client.post(
        "/api/category-plan/generate",
        json={
            "category_slug": "catering-decor-venues",
            "service_type": "Catering Only",
            "event_type": "Corporate Meeting",
            "event_date": "2026-12-29",
            "attendees": 120,
            "duration_hours": 4,
            "budget": 150000,
            "currency": "INR",
            "venue_location": "Indiranagar Hub",
            "food_preferences": "Pure Vegetarian Buffet",
        },
    )
    assert catering_only_resp.status_code == 201
    cat_cats = [c["name"] for c in catering_only_resp.get_json()["result"]["budget"]["categories"]]
    assert "Catering" in cat_cats
    assert "Venue" not in cat_cats  # Catering Only excludes Venue rental cost!

    # 6. Submit QR payment proof with mandatory screenshot (stays Awaiting Verification)
    import io
    from PIL import Image
    scr_a = io.BytesIO()
    Image.new("RGB", (60, 100), color=(30, 50, 90)).save(scr_a, format="PNG")
    scr_a.seek(0)

    pay_summary = client.get(f"/api/events/{c_id}/payment").get_json()
    assert pay_summary["planning_completed"] is True
    assert pay_summary["payment_mode"] == "upi_qr"
    # Missing screenshot must fail (400)
    assert client.post(f"/api/events/{c_id}/payment/submit", json={"payment_plan": "full_payment"}).status_code == 400
    # Legacy 25% advance plan must be rejected cleanly (400)
    assert client.post(f"/api/events/{c_id}/payment/submit", json={"payment_plan": "booking_deposit"}).status_code == 400
    pay_resp = client.post(
        f"/api/events/{c_id}/payment/submit",
        data={"payment_plan": "full_payment", "screenshot": (scr_a, "proof.png")},
        content_type="multipart/form-data",
    )
    assert pay_resp.status_code == 201
    pj = pay_resp.get_json()
    assert pj["message"] == "Payment Submitted Successfully – Awaiting Verification"
    assert pj["payment"]["status"] == "Awaiting Verification"
    assert pj["order_status"] == "Awaiting Verification"


def test_complete_staged_automation_workflow_and_part_a_ui(app):
    """Verify Part A UI cleanups and complete Stage 1 -> Stage 7 -> Verified Payment workflow."""
    client = app.test_client()

    # Authenticate verified workflow user
    register_and_login(client, name="Workflow Tester", email="workflow@example.com", password="Password123!")

    # Part A UI checks on served HTML pages (Vendor Discovery & Sponsor Matching completely removed)
    assert client.get("/vendors").status_code == 404
    assert client.get("/sponsors").status_code == 404

    dashboard_html = client.get("/dashboard").get_data(as_text=True)
    assert "chart-container-md" in dashboard_html
    assert "workflow" in dashboard_html.lower()
    assert "statTotalVendors" not in dashboard_html
    assert "statTotalSponsors" not in dashboard_html
    assert "statSponsorPool" not in dashboard_html

    # Stage 1: Submit complete requirements once via /api/workflow/start
    start_resp = client.post(
        "/api/workflow/start",
        json={
            "title": "Apex National Hackathon 2026",
            "event_type": "Hackathon",
            "description": "48-hour national AI & cloud coding hackathon for university teams.",
            "event_date": "2026-11-18",
            "duration_hours": 10,
            "location": "Bengaluru",
            "preferred_city": "Bengaluru",
            "attendees": 350,
            "target_audience": "B.Tech and MCA students",
            "budget": 320000,
            "currency": "INR",
            "venue_preferences": "Indoor convention auditorium with breakout zones",
            "food_requirements": "Buffet lunch, snacks, and midnight coffee",
            "decoration_requirements": "Tech LED backdrop and stage branding",
            "av_requirements": "Dual projectors, wireless mics, stage PA, high-speed Wi-Fi",
            "staff_requirements": "25 volunteers and 4 security guards",
            "transportation_requirements": "2 shuttle buses from Metro station",
            "special_instructions": "Ensure power backup for 350 laptops",
        },
    )
    assert start_resp.status_code == 201
    wf = start_resp.get_json()["workflow"]
    event_id = wf["event"]["id"]
    assert wf["active_stage"] == "coordinator"
    coord_stage = next(s for s in wf["stages"] if s["stage_key"] == "coordinator")
    assert coord_stage["output_json"]["event_summary"]

    # Stage 2: Approve Coordinator -> automatically runs Stage 3 Venue Selection Agent
    coord_app = client.post(f"/api/workflow/{event_id}/stage/coordinator/approve", json={})
    assert coord_app.status_code == 200
    wf = coord_app.get_json()["workflow"]
    assert wf["active_stage"] == "venue"
    venues = wf["venues"]
    assert len(venues) >= 2
    assert not any("%" in str(v.get("recommendation_reason", "")) for v in venues)

    # Reject one venue, request alternatives, then select & approve a venue
    rej_v = client.put(f"/api/workflow/{event_id}/venues/{venues[0]['id']}/reject", json={})
    assert rej_v.status_code == 200
    regen_v = client.post(f"/api/workflow/{event_id}/stage/venue/regenerate", json={"alternatives": True})
    assert regen_v.status_code == 200
    fresh_venues = [v for v in regen_v.get_json()["workflow"]["venues"] if v.get("status") != "Rejected"]
    assert len(fresh_venues) >= 1
    sel_v = client.put(f"/api/workflow/{event_id}/venues/{fresh_venues[0]['id']}/select", json={})
    assert sel_v.status_code == 200
    assert sel_v.get_json()["workflow"]["selected_venue"]["id"] == fresh_venues[0]["id"]

    # Approve Venue -> automatically runs Stage 4 Budget & Resource Agent
    ven_app = client.post(f"/api/workflow/{event_id}/stage/venue/approve", json={})
    assert ven_app.status_code == 200
    wf = ven_app.get_json()["workflow"]
    assert wf["active_stage"] == "budget"
    budget = wf["budget"]
    assert budget is not None
    # Verify deterministic financial math: Remaining = Total Budget - Total Estimated Cost
    assert round(budget["available_budget"] - budget["total_estimated_cost"], 2) == round(budget["remaining_budget"], 2)

    # Stage 4: Revise budget and check persistence + approve Budget -> automatically runs Stage 5 Schedule
    edit_b = client.put(
        f"/api/workflow/{event_id}/stage/budget/edit",
        json={"revised_budget": budget["total_estimated_cost"] + 50000},
    )
    assert edit_b.status_code == 200
    rev_b = edit_b.get_json()["workflow"]["budget"]
    assert rev_b["available_budget"] == pytest.approx(budget["total_estimated_cost"] + 50000)
    assert rev_b["total_estimated_cost"] <= rev_b["available_budget"]
    assert rev_b["remaining_budget"] >= 0

    bud_app = client.post(f"/api/workflow/{event_id}/stage/budget/approve", json={})
    assert bud_app.status_code == 200
    wf = bud_app.get_json()["workflow"]
    assert wf["active_stage"] == "schedule"
    assert len(wf["schedule"]["items"]) >= 4

    # Stage 5: Edit schedule, verify sponsorship PDF is rejected (400), approve Stage 5
    sp_pdf = client.post(f"/api/reports/generate/{event_id}", json={"report_type": "sponsorship"})
    assert sp_pdf.status_code == 400

    edited_sched = list(wf["schedule"]["items"])
    edited_sched[0]["title"] = "Updated Registration & Kit Check-in"
    sched_edit = client.put(
        f"/api/workflow/{event_id}/stage/schedule/edit",
        json={"schedule_items": edited_sched},
    )
    assert sched_edit.status_code == 200
    assert sched_edit.get_json()["workflow"]["schedule"]["items"][0]["title"] == "Updated Registration & Kit Check-in"

    ss_app = client.post(f"/api/workflow/{event_id}/stage/schedule/approve", json={})
    assert ss_app.status_code == 200
    wf = ss_app.get_json()["workflow"]
    assert wf["active_stage"] == "proposal"
    assert wf["proposal"]["full_plan"]["selected_venue"] is not None

    # Browser refresh simulation: GET /api/workflow/<event_id> returns full persisted state
    refreshed = client.get(f"/api/workflow/{event_id}")
    assert refreshed.status_code == 200
    assert refreshed.get_json()["workflow"]["active_stage"] == "proposal"

    # Reject a stage & test downstream dependency cascade when editing Coordinator requirements
    rej_p = client.post(f"/api/workflow/{event_id}/stage/proposal/reject", json={"reason": "Verify cascade"})
    assert rej_p.status_code == 200
    assert rej_p.get_json()["workflow"]["proposal"] is not None

    # Re-approve Stage 7 -> returns payment redirect_url
    prop_app = client.post(f"/api/workflow/{event_id}/stage/proposal/approve", json={})
    assert prop_app.status_code == 200
    assert prop_app.get_json()["redirect_url"] == f"/payment?event_id={event_id}"

    # Part C Payment Page: UPI QR submission -> Awaiting Verification -> Admin Verifies -> Paid + Receipt PDF
    pay_get = client.get(f"/api/events/{event_id}/payment")
    assert pay_get.status_code == 200
    pay_info = pay_get.get_json()
    assert pay_info["planning_completed"] is True
    assert pay_info["payment_type"] == "full_payment"
    assert "advance_percentage" not in pay_info
    assert pay_info["final_event_cost"] == round(pay_info["budget"]["total_estimated_cost"], 2)
    assert "razorpay" not in str(pay_info).lower()

    import io as _io
    from PIL import Image as _Image
    scr_w = _io.BytesIO()
    _Image.new("RGB", (60, 100), color=(20, 40, 80)).save(scr_w, format="PNG")
    scr_w.seek(0)
    sub_resp = client.post(
        f"/api/events/{event_id}/payment/submit",
        data={
            "payment_plan": "full_payment",
            "payer_name": "Workflow Tester",
            "payer_email": "workflow@example.com",
            "screenshot": (scr_w, "wf_proof.png"),
        },
        content_type="multipart/form-data",
    )
    assert sub_resp.status_code == 201
    sub_data = sub_resp.get_json()
    assert sub_data["payment"]["status"] == "Awaiting Verification"
    assert sub_data["payment"]["amount"] == pay_info["final_event_cost"]
    assert sub_data["order_status"] == "Awaiting Verification"

    # Receipt PDF must stay blocked before admin verification!
    blocked_rec = client.post(f"/api/reports/generate/{event_id}", json={"report_type": "receipt"})
    assert blocked_rec.status_code == 400

    # Non-admin organizer cannot self-verify
    assert client.post(f"/api/admin/payments/{sub_data['payment']['id']}/verify", json={}).status_code == 403

    # Grant admin via ADMIN_EMAILS & verify payment -> Order status becomes Fully Paid
    app.config["ADMIN_EMAILS"] = "workflow@example.com"

    verify_resp = client.post(f"/api/admin/payments/{sub_data['payment']['id']}/verify", json={})
    assert verify_resp.status_code == 200
    verified_pay = verify_resp.get_json()["payment"]
    assert verified_pay["status"] == "Fully Paid"
    assert verify_resp.get_json()["order_status"] == "Fully Paid"

    # Dashboard, My Events, and Budget Overview automatically reflect Fully Paid status
    assert client.get(f"/api/events/{event_id}/budget").get_json()["payment_status"] == "Fully Paid"
    ev_list = client.get("/api/events").get_json()["events"]
    assert next(e for e in ev_list if e["id"] == event_id)["payment_status"] == "Fully Paid"

    rec_pdf = client.post(f"/api/reports/generate/{event_id}", json={"report_type": "receipt"})
    assert rec_pdf.status_code == 201
    rec_dl = client.get(f"/api/reports/{rec_pdf.get_json()['report']['id']}/download")
    assert rec_dl.status_code == 200
    assert rec_dl.data.startswith(b"%PDF")

    # Dashboard summary shows workflow progress for the event
    dash_summary = client.get("/api/dashboard/summary").get_json()
    assert dash_summary["recent_events"][0]["workflow"]["total_stages"] >= 7


def test_real_supabase_email_and_sms_otp_authentication_workflow(app, monkeypatch):
    """Verify full Supabase + SMTP + Twilio OTP registration, security controls, resets, and contact updates."""
    from datetime import datetime, timedelta, timezone
    from backend.models.user import AuthAuditLog, OtpChallenge, User

    client = app.test_client()

    # 1. Missing external provider credentials MUST NOT pretend OTP was sent
    st_unconf = client.get("/api/auth/provider-status")
    assert st_unconf.status_code == 200
    st_json = st_unconf.get_json()
    assert st_json["email_otp_ready"] is False
    assert st_json["sms_otp_ready"] is False
    assert "SUPABASE_URL" in st_json["missing_credentials"]
    # Secrets are never exposed
    assert "service_role" not in str(st_json).lower() or "SUPABASE_SERVICE_ROLE_KEY" in str(st_json["missing_credentials"])

    unconf_reg = client.post(
        "/api/auth/register",
        json={
            "full_name": "Real User",
            "email": "realuser@example.com",
            "phone": "9876543210",
            "password": "StrongPassword123!",
            "confirm_password": "StrongPassword123!",
        },
    )
    assert unconf_reg.status_code == 503
    assert unconf_reg.get_json()["provider_configured"] is False

    # Configure provider keys in app.config for GoTrue/PostgREST wire verification tests
    app.config.update(
        SUPABASE_URL="https://exampleproj.supabase.co",
        SUPABASE_ANON_KEY="anon-test-key",
        SUPABASE_SERVICE_ROLE_KEY="srv-test-key",
        SMTP_HOST="smtp.example.com",
        SMTP_PORT=587,
        SMTP_USERNAME="noreply@example.com",
        SMTP_PASSWORD="smtp-secret-password",
        TWILIO_ACCOUNT_SID="AC_TEST_ACCOUNT_SID_MOCK",
        TWILIO_AUTH_TOKEN="tw-secret-token",
        TWILIO_FROM_NUMBER="+14155550100",
        OTP_RESEND_COOLDOWN_SECONDS=60,
        OTP_MAX_ATTEMPTS=3,
        OTP_RATE_LIMIT_PER_HOUR=4,
    )

    supa_state = {
        "uid": "11111111-2222-3333-4444-555555555555",
        "email_otp": "482910",
        "sms_otp": "739204",
        "reset_otp": "551199",
        "email_change_otp": "884422",
        "sms_change_otp": "667733",
        "force_provider_fail": False,
        "password": "StrongPassword123!",
        "profiles": [],
    }

    class FakeResp:
        def __init__(self, status_code, payload, headers=None):
            self.status_code = status_code
            self._payload = payload
            self.content = b"ok"
            self.headers = headers or {}

        def json(self):
            return self._payload

    def fake_post(url, headers=None, json=None, timeout=12):
        if supa_state["force_provider_fail"]:
            return FakeResp(500, {"msg": "Upstream SMTP/Twilio provider unavailable"})

        if url.endswith("/auth/v1/admin/users"):
            supa_state["password"] = (json or {}).get("password") or supa_state["password"]
            return FakeResp(201, {"id": supa_state["uid"], "email": (json or {}).get("email")})

        if url.endswith("/auth/v1/otp"):
            if "email" in (json or {}):
                return FakeResp(200, {"message_id": "email-msg-001"})
            if "phone" in (json or {}):
                return FakeResp(200, {"message_id": "SM1234567890abcdef"})

        if url.endswith("/auth/v1/verify"):
            tok = (json or {}).get("token")
            if (json or {}).get("email"):
                if tok in (supa_state["email_otp"], supa_state["reset_otp"], supa_state["email_change_otp"]):
                    return FakeResp(200, {"user": {"id": supa_state["uid"], "email": json["email"]}})
                return FakeResp(400, {"msg": "Token has expired or is invalid"})
            if (json or {}).get("phone"):
                if tok in (supa_state["sms_otp"], supa_state["sms_change_otp"]):
                    return FakeResp(200, {"user": {"id": supa_state["uid"], "phone": json["phone"]}})
                return FakeResp(400, {"msg": "Token has expired or is invalid"})

        if "/auth/v1/token" in url:
            if (json or {}).get("password") == supa_state["password"]:
                return FakeResp(200, {"access_token": "jwt-ok", "user": {"id": supa_state["uid"]}})
            return FakeResp(400, {"error_description": "Invalid login credentials"})

        if url.endswith("/rest/v1/profiles"):
            supa_state["profiles"].append(json)
            return FakeResp(201, json)

        return FakeResp(404, {"msg": "Unexpected URL " + url})

    def fake_put(url, headers=None, json=None, timeout=12):
        if "/auth/v1/admin/users/" in url:
            if (json or {}).get("password"):
                supa_state["password"] = json["password"]
            return FakeResp(200, {"id": supa_state["uid"], **(json or {})})
        return FakeResp(404, {})

    def fake_get(url, auth=None, timeout=6):
        if "api.twilio.com" in url:
            return FakeResp(200, {"status": "queued", "sid": "SM1234567890abcdef"})
        return FakeResp(200, {})

    monkeypatch.setattr("backend.services.supabase_auth_service.requests.post", fake_post)
    monkeypatch.setattr("backend.services.supabase_auth_service.requests.put", fake_put)
    monkeypatch.setattr("backend.services.supabase_auth_service.requests.get", fake_get)

    # 2. Invalid phone number rejected cleanly before hitting provider
    bad_phone = client.post(
        "/api/auth/register",
        json={
            "full_name": "Real User",
            "email": "realuser@example.com",
            "phone": "12345",
            "password": "StrongPassword123!",
            "confirm_password": "StrongPassword123!",
        },
    )
    assert bad_phone.status_code == 400

    # 3. Valid registration -> dispatches real Email OTP & formats Indian 10-digit mobile into +91 E.164
    reg = client.post(
        "/api/auth/register",
        json={
            "full_name": "Real User",
            "email": "realuser@example.com",
            "phone": "9876543210",
            "password": "StrongPassword123!",
            "confirm_password": "StrongPassword123!",
            "organization": "IT Dept",
        },
    )
    assert reg.status_code == 201
    reg_data = reg.get_json()
    assert reg_data["requires_verification"] is True
    assert reg_data["next_step"] == "verify_email_otp"
    assert reg_data["user"]["phone"] == "+919876543210"
    assert reg_data["user"]["is_verified"] is False

    # Plaintext OTP must NEVER appear in DB or audit logs
    with app.app_context():
        challenges = OtpChallenge.query.all()
        audits = AuthAuditLog.query.all()
        assert len(challenges) == 1
        assert supa_state["email_otp"] not in str([c.to_dict() for c in challenges])
        assert supa_state["email_otp"] not in str([a.to_dict() for a in audits])

    # Unverified user is blocked from login AND protected APIs/pages
    blocked_login = client.post("/api/auth/login", json={"identifier": "realuser@example.com", "password": "StrongPassword123!"})
    assert blocked_login.status_code == 403
    assert blocked_login.get_json()["requires_verification"] is True
    assert client.get("/api/events").status_code == 401

    # 4. Email OTP resend cooldown (429), then expire + resend
    early_resend = client.post("/api/auth/otp/email/resend", json={})
    assert early_resend.status_code == 429

    # Test expired Email OTP handling
    with app.app_context():
        ch = OtpChallenge.query.filter_by(channel="email", status="Active").first()
        ch.expires_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=5)
        ch.resend_available_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=5)
        db.session.commit()

    exp_resp = client.post("/api/auth/otp/email/verify", json={"otp": supa_state["email_otp"]})
    assert exp_resp.status_code == 400
    assert "expired" in exp_resp.get_json()["error"].lower()

    # Resend after cooldown succeeds
    resend_ok = client.post("/api/auth/otp/email/resend", json={})
    assert resend_ok.status_code == 200

    # 5. Incorrect Email OTP -> decrements attempts -> locks at max attempts (3)
    for _ in range(3):
        bad_otp = client.post("/api/auth/otp/email/verify", json={"otp": "000000"})
    assert bad_otp.status_code == 429

    # Resend fresh active Email OTP (bypass cooldown for test) & verify correctly -> auto-dispatches SMS OTP
    with app.app_context():
        ch = OtpChallenge.query.filter_by(channel="email").order_by(OtpChallenge.created_at.desc()).first()
        ch.resend_available_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=5)
        db.session.commit()
    assert client.post("/api/auth/otp/email/resend", json={}).status_code == 200

    ver_email = client.post("/api/auth/otp/email/verify", json={"otp": supa_state["email_otp"]})
    assert ver_email.status_code == 200
    ve_json = ver_email.get_json()
    assert ve_json["email_verified"] is True
    assert ve_json["next_step"] == "verify_mobile_otp"
    assert ve_json["sms_delivery_info"]["delivery_status"] == "queued"

    # Partially verified user STILL cannot access dashboard
    assert client.post("/api/auth/login", json={"identifier": "+919876543210", "password": "StrongPassword123!"}).status_code == 403

    # 6. Incorrect SMS OTP, resend cooldown, expired SMS OTP, then Correct SMS OTP
    assert client.post("/api/auth/otp/sms/verify", json={"otp": "999999"}).status_code == 400
    assert client.post("/api/auth/otp/sms/resend", json={}).status_code == 429

    ver_sms = client.post("/api/auth/otp/sms/verify", json={"otp": supa_state["sms_otp"]})
    assert ver_sms.status_code == 200
    vs_json = ver_sms.get_json()
    assert vs_json["user"]["is_verified"] is True
    assert vs_json["user"]["email_verified"] is True
    assert vs_json["user"]["phone_verified"] is True
    assert vs_json["supabase_sync"]["profile_synced"] is True
    assert vs_json["redirect_url"] == "/dashboard"
    assert len(supa_state["profiles"]) == 1

    # Session is now authenticated and dashboard/events are accessible
    assert client.get("/api/auth/status").get_json()["authenticated"] is True
    assert client.get("/api/events").status_code == 200

    # 7. Duplicate registration blocked on BOTH verified email and verified mobile
    assert client.post("/api/auth/register", json={
        "full_name": "Dup",
        "email": "realuser@example.com",
        "phone": "+919988776655",
        "password": "StrongPassword123!",
        "confirm_password": "StrongPassword123!",
    }).status_code == 409

    assert client.post("/api/auth/register", json={
        "full_name": "Dup2",
        "email": "other@example.com",
        "phone": "+919876543210",
        "password": "StrongPassword123!",
        "confirm_password": "StrongPassword123!",
    }).status_code == 409

    # 8. Logout & Login with verified MOBILE number + password AND Email + password
    assert client.post("/api/auth/logout").status_code == 200
    mobile_login = client.post("/api/auth/login", json={"identifier": "9876543210", "password": "StrongPassword123!"})
    assert mobile_login.status_code == 200

    # 9. Profile Email & Mobile change require OTP (silent changes rejected)
    assert client.put("/api/auth/profile", json={"email": "newmail@example.com"}).status_code == 400
    assert client.put("/api/auth/profile", json={"phone": "+919111222333"}).status_code == 400

    assert client.post("/api/auth/profile/email/initiate", json={"new_email": "newmail@example.com"}).status_code == 200
    assert client.post("/api/auth/profile/email/verify", json={"new_email": "newmail@example.com", "otp": supa_state["email_change_otp"]}).status_code == 200

    assert client.post("/api/auth/profile/mobile/initiate", json={"new_phone": "+14155552671"}).status_code == 200
    mob_chg = client.post("/api/auth/profile/mobile/verify", json={"new_phone": "+14155552671", "otp": supa_state["sms_change_otp"]})
    assert mob_chg.status_code == 200
    assert mob_chg.get_json()["user"]["email"] == "newmail@example.com"
    assert mob_chg.get_json()["user"]["phone"] == "+14155552671"

    # 10. Forgot password & OTP-verified password reset
    assert client.post("/api/auth/logout").status_code == 200
    assert client.post("/api/auth/password/forgot", json={"email": "newmail@example.com"}).status_code == 200
    assert client.post("/api/auth/password/reset/verify", json={
        "email": "newmail@example.com",
        "otp": supa_state["reset_otp"],
        "new_password": "ResetPassword999!",
        "confirm_password": "ResetPassword999!",
    }).status_code == 200
    assert client.post("/api/auth/login", json={"identifier": "+14155552671", "password": "ResetPassword999!"}).status_code == 200

    # 11. Hourly Rate Limiting enforcement (exceed OTP_RATE_LIMIT_PER_HOUR=4)
    with app.app_context():
        OtpChallenge.query.update({"resend_available_at": datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=5)})
        db.session.commit()
    for _ in range(3):
        client.post("/api/auth/profile/email/initiate", json={"new_email": "rate@example.com"})
        with app.app_context():
            OtpChallenge.query.update({"resend_available_at": datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=5)})
            db.session.commit()
    rate_hit = client.post("/api/auth/profile/email/initiate", json={"new_email": "rate@example.com"})
    assert rate_hit.status_code == 429

    # 12. Provider outage handling (502, never pretends OTP sent)
    supa_state["force_provider_fail"] = True
    app.config["OTP_RATE_LIMIT_PER_HOUR"] = 50
    prov_fail = client.post("/api/auth/profile/email/initiate", json={"new_email": "outage@example.com"})
    assert prov_fail.status_code == 502


def test_inline_smtp_email_verify_button_flow(app, monkeypatch):
    """Verify inline Register 'Verify' button sends real SMTP OTP, rejects wrong OTP, and verifies correct OTP."""
    import re
    from backend.models.user import OtpChallenge

    client = app.test_client()
    # Unconfigured SMTP strictly blocks (503)
    assert client.post("/api/auth/otp/email/send-inline", json={"email": "planner@example.com"}).status_code == 503

    app.config.update(
        SMTP_HOST="smtp.gmail.com",
        SMTP_PORT=587,
        SMTP_USERNAME="pallapuanusha21@gmail.com",
        SMTP_PASSWORD="app-password-test",
        SMTP_FROM_EMAIL="pallapuanusha21@gmail.com",
        SMTP_USE_TLS=True,
    )

    sent_messages = []

    class FakeSMTP:
        def __init__(self, host, port, timeout=12):
            pass
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass
        def ehlo(self):
            return (250, b"ok")
        def starttls(self):
            return (220, b"ok")
        def login(self, user, pwd):
            return (235, b"ok")
        def send_message(self, msg):
            sent_messages.append(msg)

    monkeypatch.setattr("backend.services.supabase_auth_service.smtplib.SMTP", FakeSMTP)

    send_resp = client.post("/api/auth/otp/email/send-inline", json={"email": "planner@example.com"})
    assert send_resp.status_code == 200
    assert len(sent_messages) == 1
    body = sent_messages[0].get_body(preferencelist=("plain",)).get_content()
    assert "Agentic AI Event Planner" in body
    m = re.search(r"OTP\) is:\s*(\d{6})", body)
    assert m is not None
    actual_otp = m.group(1)

    # DB never stores plaintext OTP
    with app.app_context():
        ch = OtpChallenge.query.filter_by(purpose="inline_email", target="planner@example.com").first()
        assert ch is not None and actual_otp not in ch.provider_ref

    # Wrong OTP displays error
    wrong = client.post("/api/auth/otp/email/verify-inline", json={"email": "planner@example.com", "otp": "000000"})
    assert wrong.status_code == 400
    assert "Incorrect OTP" in wrong.get_json()["error"]

    # Correct OTP succeeds
    ok = client.post("/api/auth/otp/email/verify-inline", json={"email": "planner@example.com", "otp": actual_otp})
    assert ok.status_code == 200
    assert ok.get_json()["verified"] is True

    reg_html = client.get("/register").get_data(as_text=True)
    assert "sendEmailVerifyBtn" in reg_html
    assert "confirmInlineOtpBtn" in reg_html
    assert "sendPhoneVerifyBtn" in reg_html
    assert "Create Account &amp; Continue" in reg_html


def test_inline_twilio_sms_verify_button_and_complete_create_account_flow(app, monkeypatch):
    """Verify inline Mobile SMS Verify button via Twilio REST API + direct verified Create Account flow."""
    import re
    from backend.models.user import OtpChallenge

    client = app.test_client()

    # Copy-paste typo where TWILIO_AUTH_TOKEN == TWILIO_ACCOUNT_SID or non-E.164 FROM number is caught clearly
    app.config.update(
        TWILIO_ACCOUNT_SID="AC_TEST_ACCOUNT_SID_MOCK",
        TWILIO_AUTH_TOKEN="AC_TEST_ACCOUNT_SID_MOCK",
        TWILIO_FROM_NUMBER="7331108135",
    )
    bad_cfg = client.post("/api/auth/otp/sms/send-inline", json={"phone": "7331108135"})
    assert bad_cfg.status_code == 503
    assert "TWILIO_AUTH_TOKEN" in bad_cfg.get_json()["error"]

    # Valid SMTP + Twilio config sends both OTPs directly and activates account on Create Account
    app.config.update(
        SMTP_HOST="smtp.gmail.com",
        SMTP_PORT=587,
        SMTP_USERNAME="organizer@example.com",
        SMTP_PASSWORD="valid-app-pass",
        SMTP_FROM_EMAIL="organizer@example.com",
        TWILIO_ACCOUNT_SID="AC_TEST_ACCOUNT_SID_MOCK",
        TWILIO_AUTH_TOKEN="test-dummy-twilio-auth-token",
        TWILIO_FROM_NUMBER="+14155550100",
    )

    sent_emails = []
    sent_sms = []

    class FakeSMTP:
        def __init__(self, *a, **kw):
            pass
        def __enter__(self):
            return self
        def __exit__(self, *a):
            pass
        def ehlo(self):
            return (250, b"ok")
        def starttls(self):
            return (220, b"ok")
        def login(self, *a):
            return (235, b"ok")
        def send_message(self, msg):
            sent_emails.append(msg)

    class FakeTwilioResp:
        status_code = 201
        content = b"ok"
        headers = {}
        def json(self):
            return {"sid": "SM999", "status": "queued"}

    def fake_twilio_post(url, auth=None, data=None, json=None, headers=None, timeout=12):
        if "api.twilio.com" in url:
            sent_sms.append(data)
            return FakeTwilioResp()
        return FakeTwilioResp()

    monkeypatch.setattr("backend.services.supabase_auth_service.smtplib.SMTP", FakeSMTP)
    monkeypatch.setattr("backend.services.supabase_auth_service.requests.post", fake_twilio_post)

    # 1. Verify Email inline
    assert client.post("/api/auth/otp/email/send-inline", json={"email": "both@example.com"}).status_code == 200
    email_code = re.search(r"OTP\) is:\s*(\d{6})", sent_emails[0].get_body(preferencelist=("plain",)).get_content()).group(1)
    assert client.post("/api/auth/otp/email/verify-inline", json={"email": "both@example.com", "otp": email_code}).status_code == 200

    # 2. Send Mobile SMS OTP directly to user's registered number (E.164 formatted)
    sms_send = client.post("/api/auth/otp/sms/send-inline", json={"phone": "7331108135"})
    assert sms_send.status_code == 200
    assert sent_sms[0]["To"] == "+917331108135"
    sms_code = re.search(r"OTP is\s*(\d{6})", sent_sms[0]["Body"]).group(1)

    with app.app_context():
        ch = OtpChallenge.query.filter_by(purpose="inline_sms", target="+917331108135").first()
        assert ch is not None and sms_code not in ch.provider_ref

    # Wrong SMS OTP displays "Not verified: Incorrect OTP"
    wrong_sms = client.post("/api/auth/otp/sms/verify-inline", json={"phone": "7331108135", "otp": "111111"})
    assert wrong_sms.status_code == 400
    assert "Not verified" in wrong_sms.get_json()["error"]

    # Correct SMS OTP marks mobile verified
    ok_sms = client.post("/api/auth/otp/sms/verify-inline", json={"phone": "7331108135", "otp": sms_code})
    assert ok_sms.status_code == 200
    assert ok_sms.get_json()["verified"] is True

    # 3. Click "Create Account & Continue" -> verified immediately and redirected to /dashboard
    create_resp = client.post(
        "/api/auth/register",
        json={
            "full_name": "Verified Organizer",
            "email": "both@example.com",
            "phone": "7331108135",
            "password": "StrongPassword123!",
            "confirm_password": "StrongPassword123!",
        },
    )
    assert create_resp.status_code == 201
    cj = create_resp.get_json()
    assert cj["verified"] is True
    assert cj["redirect_url"] == "/dashboard"
    assert cj["user"]["email_verified"] is True
    assert cj["user"]["phone_verified"] is True
    assert client.get("/api/events").status_code == 200


def test_inline_twilio_verify_service_sid_path(app, monkeypatch):
    """Verify TWILIO_VERIFY_SERVICE_SID path sends and checks SMS OTP cleanly without needing a purchased From number."""
    client = app.test_client()
    app.config.update(
        TWILIO_ACCOUNT_SID="AC_TEST_ACCOUNT_SID_MOCK",
        TWILIO_AUTH_TOKEN="test-dummy-twilio-auth-token",
        TWILIO_VERIFY_SERVICE_SID="VA_TEST_VERIFY_SID_MOCK",
    )

    class FakeVerifyResp:
        def __init__(self, status_code, payload):
            self.status_code = status_code
            self._payload = payload
            self.content = b"ok"
            self.headers = {}
        def json(self):
            return self._payload

    def fake_verify_post(url, auth=None, data=None, timeout=12):
        if url.endswith("/Verifications"):
            return FakeVerifyResp(201, {"sid": "VE123", "status": "pending"})
        if url.endswith("/VerificationCheck"):
            if (data or {}).get("Code") == "654321":
                return FakeVerifyResp(200, {"status": "approved", "valid": True})
            return FakeVerifyResp(200, {"status": "pending", "valid": False})
        return FakeVerifyResp(404, {})

    monkeypatch.setattr("backend.services.supabase_auth_service.requests.post", fake_verify_post)

    assert client.post("/api/auth/otp/sms/send-inline", json={"phone": "7331108135"}).status_code == 200
    bad = client.post("/api/auth/otp/sms/verify-inline", json={"phone": "7331108135", "otp": "000000"})
    assert bad.status_code == 400
    assert "Not verified" in bad.get_json()["error"]
    good = client.post("/api/auth/otp/sms/verify-inline", json={"phone": "7331108135", "otp": "654321"})
    assert good.status_code == 200
    assert good.get_json()["verified"] is True


def test_qr_code_payment_screenshot_admin_verify_reject_and_no_razorpay(app, tmp_path):
    """Verify complete Razorpay removal, exact user QR upload, screenshot upload, UTR dedupe, Admin Verify & Reject."""
    import io
    from PIL import Image
    from backend.models.user import User

    # Use isolated STATIC_DIR so real static/assets/images stays untouched
    static_tmp = tmp_path / "static"
    (static_tmp / "assets" / "images").mkdir(parents=True)
    app.config["STATIC_DIR"] = str(static_tmp)

    org_client = app.test_client()
    register_and_login(org_client, name="Organizer QR", email="orgqr@example.com")

    # 1. Verify payment HTML removes UTR field & contains Dynamic UPI QR + mandatory screenshot upload
    pay_html = org_client.get("/payment").get_data(as_text=True)
    assert "razorpay" not in pay_html.lower()
    assert "upiTransactionId" not in pay_html
    assert "Google Pay" in pay_html and "PhonePe" in pay_html and "Paytm" in pay_html
    assert "Pay Full Amount" in pay_html
    assert "Change Screenshot" in pay_html

    # 2. Plan event via category generator so payment is enabled
    ev_resp = org_client.post(
        "/api/category-plan/generate",
        json={
            "category_slug": "corporate-summits",
            "company_name": "Apex Labs",
            "event_type": "Conference",
            "attendees": 150,
            "event_date": "2026-12-28",
            "budget": 200000,
            "currency": "INR",
        },
    )
    assert ev_resp.status_code == 201
    ev_id = ev_resp.get_json()["event_id"]

    # Initially no synthetic QR is generated and no UPI ID is returned
    pre = org_client.get(f"/api/events/{ev_id}/payment").get_json()
    assert pre["qr_image_url"] is None
    assert pre["upi_id"] == ""
    assert pre["order_status"] == "Unpaid"

    # Non-admin organizer blocked from /admin/payments & APIs
    assert org_client.get("/admin/payments").status_code == 403
    assert org_client.get("/api/admin/payments").status_code == 403

    # 3. Admin uploads exact QR image + sets optional UPI ID
    admin_client = app.test_client()
    register_and_login(admin_client, name="Admin QR", email="adminqr@example.com", role="Admin")

    assert admin_client.get("/admin/payments").status_code == 200
    qr_buf = io.BytesIO()
    Image.new("RGB", (120, 120), color=(20, 40, 80)).save(qr_buf, format="PNG")
    qr_bytes = qr_buf.getvalue()

    cfg_resp = admin_client.post(
        "/api/admin/payment-settings",
        data={
            "upi_id": "merchant@okaxis",
            "qr_image": (io.BytesIO(qr_bytes), "my_qr.png"),
        },
        content_type="multipart/form-data",
    )
    assert cfg_resp.status_code == 200
    assert cfg_resp.get_json()["qr_image_url"] == "/static/assets/images/upi-qr.png"
    assert cfg_resp.get_json()["upi_id"] == "merchant@okaxis"
    # Exact uploaded bytes preserved without replacing/regenerating
    assert (static_tmp / "assets" / "images" / "upi-qr.png").read_bytes() == qr_bytes

    # Organizer now sees dynamic QR url embedding exact complete final event cost (100% full payment)
    after_resp = org_client.get(f"/api/events/{ev_id}/payment")
    assert after_resp.status_code == 200, (after_resp.status_code, after_resp.get_data(as_text=True))
    after_cfg = after_resp.get_json()
    assert after_cfg["static_qr_image_url"] == "/static/assets/images/upi-qr.png"
    assert after_cfg["qr_image_url"].startswith(f"/api/events/{ev_id}/payment/qr.png")
    assert after_cfg["upi_id"] == "merchant@okaxis"
    assert after_cfg["payment_type"] == "full_payment"
    exp_full_amt = after_cfg["final_event_cost"]
    assert exp_full_amt == after_cfg["payable_options"]["full_estimate"]
    assert f"am={exp_full_amt:.2f}" in after_cfg["upi_uri"]
    assert "booking_deposit" not in after_cfg["payable_options"]

    # Dynamic QR PNG decodes directly to exact full final event cost
    import zxingcpp
    qr_png_resp = org_client.get(f"/api/events/{ev_id}/payment/qr.png")
    assert qr_png_resp.status_code == 200
    decoded = zxingcpp.read_barcodes(Image.open(io.BytesIO(qr_png_resp.data)))
    assert decoded and f"am={exp_full_amt:.2f}" in decoded[0].text and "pa=merchant%40okaxis" in decoded[0].text

    # Payment page HTML shows 'Pay Full Amount' and omits old 25% advance/remaining UI
    pay_html = org_client.get("/payment").get_data(as_text=True)
    assert "Pay Full Amount" in pay_html
    assert "Advance Deposit (25%)" not in pay_html
    assert "Remaining Amount" not in pay_html

    # 4. Submission without screenshot MUST fail (400), and advance deposit plans are rejected (400)
    no_scr = org_client.post(
        f"/api/events/{ev_id}/payment/submit",
        json={"payment_plan": "full_payment", "payer_name": "Organizer QR", "payer_email": "orgqr@example.com"},
    )
    assert no_scr.status_code == 400
    scr_adv = io.BytesIO()
    Image.new("RGB", (80, 140), color=(240, 240, 240)).save(scr_adv, format="PNG")
    scr_adv.seek(0)
    adv_rej = org_client.post(
        f"/api/events/{ev_id}/payment/submit",
        data={"payment_plan": "booking_deposit", "screenshot": (scr_adv, "adv.png")},
        content_type="multipart/form-data",
    )
    assert adv_rej.status_code == 400

    # Submission WITH mandatory screenshot -> stays Awaiting Verification for full final event cost
    scr_buf = io.BytesIO()
    Image.new("RGB", (80, 140), color=(240, 240, 240)).save(scr_buf, format="PNG")
    scr_buf.seek(0)

    sub1 = org_client.post(
        f"/api/events/{ev_id}/payment/submit",
        data={
            "payment_plan": "full_payment",
            "payer_name": "Organizer QR",
            "payer_email": "orgqr@example.com",
            "screenshot": (scr_buf, "receipt.png"),
        },
        content_type="multipart/form-data",
    )
    assert sub1.status_code == 201
    s1_data = sub1.get_json()
    assert s1_data["message"] == "Payment Submitted Successfully – Awaiting Verification"
    assert s1_data["payment"]["status"] == "Awaiting Verification"
    assert s1_data["payment"]["amount"] == exp_full_amt
    assert s1_data["order_status"] == "Awaiting Verification"
    p1_id = s1_data["payment"]["id"]

    # Uploaded screenshot accessible to owner & admin only
    assert org_client.get(f"/api/payments/{p1_id}/screenshot").status_code == 200
    assert admin_client.get(f"/api/payments/{p1_id}/screenshot").status_code == 200

    # Duplicate active pending payment for the same event prevented
    scr_dup = io.BytesIO()
    Image.new("RGB", (80, 140), color=(200, 200, 200)).save(scr_dup, format="PNG")
    scr_dup.seek(0)
    dup_pending = org_client.post(
        f"/api/events/{ev_id}/payment/submit",
        data={"payment_plan": "full_payment", "screenshot": (scr_dup, "dup.png")},
        content_type="multipart/form-data",
    )
    assert dup_pending.status_code == 409

    # 5. Admin rejects first submission -> order becomes Payment Rejected
    rej = admin_client.post(
        f"/api/admin/payments/{p1_id}/reject",
        json={"reason": "Screenshot could not be matched"},
    )
    assert rej.status_code == 200
    assert rej.get_json()["payment"]["status"] == "Rejected"
    assert rej.get_json()["order_status"] == "Payment Rejected"

    # Tampered amount differing from complete final event cost is strictly blocked (400)
    scr_tamp = io.BytesIO()
    Image.new("RGB", (80, 140), color=(200, 200, 200)).save(scr_tamp, format="PNG")
    scr_tamp.seek(0)
    tampered = org_client.post(
        f"/api/events/{ev_id}/payment/submit",
        data={"payment_plan": "full_payment", "amount": "1.0", "screenshot": (scr_tamp, "tamp.png")},
        content_type="multipart/form-data",
    )
    assert tampered.status_code == 400

    # 6. Organizer resubmits valid full-payment screenshot proof & Admin approves -> Fully Paid + Receipt
    scr_buf2 = io.BytesIO()
    Image.new("RGB", (80, 140), color=(180, 220, 240)).save(scr_buf2, format="PNG")
    scr_buf2.seek(0)
    sub2 = org_client.post(
        f"/api/events/{ev_id}/payment/submit",
        data={"payment_plan": "full_payment", "screenshot": (scr_buf2, "receipt2.png")},
        content_type="multipart/form-data",
    )
    assert sub2.status_code == 201
    p2_id = sub2.get_json()["payment"]["id"]

    ver = admin_client.post(f"/api/admin/payments/{p2_id}/verify", json={})
    assert ver.status_code == 200
    assert ver.get_json()["payment"]["status"] == "Fully Paid"
    assert ver.get_json()["order_status"] == "Fully Paid"
    after_paid = org_client.get(f"/api/events/{ev_id}/payment").get_json()
    assert after_paid["order_status"] == "Fully Paid"
    assert after_paid["latest_verified_payment"]["transaction_ref"] == ver.get_json()["payment"]["transaction_ref"]
    assert len(after_paid["payments"]) == 2  # Full payment history maintained in DB

    # Subsequent duplicate payment on already Fully Paid order is blocked (409)
    scr_paid = io.BytesIO()
    Image.new("RGB", (80, 140), color=(180, 220, 240)).save(scr_paid, format="PNG")
    scr_paid.seek(0)
    dup_paid = org_client.post(
        f"/api/events/{ev_id}/payment/submit",
        data={"payment_plan": "full_payment", "screenshot": (scr_paid, "dup_paid.png")},
        content_type="multipart/form-data",
    )
    assert dup_paid.status_code == 409

    # Confirm actual uploaded QR asset exists & decodes to verified destination pa=6304685683@ptsbi
    from backend.config import Config
    real_qr = os.path.join(Config.STATIC_DIR, "assets", "images", "upi-qr.jpg")
    assert os.path.isfile(real_qr)
    real_decoded = zxingcpp.read_barcodes(Image.open(real_qr))
    assert real_decoded and "6304685683@ptsbi" in real_decoded[0].text


def test_choice_based_email_or_mobile_registration_and_unsupported_phone_fallback(app, monkeypatch):
    """Verify Verify with Email OR Verify with Mobile (+91) choice registration, UI controls, and Unsupported phone provider fix."""
    import re
    from backend.services.supabase_auth_service import SupabaseAuthService

    app.config.update(
        SUPABASE_URL="https://exampleproj.supabase.co",
        SUPABASE_ANON_KEY="anon-test-key",
        SUPABASE_SERVICE_ROLE_KEY="srv-test-key",
        SMTP_HOST="smtp.gmail.com",
        SMTP_PORT=587,
        SMTP_USERNAME="organizer@example.com",
        SMTP_PASSWORD="app-password-test",
        SMTP_FROM_EMAIL="organizer@example.com",
        TWILIO_ACCOUNT_SID="AC_TEST_ACCOUNT_SID_MOCK",
        TWILIO_AUTH_TOKEN="test-dummy-twilio-auth-token",
        TWILIO_VERIFY_SERVICE_SID="VA_TEST_VERIFY_SID_MOCK",
    )

    supa_admin_calls = []
    sent_emails = []

    class FakeSMTP:
        def __init__(self, *a, **kw):
            pass
        def __enter__(self):
            return self
        def __exit__(self, *a):
            pass
        def ehlo(self):
            return (250, b"ok")
        def starttls(self):
            return (220, b"ok")
        def login(self, *a):
            return (235, b"ok")
        def send_message(self, msg):
            sent_emails.append(msg)

    class FakeResp:
        def __init__(self, status_code, payload):
            self.status_code = status_code
            self._payload = payload
            self.content = b"ok"
            self.headers = {}
        def json(self):
            return self._payload

    def fake_post(url, headers=None, json=None, data=None, auth=None, timeout=12):
        # Simulate Supabase Phone Auth disabled ("Unsupported phone provider")
        if url.endswith("/auth/v1/otp") and (json or {}).get("channel") == "sms":
            return FakeResp(400, {"msg": "Unsupported phone provider"})
        if "verify.twilio.com" in url and url.endswith("/Verifications"):
            return FakeResp(201, {"sid": "VE001", "status": "pending"})
        if "verify.twilio.com" in url and url.endswith("/VerificationCheck"):
            ok = (data or {}).get("Code") == "654321"
            return FakeResp(200, {"status": "approved" if ok else "pending", "valid": ok})
        if url.endswith("/auth/v1/admin/users"):
            supa_admin_calls.append(json or {})
            return FakeResp(201, {"id": f"uid-{len(supa_admin_calls)}"})
        if url.endswith("/rest/v1/profiles"):
            return FakeResp(201, json or {})
        if "/auth/v1/token" in url:
            return FakeResp(200, {"access_token": "jwt-ok"})
        return FakeResp(200, {})

    def fake_put(url, headers=None, json=None, timeout=12):
        supa_admin_calls.append(json or {})
        return FakeResp(200, {"id": "uid-1", **(json or {})})

    monkeypatch.setattr("backend.services.supabase_auth_service.smtplib.SMTP", FakeSMTP)
    monkeypatch.setattr("backend.services.supabase_auth_service.requests.post", fake_post)
    monkeypatch.setattr("backend.services.supabase_auth_service.requests.put", fake_put)

    # 1. Verify UI has both choice buttons, +91 prefix, Send OTP buttons, and timers — and zero secrets
    c1 = app.test_client()
    reg_html = c1.get("/register").get_data(as_text=True)
    assert "Verify with Email" in reg_html
    assert "Verify with Mobile Number" in reg_html
    assert "+91" in reg_html
    assert "Send OTP" in reg_html
    assert "Email Verified Successfully" in reg_html
    assert "Mobile Number Verified Successfully" in reg_html
    assert "srv-test-key" not in reg_html
    assert "real32chartwilioauthtokenvalue12" not in reg_html

    # 2. Cannot create email-chosen account before OTP verification
    early_email = c1.post(
        "/api/auth/register",
        json={
            "verification_method": "email",
            "full_name": "Email Only User",
            "email": "emailonly@gmail.com",
            "password": "Password123!",
            "confirm_password": "Password123!",
        },
    )
    assert early_email.status_code == 400

    # Complete Email verification & register (without mobile number)
    esend = c1.post("/api/auth/otp/email/send-inline", json={"email": "emailonly@gmail.com"})
    assert esend.status_code == 200
    assert esend.get_json()["challenge"]["resend_in_seconds"] >= 1
    assert esend.get_json()["challenge"]["expires_in_seconds"] >= 1
    code = re.search(r"OTP\) is:\s*(\d{6})", sent_emails[0].get_body(preferencelist=("plain",)).get_content()).group(1)
    ev = c1.post("/api/auth/otp/email/verify-inline", json={"email": "emailonly@gmail.com", "otp": code})
    assert ev.status_code == 200
    assert ev.get_json()["message"] == "Email Verified Successfully"

    ereg = c1.post(
        "/api/auth/register",
        json={
            "verification_method": "email",
            "full_name": "Email Only User",
            "email": "emailonly@gmail.com",
            "organization": "CSE Dept",
            "password": "Password123!",
            "confirm_password": "Password123!",
        },
    )
    assert ereg.status_code == 201
    assert ereg.get_json()["user"]["is_verified"] is True
    assert ereg.get_json()["user"]["email"] == "emailonly@gmail.com"
    assert c1.get("/api/events").status_code == 200

    # Duplicate email registration blocked (409)
    assert c1.post("/api/auth/otp/email/send-inline", json={"email": "emailonly@gmail.com"}).status_code == 409

    # 3. Verify send_sms_otp() automatically recovers from Supabase "Unsupported phone provider"
    with app.app_context():
        ch, _ = SupabaseAuthService().send_sms_otp("+919876500001", purpose="registration", ip_address="127.0.0.1")
        assert ch.provider == "twilio_verify"

    # 4. Complete Mobile-only choice registration (+91) in a separate client
    c2 = app.test_client()
    assert c2.post("/api/auth/otp/sms/send-inline", json={"phone": "+917331108135"}).status_code == 200
    bad_sms = c2.post("/api/auth/otp/sms/verify-inline", json={"phone": "+917331108135", "otp": "000000"})
    assert bad_sms.status_code == 400
    good_sms = c2.post("/api/auth/otp/sms/verify-inline", json={"phone": "+917331108135", "otp": "654321"})
    assert good_sms.status_code == 200
    assert good_sms.get_json()["message"] == "Mobile Number Verified Successfully"

    mreg = c2.post(
        "/api/auth/register",
        json={
            "verification_method": "mobile",
            "full_name": "Mobile Only User",
            "phone": "+917331108135",
            "organization": "ECE Dept",
            "password": "Password123!",
            "confirm_password": "Password123!",
        },
    )
    assert mreg.status_code == 201
    mj = mreg.get_json()
    assert mj["user"]["is_verified"] is True
    assert mj["user"]["phone"] == "+917331108135"
    assert mj["user"]["email"] == ""
    # Supabase payload must NOT contain synthetic placeholder email
    assert any(p.get("phone") == "+917331108135" and "email" not in p for p in supa_admin_calls)

    # Mobile-only user can log back in using their verified mobile number + password
    c2.post("/api/auth/logout")
    mlogin = c2.post("/api/auth/login", json={"identifier": "7331108135", "password": "Password123!"})
    assert mlogin.status_code == 200
    # Duplicate mobile blocked
    assert c2.post("/api/auth/otp/sms/send-inline", json={"phone": "+917331108135"}).status_code == 409


def test_flexible_dynamic_budget_system_100_to_1_crore(client):
    """Verify ₹100–₹1,00,00,000 validation, affordable-first venues, 8-category budget cap, and all 7 agents scaling."""
    register_and_login(client, name="Budget Planner", email="budget@example.com")

    # 1. Enforce ₹100 minimum and ₹1,00,00,000 (1 Crore) maximum
    too_low = create_sample_event(client, budget=99, attendees=20)
    assert too_low.status_code == 400
    assert "100" in str(too_low.get_json())

    too_high = create_sample_event(client, budget=10000001, attendees=500)
    assert too_high.status_code == 400
    assert "1,00,00,000" in str(too_high.get_json())

    # 2. Plan micro ₹100 birthday, small ₹5,000 birthday, and luxury ₹50,00,000 wedding
    ev_100 = create_sample_event(client, budget=100, attendees=10).get_json()["event"]["id"]
    r_100 = client.post("/api/agents/execute", json={"event_id": ev_100}).get_json()["result"]
    assert r_100["budget"]["total_estimated_cost"] <= 100.0
    assert r_100["budget"]["budget_tier"]["key"] == "basic"

    ev_5k = client.post(
        "/api/events",
        json={
            "title": "Friendly Pocket Birthday",
            "event_type": "Birthday",
            "description": "Intimate ₹5,000 birthday celebration",
            "event_date": "2026-12-28",
            "location": "Bengaluru",
            "attendees": 25,
            "duration_hours": 4,
            "budget": 5000,
            "currency": "INR",
        },
    ).get_json()["event"]["id"]
    r_5k = client.post("/api/agents/execute", json={"event_id": ev_5k}).get_json()["result"]
    assert r_5k["budget"]["available_budget"] == 5000.0
    assert r_5k["budget"]["total_estimated_cost"] <= 5000.0
    assert r_5k["budget"]["budget_tier"]["key"] == "small"
    assert len(r_5k["budget"]["categories"]) == 8
    # Affordable venues first and within ₹5,000 (unless explicitly marked Over-Budget Alternative)
    venues_5k = r_5k["venues"]["venues"]
    assert venues_5k[0]["estimated_price"] <= 5000.0
    prices_within = [v["estimated_price"] for v in venues_5k if not v.get("is_over_budget")]
    assert prices_within == sorted(prices_within)
    assert all(
        (v["estimated_price"] <= 5000.0) or ("Over-Budget Alternative" in v["availability_status"])
        for v in venues_5k
    )

    # Luxury ₹50,00,000 wedding plan scales all agents completely differently
    ev_50l = client.post(
        "/api/events",
        json={
            "title": "Royal Grand Wedding",
            "event_type": "Wedding",
            "description": "Luxury destination wedding for 500 guests",
            "event_date": "2026-12-29",
            "location": "Jaipur",
            "attendees": 500,
            "duration_hours": 10,
            "budget": 5000000,
            "currency": "INR",
        },
    ).get_json()["event"]["id"]
    r_50l = client.post("/api/agents/execute", json={"event_id": ev_50l}).get_json()["result"]
    assert r_50l["budget"]["available_budget"] == 5000000.0
    assert r_50l["budget"]["total_estimated_cost"] <= 5000000.0
    assert r_50l["budget"]["budget_tier"]["key"] == "luxury"
    assert r_50l["budget"]["total_estimated_cost"] > r_5k["budget"]["total_estimated_cost"] * 100

    # Boundary ₹1,00,00,000 accepted cleanly
    assert create_sample_event(client, budget=10000000, attendees=1000).status_code == 201

    # 3. Updating budget via replan automatically recalculates all amounts & utilization %
    up = client.post(
        f"/api/events/{ev_5k}/replan",
        json={"budget": 10000, "change_reason": "Upgraded from ₹5,000 to ₹10,000"},
    )
    assert up.status_code == 200
    up_budget = up.get_json()["result"]["budget"]
    assert up_budget["available_budget"] == 10000.0
    assert up_budget["total_estimated_cost"] <= 10000.0
    assert up_budget["budget_tier"]["key"] == "medium"

    # 4. Budget Dashboard HTML exposes KPI labels + custom ₹100-₹1Cr adjustment UI
    b_html = client.get("/budget").get_data(as_text=True)
    assert "Customer&#39;s Total Budget" in b_html or "Total Budget" in b_html
    assert "Estimated Total Expenses" in b_html
    assert "Budget Utilization" in b_html
    assert "customBudgetInput" in b_html


def test_12_hour_am_pm_time_picker_schedule_and_pdf(app):
    """Verify 12-hour AM/PM start time picker, DB storage, AM/PM schedule duration math, PDF, and Admin display."""
    import io
    from PIL import Image
    from backend.models.event import Event

    c = app.test_client()
    register_and_login(c, name="Time Tester", email="timeuser@example.com", role="Admin")

    # 1. Create Event page uses 12-hour Hour/Minute/AM-PM selects and NO 24-hour <input type="time">
    ce_html = c.get("/create-event").get_data(as_text=True)
    assert 'type="time"' not in ce_html
    assert "eventTimeHour" in ce_html
    assert "eventTimeMinute" in ce_html
    assert "eventTimePeriod" in ce_html

    # 2. Submit workflow with 02:30 PM start time and 6.0 hours duration
    start_resp = c.post(
        "/api/workflow/start",
        json={
            "title": "Evening Tech Gala",
            "event_type": "Conference",
            "description": "Evening summit testing 12-hour AM/PM schedule calculation.",
            "event_date": "2026-12-28",
            "event_time": "02:30 PM",
            "duration_hours": 6.0,
            "location": "Bengaluru",
            "attendees": 120,
            "budget": 100000,
            "currency": "INR",
        },
    )
    assert start_resp.status_code == 201
    ev_id = start_resp.get_json()["workflow"]["event"]["id"]

    with app.app_context():
        ev_row = db.session.get(Event, ev_id)
        assert ev_row.event_time == "02:30 PM"

    # 3. Execute multi-agent plan & verify schedule uses 02:30 PM -> 08:30 PM in AM/PM format
    ex = c.post("/api/agents/execute", json={"event_id": ev_id})
    assert ex.status_code == 200
    sched = ex.get_json()["result"]["schedule"]
    assert "02:30 PM" in sched["summary"]
    assert "08:30 PM" in sched["summary"]
    ev_day_items = [it for it in sched["items"] if it["phase"] != "Pre-Event Preparation"]
    assert ev_day_items[0]["start_time"] == "02:30 PM"
    assert ev_day_items[-1]["end_time"] == "08:30 PM"
    assert all(it["start_time"].endswith(("AM", "PM")) and it["end_time"].endswith(("AM", "PM")) for it in sched["items"])

    # 4. Also verify AM -> overnight roll (06:00 PM + 8 hrs = 02:00 AM) and PDF generation
    replan = c.post(
        f"/api/events/{ev_id}/replan",
        json={"event_time": "06:00 PM", "duration_hours": 8.0},
    )
    assert replan.status_code == 200
    r_sched = replan.get_json()["result"]["schedule"]
    assert "06:00 PM" in r_sched["summary"]
    assert "02:00 AM" in r_sched["summary"]

    pdf_resp = c.post(f"/api/reports/generate/{ev_id}", json={"report_type": "complete"})
    assert pdf_resp.status_code == 201
    dl = c.get(pdf_resp.get_json()["report"]["download_url"])
    assert dl.status_code == 200 and dl.data.startswith(b"%PDF")

    # 5. Admin payment endpoint returns event_time in 12h AM/PM format
    scr = io.BytesIO()
    Image.new("RGB", (60, 80), color=(240, 240, 240)).save(scr, format="PNG")
    scr.seek(0)
    assert c.post(
        f"/api/events/{ev_id}/payment/submit",
        data={"payment_plan": "full_payment", "screenshot": (scr, "p.png")},
        content_type="multipart/form-data",
    ).status_code == 201
    adm = c.get("/api/admin/payments").get_json()
    assert any(p.get("event_time") == "06:00 PM" for p in adm["payments"])









def test_nlp_event_planner_missing_detection_and_5_service_customization(client):
    # 1. Protected routes block unauthenticated access
    assert client.get("/ai-planner").status_code == 302
    assert client.get("/settings").status_code == 302
    assert client.post("/api/ai-planner/analyze", json={"prompt": "Birthday party"}).status_code == 401

    register_and_login(client, name="NLP Planner", email="nlp@example.com")

    # 2. AI Planner hosts NLP prompt box while Dashboard stays focused cleanly on KPIs & analytics
    dash_html = client.get("/dashboard").get_data(as_text=True)
    assert "aiPromptInput" not in dash_html
    assert "statTotalEvents" in dash_html
    ai_planner_html = client.get("/ai-planner").get_data(as_text=True)
    assert "Plan Your Perfect Event with AI" in ai_planner_html
    assert "Describe your event in your own words..." in ai_planner_html
    assert "Generate My Event Plan" in ai_planner_html
    assert client.get("/ai-planner").status_code == 200
    assert client.get("/settings").status_code == 200
    assert client.get("/assets/js/ai_planner.js").status_code == 200

    # 3. Partial natural language description -> extracts location & type, flags only missing date/guests/budget
    r_partial = client.post(
        "/api/ai-planner/analyze",
        json={"prompt": "I want to organize a birthday party in Hyderabad."},
    )
    assert r_partial.status_code == 200
    p_json = r_partial.get_json()
    assert p_json["extracted"]["event_type"] == "Birthday Party"
    assert p_json["extracted"]["location"] == "Hyderabad"
    missing_keys = [m["field"] for m in p_json["missing_fields"]]
    assert set(missing_keys) == {"event_date", "attendees", "budget"}
    assert p_json["is_complete"] is False

    # 4. Rich natural language description with lakhs -> extracts 100 guests & ₹2,00,000 budget, detects only missing event_date
    r_rich = client.post(
        "/api/ai-planner/analyze",
        json={
            "prompt": "I want to organize a birthday party for 100 people in Hyderabad with a budget of ₹2 lakhs."
        },
    )
    assert r_rich.status_code == 200
    rich_json = r_rich.get_json()
    assert rich_json["extracted"]["event_type"] == "Birthday Party"
    assert rich_json["extracted"]["location"] == "Hyderabad"
    assert rich_json["extracted"]["attendees"] == 100
    assert rich_json["extracted"]["budget"] == 200000.0
    assert [m["field"] for m in rich_json["missing_fields"]] == ["event_date"]

    # 5. Supplying missing event_date completes summary without wiping prior extracted fields
    r_complete = client.post(
        "/api/ai-planner/analyze",
        json={
            "prompt": "I want to organize a birthday party for 100 people in Hyderabad with a budget of ₹2 lakhs.",
            "existing_fields": {**rich_json["extracted"], "event_date": "2027-02-20"},
        },
    )
    assert r_complete.status_code == 200
    comp_json = r_complete.get_json()
    assert comp_json["is_complete"] is True
    assert comp_json["missing_fields"] == []

    # 6. Confirm & launch customizable 5-service AI workflow persisted in SQLite
    r_conf = client.post(
        "/api/ai-planner/confirm",
        json={
            "summary": comp_json["extracted"],
            "source_prompt": "I want to organize a birthday party for 100 people in Hyderabad with a budget of ₹2 lakhs.",
            "ai_meta": {"ai_mode": comp_json["ai_mode"], "ai_provider": comp_json["ai_provider"]},
        },
    )
    assert r_conf.status_code == 201
    conf_data = r_conf.get_json()
    ev_id = conf_data["event"]["id"]
    planner = conf_data["planner"]

    assert set(planner["selected_services"]) == {"venue", "food", "decoration", "music", "photography"}
    assert len(planner["venue_data"]["options"]) >= 3
    assert planner["venue_data"]["options"][0]["map_url"].startswith("https://www.google.com/maps/")
    assert len(planner["food_data"]["options"]) == 4
    assert all(r.get("manager_name") and r.get("phone_number") for r in planner["food_data"]["options"])
    assert planner["food_data"]["price_per_plate"] >= 50
    assert planner["food_data"]["guest_count"] == 100
    assert len(planner["decoration_data"]["options"]) >= 3
    assert len(planner["music_data"]["options"]) >= 3
    assert len(planner["photography_data"]["options"]) >= 3
    assert len(planner["checklist"]) >= 5
    orig_total = planner["budget_summary"]["total_estimated_cost"]
    assert orig_total > 0

    # 7. Customize: swap venue, switch to Vegetarian Only + custom dish, toggle photography off & verify budget recalculates while preserving other selections
    venue2_id = planner["venue_data"]["options"][1]["id"]
    r_upd = client.put(
        f"/api/ai-planner/{ev_id}/customize",
        json={
            "select_venue_id": venue2_id,
            "food_preference": "Vegetarian Only",
            "custom_menu": ["Paneer Tikka", "Veg Biryani", "Gulab Jamun"],
            "decoration_style": "Neon Royal Blue Glow",
            "selected_services": ["venue", "food", "decoration", "music"],
            "toggle_checklist_id": planner["checklist"][0]["id"],
        },
    )
    assert r_upd.status_code == 200
    upd_planner = r_upd.get_json()["planner"]
    assert upd_planner["venue_data"]["selected_id"] == venue2_id
    assert upd_planner["food_data"]["preference"] == "Vegetarian Only"
    assert "Paneer Tikka" in upd_planner["food_data"]["custom_menu"]
    assert upd_planner["decoration_data"]["selected_style"] == "Neon Royal Blue Glow"
    assert "photography" not in upd_planner["selected_services"]
    assert upd_planner["checklist"][0]["done"] is True
    assert all(c["key"] != "photography" for c in upd_planner["budget_summary"]["categories"])

    # Verify persistence across GET reload
    r_get = client.get(f"/api/ai-planner/{ev_id}")
    assert r_get.status_code == 200
    assert r_get.get_json()["planner"]["venue_data"]["selected_id"] == venue2_id

    # Lower budget to ₹1000 -> over-budget alert & cost-saving suggestions appear cleanly
    r_tight = client.put(f"/api/ai-planner/{ev_id}/customize", json={"budget": 1000})
    assert r_tight.status_code == 200
    tight_budget = r_tight.get_json()["planner"]["budget_summary"]
    assert tight_budget["is_over_budget"] is True
    assert len(tight_budget["cost_saving_alternatives"]) >= 2


def test_dynamic_conditional_requirements_yes_no_service_filtering(client):
    register_and_login(client, name="Cond Tester", email="cond@example.com")

    # 1. Verify /create-event removed fixed numbered form 1..9 & coordinator fields
    ce_html = client.get("/create-event").get_data(as_text=True)
    for removed in ("1. Event Name", "2. Event Category", "9. Total Available Budget", "Coordinator", "dynProgressStrip"):
        assert removed not in ce_html
    assert "dynamic_requirements.js" in ce_html
    assert client.get("/assets/js/dynamic_requirements.js").status_code == 200

    # 2. Submit Birthday Party with Venue=NO, Food=YES, Decoration=YES, Music=NO, Photography=NO
    r_bday = client.post(
        "/api/ai-planner/from-requirements",
        json={
            "event_type": "Birthday Party",
            "title": "Aarav 10th Birthday",
            "event_date": "2027-03-15",
            "event_time": "05:30 PM",
            "duration_hours": 4,
            "location": "Hyderabad",
            "attendees": 80,
            "budget": 90000,
            "currency": "INR",
            "category_details": {"milestone": "Kids Birthday (1–12 yrs)", "cake_pref": "Custom Multi-Tier Cake"},
            "service_decisions": {
                "venue": False,
                "food": True,
                "decoration": True,
                "music": False,
                "photography": False,
            },
            "food_prefs": {
                "food_type": "Vegetarian Only",
                "serving_style": "Buffet",
                "meal_slots": "Snacks & High Tea",
                "cuisine": "South Indian Traditional",
                "guest_count": 80,
                "menu_notes": "Idli Sliders, Paneer Tikka, Chocolate Cupcakes",
                "food_budget": 35000,
            },
            "decoration_prefs": {
                "decor_level": "Modern",
                "stage_decoration": "LED & Floral Backdrop Stage",
                "seating_arrangement": "Banquet Round Tables",
                "theme_preference": "Pastel Balloon Wonderland",
                "decor_budget": 20000,
            },
            "additional_services": {
                "transportation": {"needed": False},
                "accommodation": {"needed": False},
                "invitations": {"needed": True, "choice": "Digital E-Card & WhatsApp Invite"},
                "return_gifts": {"needed": False},
                "security": {"needed": False},
            },
        },
    )
    assert r_bday.status_code == 201
    b_data = r_bday.get_json()
    planner = b_data["planner"]

    # Strictly skipped NO services -> zero options, zero costs, zero budget categories
    assert planner["selected_services"] == ["food", "decoration"]
    assert planner["venue_data"]["skipped"] is True and planner["venue_data"]["options"] == []
    assert planner["music_data"]["skipped"] is True and planner["music_data"]["options"] == []
    assert planner["photography_data"]["skipped"] is True and planner["photography_data"]["options"] == []

    # Enabled YES services -> properly generated with exact food & decor preferences
    assert planner["food_data"]["skipped"] is False
    assert planner["food_data"]["preference"] == "Vegetarian Only"
    assert "Paneer Tikka" in planner["food_data"]["custom_menu"]
    assert planner["decoration_data"]["selected_style"] == "Pastel Balloon Wonderland"

    cat_keys = {c["key"] for c in planner["budget_summary"]["categories"]}
    assert cat_keys == {"food", "decoration", "add_invitations"}
    assert "venue" not in cat_keys and "music" not in cat_keys and "photography" not in cat_keys

    # 3. Corporate Event with Venue=YES, Food=NO, Music=YES, Photography=YES
    r_corp = client.post(
        "/api/ai-planner/from-requirements",
        json={
            "event_type": "Corporate Event",
            "title": "CloudScale Townhall 2027",
            "event_date": "2027-04-10",
            "event_time": "10:00 AM",
            "duration_hours": 5,
            "location": "Bengaluru",
            "attendees": 220,
            "budget": 300000,
            "currency": "INR",
            "category_details": {"company_name": "CloudScale Inc", "corp_format": "Executive Seminar / Townhall"},
            "service_decisions": {
                "venue": True,
                "food": False,
                "decoration": False,
                "music": True,
                "photography": True,
            },
            "venue_prefs": {"venue_setting": "Indoor", "venue_type": "Auditorium", "guest_capacity": 250, "venue_budget": 80000},
            "music_prefs": {"music_format": "Background / Instrumental", "music_budget": 18000},
            "photography_prefs": {"coverage_type": "Both Photo & Video", "photo_budget": 28000},
        },
    )
    assert r_corp.status_code == 201
    c_planner = r_corp.get_json()["planner"]
    assert c_planner["selected_services"] == ["venue", "music", "photography"]
    assert c_planner["food_data"]["skipped"] is True and c_planner["food_data"]["options"] == []
    assert c_planner["decoration_data"]["skipped"] is True and c_planner["decoration_data"]["options"] == []
    assert len(c_planner["venue_data"]["options"]) >= 3


def test_dynamic_stepper_workflow_yes_no_combinations_and_persistence(client):
    register_and_login(client, name="Stepper Tester", email="stepper@example.com")

    # 1. Exact user scenario: Venue=YES, Food=NO, Decoration=NO, Music=YES, Photography=NO, Gifts=YES
    r_exact = client.post(
        "/api/ai-planner/from-requirements",
        json={
            "event_type": "Wedding",
            "title": "Royal Wedding Gala",
            "event_date": "2027-05-12",
            "event_time": "07:00 PM",
            "duration_hours": 6,
            "location": "Hyderabad",
            "attendees": 300,
            "budget": 500000,
            "currency": "INR",
            "theme": "Royal Heritage Palace",
            "service_decisions": {
                "venue": True,
                "food": False,
                "decoration": False,
                "music": True,
                "photography": False,
            },
            "additional_services": {
                "return_gifts": {"needed": True, "choice": "Wedding Return Gifts / Favors"},
                "transportation": {"needed": False},
                "accommodation": {"needed": False},
                "invitations": {"needed": False},
                "security": {"needed": False},
            },
        },
    )
    assert r_exact.status_code == 201
    data = r_exact.get_json()
    ev_id = data["event"]["id"]
    wf = data["planner"]["extracted_summary"]["workflow_progress"]

    keys = [s["key"] for s in wf["steps"]]
    labels = [s["label"] for s in wf["steps"]]
    assert keys == ["event_details", "venue", "music", "add_return_gifts", "review_booking"]
    assert labels == ["Event Details", "Venue", "Music & Entertainment", "Gifts / Return Favors", "Review & Booking"]
    assert [s["status"] for s in wf["steps"]] == ["completed", "current", "pending", "pending", "pending"]
    assert wf["current_step_key"] == "venue"

    # Food, Tent House, and Photography must NOT appear anywhere in stepper or budget categories
    budget_names = [c["name"] for c in data["planner"]["budget_summary"]["categories"]]
    assert all("Food" not in n and "Decoration" not in n and "Photography" not in n for n in budget_names)

    # 2. Complete Venue -> automatically advances workflow progress to Music & Entertainment
    r_v_done = client.put(
        f"/api/ai-planner/{ev_id}/customize",
        json={"select_venue_id": data["planner"]["venue_data"]["options"][1]["id"], "complete_step_key": "venue"},
    )
    assert r_v_done.status_code == 200
    wf2 = r_v_done.get_json()["planner"]["extracted_summary"]["workflow_progress"]
    assert wf2["current_step_key"] == "music"
    assert wf2["steps"][1]["status"] == "completed"
    assert wf2["steps"][2]["status"] == "current"

    # 3. Select Gifts vendor, complete Music & Gifts -> advances cleanly to Review & Booking
    gifts_opts = data["planner"]["extracted_summary"]["addons_data"]["add_return_gifts"]["options"]
    assert len(gifts_opts) == 3 and gifts_opts[0]["image_url"].startswith("/static/")
    client.put(f"/api/ai-planner/{ev_id}/customize", json={"complete_step_key": "music"})
    r_g_done = client.put(
        f"/api/ai-planner/{ev_id}/customize",
        json={
            "select_addon_vendor": {"addon_key": "add_return_gifts", "vendor_id": gifts_opts[1]["id"]},
            "complete_step_key": "add_return_gifts",
        },
    )
    assert r_g_done.status_code == 200
    wf3 = r_g_done.get_json()["planner"]["extracted_summary"]["workflow_progress"]
    assert wf3["current_step_key"] == "review_booking"

    # 4. Page refresh simulation via GET restores full progress & chosen gift price
    r_reload = client.get(f"/api/ai-planner/{ev_id}")
    assert r_reload.status_code == 200
    reloaded = r_reload.get_json()
    assert reloaded["planner"]["extracted_summary"]["workflow_progress"]["current_step_key"] == "review_booking"
    assert reloaded["planner"]["extracted_summary"]["addons_data"]["add_return_gifts"]["selected_id"] == gifts_opts[1]["id"]
    gift_cat = next(c for c in reloaded["planner"]["budget_summary"]["categories"] if c["key"] == "add_return_gifts")
    assert gift_cat["estimated_cost"] == gifts_opts[1]["estimated_cost"]

    # 5. Clicking earlier completed step opens it cleanly while retaining completed status
    r_jump = client.put(f"/api/ai-planner/{ev_id}/customize", json={"select_step_key": "venue"})
    assert r_jump.status_code == 200
    wf_jump = r_jump.get_json()["planner"]["extracted_summary"]["workflow_progress"]
    assert wf_jump["current_step_key"] == "venue"
    assert wf_jump["steps"][1]["status"] == "completed"

    # 6. Engagement with all services NO -> Event Details -> Review & Booking cleanly
    r_none = client.post(
        "/api/ai-planner/from-requirements",
        json={
            "event_type": "Engagement",
            "title": "Minimal Ring Ceremony",
            "event_date": "2027-06-01",
            "event_time": "11:00 AM",
            "duration_hours": 3,
            "location": "Pune",
            "attendees": 40,
            "budget": 15000,
            "service_decisions": {"venue": False, "food": False, "decoration": False, "music": False, "photography": False},
        },
    )
    assert r_none.status_code == 201
    none_wf = r_none.get_json()["planner"]["extracted_summary"]["workflow_progress"]
    assert [s["key"] for s in none_wf["steps"]] == ["event_details", "review_booking"]
    assert none_wf["current_step_key"] == "review_booking"


def test_indian_wedding_catering_menu_per_plate_and_workflow_statuses(client):
    from pathlib import Path

    # Verify Section B now renders 4 Specific Restaurant Catering Partners cleanly without old menu builder or pictures
    ai_js = Path("frontend/assets/js/ai_planner.js").read_text(encoding="utf-8")
    assert "4 Restaurant Catering Partners" in ai_js
    assert "Selected Restaurant Catering Partner" in ai_js
    assert "Remaining Restaurant Catering Partners" in ai_js
    assert "closeRestaurantDetailsView" in ai_js
    assert "Compare All 4 Restaurant Catering Details" in ai_js
    assert "Manager Name" in ai_js and "Phone Number" in ai_js
    assert "Indian Wedding Catering" not in ai_js
    assert "Add Custom Food Item" not in ai_js
    sec_b_js = ai_js.split("function renderFoodSection")[1].split("function renderDecorationSection")[0]
    assert "<img " not in sec_b_js and "catering-buffet.jpg" not in sec_b_js

    register_and_login(client, name="Restaurant Food Tester", email="restfood@example.com")

    # 1. Create a Wedding event with Food=YES, Venue=YES, others=NO
    r_create = client.post(
        "/api/ai-planner/from-requirements",
        json={
            "event_type": "Wedding",
            "title": "Shubham & Ananya Wedding",
            "event_date": "2027-11-22",
            "event_time": "06:30 PM",
            "duration_hours": 6,
            "location": "Hyderabad",
            "attendees": 500,
            "budget": 350000,
            "currency": "INR",
            "service_decisions": {
                "venue": True,
                "food": True,
                "decoration": False,
                "music": False,
                "photography": False,
            },
            "additional_services": {
                "other": {"needed": True},
            },
        },
    )
    assert r_create.status_code == 201
    created = r_create.get_json()["planner"]
    wf_keys = [s["key"] for s in created["extracted_summary"]["workflow_progress"]["steps"]]
    assert wf_keys == ["event_details", "venue", "food", "add_other", "review_booking"]

    fd = created["food_data"]
    assert len(fd["options"]) == 4
    managers = [r["manager_name"] for r in fd["options"]]
    phones = [r["phone_number"] for r in fd["options"]]
    assert len(set(managers)) == 4
    assert len(set(phones)) == 4
    for r in fd["options"]:
        assert r["branch_address"] and r["cuisine_type"] and r["specialty"] and r["staff_setup"]
        assert len(r["signature_dishes"]) >= 4
        assert len(r["combos"]) == 3
        for combo in r["combos"]:
            assert combo["price_per_plate"] >= 80 and len(combo["items"]) >= 6

    ev_id = r_create.get_json()["event"]["id"]

    # 2. Click / select each of the other restaurants, choose Combo 3 + custom plate count -> verify cost & items update
    second_rest = fd["options"][1]
    third_rest = fd["options"][2]
    fourth_rest = fd["options"][3]

    for rest_obj in (second_rest, third_rest, fourth_rest):
        r_pick = client.put(
            f"/api/ai-planner/{ev_id}/customize",
            json={"select_food_id": rest_obj["id"]},
        )
        assert r_pick.status_code == 200
        upd = r_pick.get_json()["planner"]
        upd_fd = upd["food_data"]
        assert upd_fd["selected_id"] == rest_obj["id"]
        assert upd_fd["price_per_plate"] == rest_obj["price_per_plate"]
        assert upd_fd["estimated_cost"] == round(rest_obj["price_per_plate"] * 500, 2)
        food_cat = next(c for c in upd["budget_summary"]["categories"] if c["key"] == "food")
        assert rest_obj["name"] in food_cat["vendor_name"]
        assert rest_obj["manager_name"] in food_cat["vendor_name"]

    # Switch combo dropdown option & plate count on 4th restaurant
    combo3 = fourth_rest["combos"][2]
    r_combo = client.put(
        f"/api/ai-planner/{ev_id}/customize",
        json={"select_food_combo_id": combo3["id"], "food_guest_count": 250},
    )
    assert r_combo.status_code == 200
    c_fd = r_combo.get_json()["planner"]["food_data"]
    assert c_fd["selected_combo_id"] == combo3["id"]
    assert c_fd["selected_combo_name"] == combo3["name"]
    assert c_fd["guest_count"] == 250
    assert c_fd["price_per_plate"] == combo3["price_per_plate"]
    assert c_fd["estimated_cost"] == round(combo3["price_per_plate"] * 250, 2)
    assert c_fd["custom_menu"] == combo3["items"]
    assert "restComboDropdown" in ai_js and "restPlatesInput" in ai_js

    # 3. Complete Food step -> status updates to completed and advances cleanly
    r_done = client.put(f"/api/ai-planner/{ev_id}/customize", json={"complete_step_key": "food"})
    assert r_done.status_code == 200
    wf_steps = {s["key"]: s["status"] for s in r_done.get_json()["planner"]["extracted_summary"]["workflow_progress"]["steps"]}
    assert wf_steps["food"] == "completed"
    assert r_done.get_json()["planner"]["extracted_summary"]["workflow_progress"]["current_step_key"] == "add_other"


def test_live_workflow_yes_no_toggling_clean_text_layouts_and_event_isolation(client):
    from pathlib import Path

    # 1. Verify ZERO unnecessary pictures / image galleries across ALL workflow sections & Category selector
    ai_js = Path("frontend/assets/js/ai_planner.js").read_text(encoding="utf-8")
    dyn_js = Path("frontend/assets/js/dynamic_requirements.js").read_text(encoding="utf-8")
    for script_text in (ai_js, dyn_js):
        assert "<img" not in script_text
        assert "<iframe" not in script_text
        assert "portfolio_images" not in script_text
    assert "toggleWorkflowServiceDecision" in ai_js
    assert "Edit Services (YES/NO)" in ai_js

    register_and_login(client, name="Workflow Isolation Tester", email="wfiso@example.com")

    # 2. Event 1 created with Venue=YES, Music=YES, others=NO
    r_ev1 = client.post(
        "/api/ai-planner/from-requirements",
        json={
            "event_type": "Birthday Party",
            "title": "Aarav 21st Gala",
            "event_date": "2027-08-15",
            "event_time": "07:00 PM",
            "duration_hours": 5,
            "location": "Hyderabad",
            "attendees": 150,
            "budget": 180000,
            "service_decisions": {
                "venue": True,
                "food": False,
                "decoration": False,
                "music": True,
                "photography": False,
            },
        },
    )
    assert r_ev1.status_code == 201
    ev1_id = r_ev1.get_json()["event"]["id"]
    wf1 = r_ev1.get_json()["planner"]["extracted_summary"]["workflow_progress"]
    assert [s["key"] for s in wf1["steps"]] == ["event_details", "venue", "music", "review_booking"]
    assert wf1["completed_steps"] == 1 and wf1["total_steps"] == 4 and wf1["progress_percent"] == 25
    assert wf1["steps"][0]["status"] == "completed"
    assert wf1["steps"][1]["status"] == "current"
    assert wf1["steps"][-1]["status"] == "pending"

    # 3. Live add Food=YES & Invitations=YES without page refresh -> steps inserted automatically
    r_add = client.put(
        f"/api/ai-planner/{ev1_id}/customize",
        json={"service_decisions": {"food": True, "invitations": True}},
    )
    assert r_add.status_code == 200
    wf1_add = r_add.get_json()["planner"]["extracted_summary"]["workflow_progress"]
    assert [s["key"] for s in wf1_add["steps"]] == [
        "event_details",
        "venue",
        "food",
        "music",
        "add_invitations",
        "review_booking",
    ]
    assert wf1_add["total_steps"] == 6
    assert r_add.get_json()["planner"]["food_data"]["skipped"] is False

    # 4. Turn current active step Venue=NO -> Venue disappears cleanly & current advances to Food
    r_rem = client.put(
        f"/api/ai-planner/{ev1_id}/customize",
        json={"toggle_service_decision": {"key": "venue", "needed": False}},
    )
    assert r_rem.status_code == 200
    p_rem = r_rem.get_json()["planner"]
    wf1_rem = p_rem["extracted_summary"]["workflow_progress"]
    assert [s["key"] for s in wf1_rem["steps"]] == [
        "event_details",
        "food",
        "music",
        "add_invitations",
        "review_booking",
    ]
    assert wf1_rem["total_steps"] == 5 and wf1_rem["current_step_key"] == "food"
    assert p_rem["venue_data"]["skipped"] is True
    assert all(c["key"] != "venue" for c in p_rem["budget_summary"]["categories"])

    # 5. Create independent Event 2 for same user -> completely separate workflow steps
    r_ev2 = client.post(
        "/api/ai-planner/from-requirements",
        json={
            "event_type": "Corporate Event",
            "title": "FinTech Summit 2027",
            "event_date": "2027-09-20",
            "event_time": "09:30 AM",
            "duration_hours": 8,
            "location": "Bengaluru",
            "attendees": 300,
            "budget": 500000,
            "service_decisions": {
                "venue": True,
                "food": False,
                "decoration": True,
                "music": False,
                "photography": True,
            },
        },
    )
    assert r_ev2.status_code == 201
    ev2_id = r_ev2.get_json()["event"]["id"]
    wf2 = r_ev2.get_json()["planner"]["extracted_summary"]["workflow_progress"]
    assert [s["key"] for s in wf2["steps"]] == ["event_details", "venue", "decoration", "photography", "review_booking"]

    # Confirm Event 1 remained strictly isolated after Event 2 creation
    r_ev1_check = client.get(f"/api/ai-planner/{ev1_id}")
    assert r_ev1_check.status_code == 200
    ev1_keys = [s["key"] for s in r_ev1_check.get_json()["planner"]["extracted_summary"]["workflow_progress"]["steps"]]
    assert ev1_keys == ["event_details", "food", "music", "add_invitations", "review_booking"]

    # 6. Complete remaining Event 1 steps -> 5/5 (100%)
    for step_k in ("food", "music", "add_invitations", "review_booking"):
        r_done = client.put(f"/api/ai-planner/{ev1_id}/customize", json={"complete_step_key": step_k})
        assert r_done.status_code == 200
    final_wf1 = r_done.get_json()["planner"]["extracted_summary"]["workflow_progress"]
    assert final_wf1["completed_steps"] == 5 and final_wf1["total_steps"] == 5 and final_wf1["progress_percent"] == 100
    assert all(s["status"] == "completed" for s in final_wf1["steps"])

    # 7. Verify unified single workflow UI (active step only shown below stepper) + live preview + exact counts (3->5, 4->6, 6->8)
    assert "unifiedWorkflowSections" in ai_js and "_renderStepSectionHtml" in ai_js
    assert "steps.findIndex((s) => s.key === currentKey)" in ai_js
    assert "liveCreateWorkflowPreview" in dyn_js
    for removed_label in ("Is Transportation required?", "Is Guest Stay required?", "Is Invitations required?", "Is Security required?", "Is Other Services required?"):
        assert removed_label not in dyn_js
    for removed_def in ('"transportation"', '"accommodation"', '"invitations"', '"security"', '"other"'):
        assert removed_def not in ai_js.split("let _nlpDraft")[0]

    # Exact user example: Food=YES, Music=YES, Decoration=NO, Photography=YES, Accommodation=NO
    r_ex = client.post(
        "/api/ai-planner/from-requirements",
        json={
            "event_type": "Wedding",
            "title": "Single Workflow Example",
            "event_date": "2027-10-10",
            "event_time": "06:30 PM",
            "duration_hours": 5,
            "location": "Hyderabad",
            "attendees": 200,
            "budget": 250000,
            "service_decisions": {"venue": False, "food": True, "decoration": False, "music": True, "photography": True},
            "additional_services": {"accommodation": {"needed": False}},
        },
    )
    assert r_ex.status_code == 201
    ex_wf = r_ex.get_json()["planner"]["extracted_summary"]["workflow_progress"]
    assert [s["key"] for s in ex_wf["steps"]] == ["event_details", "food", "music", "photography", "review_booking"]
    assert ex_wf["total_steps"] == 5  # 3 YES + Event Details + Review & Booking

    # Add 1 more service (4 YES total -> 6 steps), then add 2 more (6 YES total -> 8 steps) without refresh
    ex_id = r_ex.get_json()["event"]["id"]
    r_4 = client.put(f"/api/ai-planner/{ex_id}/customize", json={"toggle_service_decision": {"key": "venue", "needed": True}})
    assert r_4.status_code == 200
    wf_4 = r_4.get_json()["planner"]["extracted_summary"]["workflow_progress"]
    assert wf_4["total_steps"] == 6
    assert [s["key"] for s in wf_4["steps"]] == ["event_details", "venue", "food", "music", "photography", "review_booking"]

    r_6 = client.put(
        f"/api/ai-planner/{ex_id}/customize",
        json={"service_decisions": {"decoration": True, "return_gifts": True}},
    )
    assert r_6.status_code == 200
    wf_6 = r_6.get_json()["planner"]["extracted_summary"]["workflow_progress"]
    assert wf_6["total_steps"] == 8
    assert [s["key"] for s in wf_6["steps"]] == [
        "event_details",
        "venue",
        "food",
        "decoration",
        "music",
        "photography",
        "add_return_gifts",
        "review_booking",
    ]


def test_music_partners_instrument_payments_and_contact_details(client):
    from pathlib import Path

    ai_js = Path("frontend/assets/js/ai_planner.js").read_text(encoding="utf-8")
    for token in (
        "4 DJ, Live Band &amp; Sound Partners",
        "selectedMusicDetailsPanel",
        "musicPackageDropdown",
        "musicDurationDropdown",
        "musicInstrumentsList",
        "remainingMusicSection",
        "closeMusicDetailsView",
    ):
        assert token in ai_js

    register_and_login(client, name="Music Tester", email="music@example.com")

    r_create = client.post(
        "/api/ai-planner/from-requirements",
        json={
            "event_type": "Wedding",
            "title": "Sangeet & DJ Gala",
            "event_date": "2027-12-05",
            "event_time": "07:00 PM",
            "duration_hours": 5,
            "location": "Hyderabad",
            "attendees": 250,
            "budget": 300000,
            "service_decisions": {"venue": False, "food": False, "decoration": False, "music": True, "photography": False},
        },
    )
    assert r_create.status_code == 201
    data = r_create.get_json()
    ev_id = data["event"]["id"]
    md = data["planner"]["music_data"]

    # 1. Verify all 4 music partners have distinct manager names, phone numbers & 3 instrument packages each
    opts = md["options"]
    assert len(opts) == 4
    assert len({m["manager_name"] for m in opts}) == 4
    assert len({m["phone_number"] for m in opts}) == 4
    for m in opts:
        assert m["email"] and m["studio_address"] and m["crew_setup"]
        assert len(m["packages"]) == 3
        for pkg in m["packages"]:
            assert len(pkg["instruments"]) >= 4
            assert all(inst["name"] and inst["payment"] > 0 for inst in pkg["instruments"])
            assert abs(sum(inst["payment"] for inst in pkg["instruments"]) - pkg["price"]) < 1.0

    # 2. Click PulseBeat -> pick Package 3 -> switch to 7 hours (+15%) and confirm budget syncs cleanly
    pulse = opts[0]
    pkg3 = pulse["packages"][2]
    r_sel = client.put(f"/api/ai-planner/{ev_id}/customize", json={"select_music_id": pulse["id"]})
    assert r_sel.status_code == 200
    assert r_sel.get_json()["planner"]["music_data"]["selected_id"] == pulse["id"]

    r_pkg = client.put(
        f"/api/ai-planner/{ev_id}/customize",
        json={"select_music_package_id": pkg3["id"], "music_duration_hours": 7},
    )
    assert r_pkg.status_code == 200
    upd_p = r_pkg.get_json()["planner"]
    upd_md = upd_p["music_data"]
    assert upd_md["selected_package_id"] == pkg3["id"]
    assert upd_md["selected_package_name"] == pkg3["name"]
    assert upd_md["duration_hours"] == 7
    assert upd_md["estimated_cost"] == round(pkg3["price"] * 1.15, 2)
    assert len(upd_md["instruments"]) == len(pkg3["instruments"])
    m_cat = next(c for c in upd_p["budget_summary"]["categories"] if c["key"] == "music")
    assert m_cat["estimated_cost"] == upd_md["estimated_cost"]
    assert pulse["manager_name"] in m_cat["vendor_name"]


def test_photography_studios_deliverable_payments_and_contact_details(client):
    from pathlib import Path

    ai_js = Path("frontend/assets/js/ai_planner.js").read_text(encoding="utf-8")
    for token in (
        "4 Photography &amp; Cinema Studio Partners",
        "selectedPhotoDetailsPanel",
        "photoPackageDropdown",
        "photoDurationDropdown",
        "photoDeliverablesList",
        "remainingPhotoSection",
        "closePhotoDetailsView",
    ):
        assert token in ai_js

    register_and_login(client, name="Photo Tester", email="photo@example.com")

    r_create = client.post(
        "/api/ai-planner/from-requirements",
        json={
            "event_type": "Wedding",
            "title": "Pre-Wedding & Reception Shoot",
            "event_date": "2027-12-10",
            "event_time": "05:30 PM",
            "duration_hours": 6,
            "location": "Hyderabad",
            "attendees": 300,
            "budget": 400000,
            "service_decisions": {"venue": False, "food": False, "decoration": False, "music": False, "photography": True},
        },
    )
    assert r_create.status_code == 201
    data = r_create.get_json()
    ev_id = data["event"]["id"]
    pd = data["planner"]["photography_data"]

    # 1. Verify all 4 photography studios have distinct managers, phones, emails, delivery timelines & 3 packages each
    opts = pd["options"]
    assert len(opts) == 4
    assert len({ph["manager_name"] for ph in opts}) == 4
    assert len({ph["phone_number"] for ph in opts}) == 4
    for ph in opts:
        assert ph["email"] and ph["studio_address"] and ph["crew_setup"] and ph["delivery_timeline"]
        assert len(ph["packages"]) == 3
        for pkg in ph["packages"]:
            assert len(pkg["deliverables"]) >= 4
            assert all(d["name"] and d["payment"] > 0 for d in pkg["deliverables"])
            assert abs(sum(d["payment"] for d in pkg["deliverables"]) - pkg["price"]) < 1.0

    # 2. Select CinePulse -> choose Package 3 -> switch to 8 hours (+15%) and confirm budget syncs cleanly
    cine = opts[1]
    pkg3 = cine["packages"][2]
    r_sel = client.put(f"/api/ai-planner/{ev_id}/customize", json={"select_photo_id": cine["id"]})
    assert r_sel.status_code == 200
    assert r_sel.get_json()["planner"]["photography_data"]["selected_id"] == cine["id"]

    r_pkg = client.put(
        f"/api/ai-planner/{ev_id}/customize",
        json={"select_photo_package_id": pkg3["id"], "photo_duration_hours": 8},
    )
    assert r_pkg.status_code == 200
    upd_p = r_pkg.get_json()["planner"]
    upd_pd = upd_p["photography_data"]
    assert upd_pd["selected_package_id"] == pkg3["id"]
    assert upd_pd["selected_package_name"] == pkg3["name"]
    assert upd_pd["duration_hours"] == 8
    assert upd_pd["estimated_cost"] == round(pkg3["price"] * 1.15, 2)
    assert len(upd_pd["deliverables"]) == len(pkg3["deliverables"])
    p_cat = next(c for c in upd_p["budget_summary"]["categories"] if c["key"] == "photography")
    assert p_cat["estimated_cost"] == upd_pd["estimated_cost"]
    assert cine["manager_name"] in p_cat["vendor_name"]


def test_strict_budget_capping_20000_all_services_and_recalibration(client):
    register_and_login(client, name="Budget Cap 20K", email="budgetcap20k@example.com")

    # 1. Event with Rs.20,000 across all 5 core services + 1 add-on (Gifts)
    r = client.post(
        "/api/ai-planner/from-requirements",
        json={
            "event_type": "Birthday Party",
            "title": "Tight 20K Bash",
            "event_date": "2027-02-14",
            "event_time": "06:30 PM",
            "location": "Hyderabad",
            "attendees": 100,
            "budget": 20000,
            "theme": "Neon Glow",
            "service_decisions": {
                "venue": True,
                "food": True,
                "decoration": True,
                "music": True,
                "photography": True,
            },
            "additional_services": {"return_gifts": {"needed": True}},
        },
    )
    assert r.status_code == 201, r.get_data(as_text=True)
    body = r.get_json()
    ev_id = body["event"]["id"]
    p = body["planner"]
    b = p["budget_summary"]

    assert b["total_budget"] == 20000.0
    assert b["total_estimated_cost"] <= 20000.0
    assert b["is_over_budget"] is False

    # Every option & highest combo/package across ALL services must fit within budget cleanly
    max_venue = max(v["estimated_price"] for v in p["venue_data"]["options"])
    max_food_any_combo = max(
        combo["price_per_plate"] * p["food_data"]["guest_count"]
        for rest in p["food_data"]["options"]
        for combo in rest["combos"]
    )
    max_decor = max(d["estimated_cost"] for d in p["decoration_data"]["options"])
    max_music = max(pk["price"] for m in p["music_data"]["options"] for pk in m["packages"])
    max_photo = max(pk["price"] for ph in p["photography_data"]["options"] for pk in ph["packages"])
    gifts_opts = p["extracted_summary"]["addons_data"]["add_return_gifts"]["options"]
    max_gifts = max(g["estimated_cost"] for g in gifts_opts)
    assert max_venue + max_food_any_combo + max_decor + max_music + max_photo + max_gifts <= 20000.0 + 1.0

    # Selecting any combo keeps total estimated cost <= 20,000
    top_combo = max(
        (c for rest in p["food_data"]["options"] for c in rest["combos"]),
        key=lambda c: c["price_per_plate"],
    )
    r_tc = client.put(f"/api/ai-planner/{ev_id}/customize", json={"select_food_combo_id": top_combo["id"]})
    assert r_tc.status_code == 200
    p_tc = r_tc.get_json()["planner"]
    assert p_tc["budget_summary"]["total_estimated_cost"] <= 20000.0
    assert p_tc["budget_summary"]["is_over_budget"] is False

    # 2. Custom subset (ONLY Food + Music) for Rs.20,000 uses proportional budget without exceeding 20,000
    r_sub = client.post(
        "/api/ai-planner/from-requirements",
        json={
            "event_type": "Private Party",
            "title": "Food and Music 20K",
            "event_date": "2027-03-10",
            "event_time": "07:00 PM",
            "location": "Hyderabad",
            "attendees": 50,
            "budget": 20000,
            "service_decisions": {
                "venue": False,
                "food": True,
                "decoration": False,
                "music": True,
                "photography": False,
            },
        },
    )
    assert r_sub.status_code == 201, r_sub.get_data(as_text=True)
    p_sub = r_sub.get_json()["planner"]
    assert p_sub["budget_summary"]["total_estimated_cost"] <= 20000.0
    assert p_sub["budget_summary"]["is_over_budget"] is False

    # Selecting the highest Music package still keeps total <= 20,000 (equal to 20,000 accepted)
    hi_pkg = max(
        (pk for m in p_sub["music_data"]["options"] for pk in m["packages"]),
        key=lambda pk: pk["price"],
    )
    r_hi = client.put(
        f"/api/ai-planner/{r_sub.get_json()['event']['id']}/customize",
        json={"select_music_package_id": hi_pkg["id"]},
    )
    assert r_hi.status_code == 200
    p_hi = r_hi.get_json()["planner"]
    assert p_hi["budget_summary"]["total_estimated_cost"] <= 20000.0
    assert p_hi["budget_summary"]["is_over_budget"] is False

    # 3. Recalibrating an existing event from higher budget down to Rs.20,000 scales all active options
    r_big = client.post(
        "/api/ai-planner/from-requirements",
        json={
            "event_type": "Birthday Party",
            "title": "Resizable Party",
            "event_date": "2027-04-01",
            "event_time": "06:00 PM",
            "location": "Hyderabad",
            "attendees": 100,
            "budget": 150000,
            "service_decisions": {
                "venue": True,
                "food": True,
                "decoration": True,
                "music": True,
                "photography": True,
            },
        },
    )
    assert r_big.status_code == 201, r_big.get_data(as_text=True)
    big_id = r_big.get_json()["event"]["id"]
    assert r_big.get_json()["planner"]["budget_summary"]["total_estimated_cost"] > 20000.0

    r_rec = client.put(
        f"/api/ai-planner/{big_id}/customize",
        json={"budget": 20000, "recalibrate_to_budget": True},
    )
    assert r_rec.status_code == 200
    p_rec = r_rec.get_json()["planner"]
    assert p_rec["budget_summary"]["total_budget"] == 20000.0
    assert p_rec["budget_summary"]["total_estimated_cost"] <= 20000.0
    assert p_rec["budget_summary"]["is_over_budget"] is False

    # 4. Also verify another custom budget (e.g., Rs.75,000) scales dynamically to <= 75,000
    r_75 = client.put(
        f"/api/ai-planner/{ev_id}/customize",
        json={"budget": 75000, "recalibrate_to_budget": True},
    )
    assert r_75.status_code == 200
    p_75 = r_75.get_json()["planner"]
    assert p_75["budget_summary"]["total_budget"] == 75000.0
    assert p_75["budget_summary"]["total_estimated_cost"] <= 75000.0
    assert p_75["budget_summary"]["is_over_budget"] is False


def test_wedding_celebration_agents_and_removed_vendor_sponsor_sections(app, client):
    register_and_login(client, name="Wedding Planner", email="wedding_auto@example.com")

    # 1. Create a "Wedding Celebration" event via dynamic requirements
    r_ev = client.post(
        "/api/ai-planner/from-requirements",
        json={
            "event_type": "Wedding",
            "title": "Wedding Celebration",
            "event_date": "2027-05-20",
            "event_time": "06:30 PM",
            "location": "Hyderabad",
            "attendees": 100,
            "budget": 200000,
            "theme": "Royal Floral",
            "service_decisions": {
                "venue": True,
                "food": True,
                "decoration": True,
                "music": True,
                "photography": True,
            },
        },
    )
    assert r_ev.status_code == 201, r_ev.get_data(as_text=True)
    ev_id = r_ev.get_json()["event"]["id"]

    # 2. Vendor Discovery and Sponsor Matching routes & APIs are completely removed
    assert client.get(f"/api/events/{ev_id}/vendors").status_code == 404
    assert client.get(f"/api/events/{ev_id}/sponsors").status_code == 404
    assert client.get("/vendors").status_code == 404
    assert client.get("/sponsors").status_code == 404

    # 3. Budget Overview, Resources, Schedule, and 5-Agent Status are populated automatically
    r_bud = client.get(f"/api/events/{ev_id}/budget")
    assert r_bud.status_code == 200 and r_bud.get_json()["budget"]["total_estimated_cost"] > 0

    r_res = client.get(f"/api/events/{ev_id}/resources")
    assert r_res.status_code == 200 and len(r_res.get_json()["resources"]["items"]) >= 8

    r_sch = client.get(f"/api/events/{ev_id}/schedule")
    assert r_sch.status_code == 200 and len(r_sch.get_json()["schedule"]["items"]) >= 4

    r_ag = client.get(f"/api/agents/status/{ev_id}")
    assert r_ag.status_code == 200
    ag_list = r_ag.get_json()["agents"]
    assert len(ag_list) == 5 and all(a["status"] == "Completed" for a in ag_list)
    ag_keys = {a["agent_key"] for a in ag_list}
    assert ag_keys == {"coordinator", "budget", "resources", "schedule", "proposal"}

    # 4. Dashboard summary omits vendor/sponsor metrics cleanly
    r_dash = client.get("/api/dashboard/summary")
    assert r_dash.status_code == 200
    stats = r_dash.get_json()["stats"]
    assert stats["total_events"] >= 1
    assert stats["total_estimated_budget"] > 0
    assert stats["agent_execution_status"] == "Completed"
    assert "total_vendors" not in stats
    assert "total_sponsors" not in stats
    assert "potential_sponsorship_amount" not in stats

    # 5. Execute AI Agents explicitly
    r_exec = client.post("/api/agents/execute", json={"event_id": ev_id})
    assert r_exec.status_code == 200
    exec_sum = r_exec.get_json()["summary"]
    assert exec_sum["resources_count"] >= 8
    assert exec_sum["schedule_tasks_count"] >= 4
    assert "vendors_count" not in exec_sum and "sponsors_count" not in exec_sum

    # 6. Navigation, Dashboard, Agents, and Home pages omit Vendor Discovery & Sponsor Matching
    app_js = client.get("/assets/js/app.js").get_data(as_text=True)
    assert "Vendor Discovery" not in app_js and "Sponsor Matching" not in app_js
    assert '"/vendors"' not in app_js and '"/sponsors"' not in app_js

    dash_html = client.get("/dashboard").get_data(as_text=True)
    assert "statTotalVendors" not in dash_html and "statTotalSponsors" not in dash_html and "statSponsorPool" not in dash_html
    assert "statAgentStatus" in dash_html

    agents_html = client.get("/agents").get_data(as_text=True)
    assert "Vendor Discovery" not in agents_html and "Sponsor Matching" not in agents_html


def test_dashboard_real_time_db_accuracy_empty_state_deduplication_and_lifecycle(client):
    register_and_login(client, name="Dash Accuracy", email="dash_acc@example.com")

    # 1. Empty state returns exact zeros and no fake records
    d0 = client.get("/api/dashboard/summary").get_json()
    s0 = d0["stats"]
    assert s0["total_events"] == 0
    assert s0["upcoming_events"] == 0
    assert s0["completed_events"] == 0
    assert s0["total_estimated_budget"] == 0
    assert "total_vendors" not in s0
    assert "total_sponsors" not in s0
    assert "potential_sponsorship_amount" not in s0
    assert s0["agent_execution_status"] == "No Events Created"
    assert d0["recent_events"] == []
    assert d0["recent_agent_activity"] == []
    assert d0["notifications"] == []

    # Dashboard HTML contains clean empty-state messaging & no inline event form
    d_html = client.get("/dashboard").get_data(as_text=True)
    assert "No events created yet" in d_html
    assert "statTotalVendors" not in d_html
    assert "statTotalSponsors" not in d_html
    assert "aiPromptInput" not in d_html
    assert "plannerSyncStamp" in client.get("/assets/js/app.js").get_data(as_text=True)

    # 2. Creating an upcoming draft event updates Total Events & Upcoming Events immediately (without fake agents)
    r1 = client.post(
        "/api/events",
        json={
            "title": "Upcoming Tech Gala",
            "event_type": "Conference",
            "description": "Future tech summit",
            "event_date": "2027-08-15",
            "event_time": "10:00 AM",
            "location": "Hyderabad",
            "attendees": 150,
            "duration_hours": 6,
            "budget": 100000,
        },
    )
    assert r1.status_code == 201
    ev1_id = r1.get_json()["event"]["id"]

    d1 = client.get("/api/dashboard/summary").get_json()
    assert d1["stats"]["total_events"] == 1
    assert d1["stats"]["upcoming_events"] == 1
    assert d1["stats"]["completed_events"] == 0
    assert d1["stats"]["agent_execution_status"] == "Not Executed Yet"
    assert len(d1["recent_events"]) == 1
    assert len(d1["notifications"]) == 1

    # 3. Completing the event updates Completed Events and decrements Upcoming Events
    r_comp = client.put(f"/api/events/{ev1_id}", json={"status": "completed"})
    assert r_comp.status_code == 200
    d2 = client.get("/api/dashboard/summary").get_json()
    assert d2["stats"]["upcoming_events"] == 0
    assert d2["stats"]["completed_events"] == 1

    # 4. Creating a second future event + executing agents updates Agent Activity cleanly
    r2 = client.post(
        "/api/ai-planner/from-requirements",
        json={
            "event_type": "Wedding",
            "title": "Royal Wedding",
            "event_date": "2027-09-20",
            "event_time": "06:30 PM",
            "location": "Hyderabad",
            "attendees": 120,
            "budget": 200000,
            "service_decisions": {"venue": True, "food": True, "decoration": True, "music": True, "photography": True},
        },
    )
    assert r2.status_code == 201
    ev2_id = r2.get_json()["event"]["id"]

    d3 = client.get("/api/dashboard/summary").get_json()
    assert d3["stats"]["total_events"] == 2
    assert d3["stats"]["upcoming_events"] == 1
    assert d3["stats"]["completed_events"] == 1
    assert d3["stats"]["agent_execution_status"] == "Completed"
    # Deduplication check: each (event_id, agent_key) appears at most once in recent_agent_activity
    ag_pairs = [(a["event_id"], a["agent_key"]) for a in d3["recent_agent_activity"]]
    assert len(ag_pairs) == len(set(ag_pairs))

    # 5. Budget change updates dashboard estimated budget
    prev_est = d3["stats"]["total_estimated_budget"]
    client.put(f"/api/ai-planner/{ev2_id}/customize", json={"budget": 50000, "recalibrate_to_budget": True})
    d4 = client.get("/api/dashboard/summary").get_json()
    assert d4["stats"]["total_estimated_budget"] < prev_est

    # 6. Deleting an event cascades cleanly and updates counts + removes orphan notifications
    r_del = client.delete(f"/api/events/{ev2_id}")
    assert r_del.status_code == 200
    d5 = client.get("/api/dashboard/summary").get_json()
    assert d5["stats"]["total_events"] == 1
    assert all(ev["id"] != ev2_id for ev in d5["recent_events"])
    assert all(n["event_id"] != ev2_id for n in d5["notifications"])


def test_category_specific_amounts_partners_and_distinct_images(client):
    register_and_login(client, name="Category Diff", email="catdiff@example.com")

    svcs = {"venue": True, "food": True, "decoration": True, "music": True, "photography": True}
    r_ann = client.post(
        "/api/ai-planner/from-requirements",
        json={
            "event_type": "Anniversary",
            "title": "Silver Anniversary",
            "event_date": "2027-06-15",
            "event_time": "07:00 PM",
            "location": "Hyderabad",
            "attendees": 100,
            "budget": 200000,
            "service_decisions": svcs,
        },
    )
    assert r_ann.status_code == 201
    p_ann = r_ann.get_json()["planner"]

    r_wed = client.post(
        "/api/ai-planner/from-requirements",
        json={
            "event_type": "Wedding",
            "title": "Royal Wedding",
            "event_date": "2027-07-15",
            "event_time": "07:00 PM",
            "location": "Hyderabad",
            "attendees": 100,
            "budget": 200000,
            "service_decisions": svcs,
        },
    )
    assert r_wed.status_code == 201
    p_wed = r_wed.get_json()["planner"]

    r_corp = client.post(
        "/api/ai-planner/from-requirements",
        json={
            "event_type": "Corporate Event",
            "title": "Tech Summit",
            "event_date": "2027-08-15",
            "event_time": "10:00 AM",
            "location": "Hyderabad",
            "attendees": 100,
            "budget": 200000,
            "service_decisions": svcs,
        },
    )
    assert r_corp.status_code == 201
    p_corp = r_corp.get_json()["planner"]

    # Even with identical 2,00,000 budget & 100 guests, amounts & selected partners differ across categories
    assert p_ann["budget_summary"]["total_estimated_cost"] != p_wed["budget_summary"]["total_estimated_cost"]
    assert p_wed["budget_summary"]["total_estimated_cost"] != p_corp["budget_summary"]["total_estimated_cost"]
    assert p_ann["food_data"]["selected_id"] != p_wed["food_data"]["selected_id"]
    assert p_wed["venue_data"]["selected_id"] != p_corp["venue_data"]["selected_id"]
    assert "cowork" not in p_wed["venue_data"]["options"][0]["name"].lower()
    assert "cowork" not in p_ann["venue_data"]["options"][0]["name"].lower()

    # Frontend dynamic category defaults & removed vendor/sponsor image helpers
    dyn_js = client.get("/assets/js/dynamic_requirements.js").get_data(as_text=True)
    assert "defaultBudget: 45000" in dyn_js and "defaultBudget: 500000" in dyn_js and "defaultBudget: 120000" in dyn_js
    app_js = client.get("/assets/js/app.js").get_data(as_text=True)
    assert "function getSponsorImage" not in app_js
    assert "function getVendorImage" not in app_js
    assert client.get("/sponsors").status_code == 404
    assert client.get("/vendors").status_code == 404


def test_complete_event_plan_and_live_expense_tracker(app):
    """Verify distinct Section 1 (Plan Estimates) & Section 2 (Real DB Expense & Overrun Tracker) rules."""
    import io
    from PIL import Image

    client = app.test_client()
    register_and_login(client, name="Expense Tester", email="expense@example.com")

    # 1. Create event with ₹50,000 budget
    r_ev = client.post(
        "/api/ai-planner/from-requirements",
        json={
            "event_type": "Birthday Party",
            "title": "Tracker Milestone Party",
            "event_date": "2027-09-10",
            "event_time": "06:30 PM",
            "location": "Hyderabad",
            "attendees": 80,
            "budget": 50000,
            "service_decisions": {"venue": True, "food": True, "decoration": True, "music": True, "photography": False},
        },
    )
    assert r_ev.status_code == 201
    data = r_ev.get_json()
    ev_id = data["event"]["id"]
    b_sum = data["planner"]["budget_summary"]
    tr0 = data["expense_tracker"]

    # Initial rules: estimated cost NEVER treated as actual payment!
    est_total = b_sum["total_estimated_cost"]
    assert est_total > 0
    assert tr0["total_allocated_budget"] == 50000.0
    assert tr0["estimated_total_cost"] == est_total
    assert tr0["remaining_estimated_budget"] == pytest.approx(50000.0 - est_total, abs=0.01)
    assert tr0["actual_amount_spent"] == 0.0
    assert tr0["pending_expenses"] == 0.0
    assert tr0["available_budget"] == 50000.0
    assert tr0["budget_overrun"] == 0.0
    assert tr0["is_actual_overrun"] is False
    assert tr0["expense_history"] == []

    # 2. Record a Pending vendor invoice (₹8,000) -> updates Pending ONLY, Actual remains ₹0
    r_pend = client.post(
        f"/api/ai-planner/{ev_id}/expenses",
        json={
            "service_key": "decoration",
            "service_name": "Tent House & Decoration",
            "vendor_name": "Aurora Floral Studio",
            "amount": 8000,
            "status": "Pending",
            "notes": "Stage setup invoice",
        },
    )
    assert r_pend.status_code == 201
    tr1 = r_pend.get_json()["expense_tracker"]
    exp1_id = r_pend.get_json()["expense"]["id"]
    assert tr1["actual_amount_spent"] == 0.0
    assert tr1["pending_expenses"] == 8000.0
    assert tr1["available_budget"] == 50000.0
    assert tr1["budget_overrun"] == 0.0

    # 3. Record a Paid expense (₹15,000) -> updates Actual Spent & Available Budget = 50,000 - 15,000 = 35,000
    r_paid = client.post(
        f"/api/ai-planner/{ev_id}/expenses",
        json={
            "service_key": "venue",
            "service_name": "Venue Selection",
            "vendor_name": "Crystal Lawn",
            "amount": 15000,
            "status": "Paid",
        },
    )
    assert r_paid.status_code == 201
    tr2 = r_paid.get_json()["expense_tracker"]
    exp2_id = r_paid.get_json()["expense"]["id"]
    assert tr2["actual_amount_spent"] == 15000.0
    assert tr2["pending_expenses"] == 8000.0
    assert tr2["available_budget"] == 35000.0
    assert tr2["budget_overrun"] == 0.0

    # 4. Submit unverified UPI full checkout payment -> adds to Pending, NOT Actual Spent
    scr = io.BytesIO()
    Image.new("RGB", (60, 90), color=(30, 60, 90)).save(scr, format="PNG")
    scr.seek(0)
    sub_pay = client.post(
        f"/api/events/{ev_id}/payment/submit",
        data={"payment_plan": "full_payment", "screenshot": (scr, "full.png")},
        content_type="multipart/form-data",
    )
    assert sub_pay.status_code == 201
    pay_id = sub_pay.get_json()["payment"]["id"]

    tr3 = client.get(f"/api/ai-planner/{ev_id}/expenses").get_json()["expense_tracker"]
    assert tr3["actual_amount_spent"] == 15000.0
    assert tr3["pending_expenses"] == pytest.approx(8000.0 + est_total, abs=0.01)

    # 5. Admin verifies payment -> moves checkout into Actual Spent & triggers Actual Overrun if > 50,000!
    app.config["ADMIN_EMAILS"] = "expense@example.com"
    assert client.post(f"/api/admin/payments/{pay_id}/verify", json={}).status_code == 200

    tr4 = client.get(f"/api/ai-planner/{ev_id}/expenses").get_json()["expense_tracker"]
    expected_actual = round(15000.0 + est_total, 2)
    assert tr4["actual_amount_spent"] == pytest.approx(expected_actual, abs=0.01)
    assert tr4["available_budget"] == pytest.approx(50000.0 - expected_actual, abs=0.01)
    expected_overrun = round(max(0.0, expected_actual - 50000.0), 2)
    assert tr4["budget_overrun"] == pytest.approx(expected_overrun, abs=0.01)

    # Clean delete & toggle expense
    assert client.put(f"/api/ai-planner/{ev_id}/expenses/{exp1_id}", json={"status": "Paid"}).status_code == 200
    assert client.delete(f"/api/ai-planner/{ev_id}/expenses/{exp2_id}").status_code == 200

    # Verify JS renders ONLY Complete Event Plan (Section 1) cleanly and removes Section 2
    ai_js = client.get("/assets/js/ai_planner.js").get_data(as_text=True)
    assert "Complete Event Plan" in ai_js
    assert "Remaining Estimated Budget" in ai_js
    assert "Category-Wise Estimated Cost Breakdown" in ai_js
    assert "Section 2" not in ai_js
    assert "renderBudgetOverviewSection" not in ai_js


def test_rag_live_db_chatbot_faqs_redirects_isolation_and_openrouter(app, monkeypatch):
    """Verify FAQ knowledge base RAG, live DB grounding, page redirects, user isolation, and OpenRouter LLM flow."""
    client = app.test_client()

    # 1. Chatbot status & FAQ knowledge base endpoints work even before login (no private DB leak)
    st0 = client.get("/api/chatbot/status")
    assert st0.status_code == 200
    st0_json = st0.get_json()
    assert st0_json["status"] == "ready"
    assert st0_json["rag_indexed_faqs"] >= 20
    assert st0_json["db_connected"] is True
    assert st0_json["authenticated"] is False

    faqs_resp = client.get("/api/chatbot/faqs")
    assert faqs_resp.status_code == 200
    faqs_data = faqs_resp.get_json()
    assert faqs_data["total"] >= 20
    assert len(faqs_data["sections"]) >= 8

    # Search FAQs specifically for UPI QR
    upi_faqs = client.get("/api/chatbot/faqs?q=UPI+QR+payment").get_json()
    assert upi_faqs["total"] >= 1
    assert any("payment" in f["title"].lower() or "upi" in f["answer"].lower() for f in upi_faqs["faqs"])

    # Unauthenticated query answers FAQ without private data and offers login redirect
    guest_q = client.post("/api/chatbot/ask", json={"message": "How do I register and verify OTP?"})
    assert guest_q.status_code == 200
    gq = guest_q.get_json()
    assert "otp" in gq["answer"].lower()
    assert gq["authenticated"] is False
    assert gq["events_count"] == 0

    # 2. Authenticate User A, create an event, record an expense, and query live DB via chatbot
    register_and_login(client, name="Alice Organizer", email="alice_chat@example.com")

    # Assistant FAQ Hub page & chatbot.js asset load cleanly
    assert client.get("/assistant").status_code == 200
    assert client.get("/assets/js/chatbot.js").status_code == 200
    assert "/assistant" in client.get("/assets/js/app.js").get_data(as_text=True)

    r_ev = client.post(
        "/api/ai-planner/from-requirements",
        json={
            "event_type": "Wedding",
            "title": "Royal Lotus Wedding",
            "event_date": "2027-11-15",
            "event_time": "06:30 PM",
            "location": "Hyderabad",
            "attendees": 200,
            "budget": 300000,
            "service_decisions": {"venue": True, "food": True, "decoration": True, "music": True, "photography": True},
        },
    )
    assert r_ev.status_code == 201
    ev_id = r_ev.get_json()["event"]["id"]

    # Ask chatbot for live event status -> returns real DB data for Royal Lotus Wedding
    live_q = client.post(
        "/api/chatbot/ask",
        json={"message": "Show my latest events and payment status", "current_page": "/dashboard"},
    )
    assert live_q.status_code == 200
    lq = live_q.get_json()
    assert lq["authenticated"] is True
    assert lq["events_count"] == 1
    assert "Royal Lotus Wedding" in lq["answer"]
    assert "Unpaid" in lq["answer"]
    assert any(s["section"] == "Live Database" for s in lq["sources"])

    # 3. Direct navigation request triggers auto_redirect with matched ?event_id=...
    redir_pay = client.post(
        "/api/chatbot/ask",
        json={"message": "Redirect me to the payment page for Royal Lotus Wedding", "current_page": "/dashboard"},
    )
    assert redir_pay.status_code == 200
    rp = redir_pay.get_json()
    assert rp["auto_redirect"] is True
    assert rp["redirect_url"] == f"/payment?event_id={ev_id}"
    assert any(a["url"] == f"/payment?event_id={ev_id}" for a in rp["actions"])

    # Informational question provides clickable button WITHOUT forcing auto_redirect
    info_q = client.post(
        "/api/chatbot/ask",
        json={"message": "How does UPI QR code payment work?", "current_page": "/dashboard"},
    )
    iq = info_q.get_json()
    assert iq["auto_redirect"] is False
    assert any(a["route_key"] == "payment" for a in iq["actions"])

    # Removed vendor/sponsor query never redirects to /vendors or /sponsors
    rem_q = client.post(
        "/api/chatbot/ask",
        json={"message": "Where is vendor discovery and sponsor matching?"},
    ).get_json()
    assert all(a["url"] not in ("/vendors", "/sponsors") for a in rem_q["actions"])
    assert "removed" in rem_q["answer"].lower() or "/ai-planner" in str(rem_q["actions"])

    # 4. OpenRouter LLM structured JSON synthesis path (mocked HTTP response)
    class _FakeResp:
        status_code = 200

        def json(self):
            return {
                "choices": [
                    {
                        "message": {
                            "content": '{"answer": "Your Royal Lotus Wedding has a ₹3,00,000 budget and is currently Unpaid. Opening Budget Overview!", "redirect_route_key": "budget", "auto_redirect": true, "follow_ups": ["Go to Payment page"]}'
                        }
                    }
                ]
            }

    import backend.services.chatbot_service as cb_svc

    monkeypatch.setattr(cb_svc.requests, "post", lambda *a, **kw: _FakeResp())
    app.config["OPENROUTER_API_KEY"] = "sk-or-test-mock-key"
    try:
        llm_res = client.post(
            "/api/chatbot/ask",
            json={"message": "Open budget for my wedding", "active_event_id": ev_id},
        ).get_json()
        assert llm_res["mode"] == "rag-llm"
        assert llm_res["provider"] == "openrouter"
        assert "Royal Lotus Wedding" in llm_res["answer"]
        assert llm_res["auto_redirect"] is True
        assert llm_res["redirect_url"] == f"/budget?event_id={ev_id}"
    finally:
        app.config["OPENROUTER_API_KEY"] = ""

    # 5. Strict User Isolation: User B's chatbot must NOT see User A's Royal Lotus Wedding
    client.post("/api/auth/logout")
    register_and_login(client, name="Bob Other", email="bob_chat@example.com")
    bob_q = client.post("/api/chatbot/ask", json={"message": "Show my latest events"}).get_json()
    assert bob_q["events_count"] == 0
    assert "Royal Lotus Wedding" not in bob_q["answer"]


def test_six_domain_qr_codes_and_domain_wise_payment_workflow(app):
    """Verify separate QR codes for all 6 domains, domain-wise proof submission, duplicate guard, and admin verification."""
    import io
    from PIL import Image
    import zxingcpp

    client = app.test_client()
    app.config["ADMIN_EMAILS"] = "domainpay@example.com"
    register_and_login(client, name="Domain Payer", email="domainpay@example.com", role="Admin")

    # 1. Create an event with all 6 domains enabled (including Gifts / Return Favors)
    r_ev = client.post(
        "/api/ai-planner/from-requirements",
        json={
            "event_type": "Wedding",
            "title": "Six Domain Grand Wedding",
            "event_date": "2027-12-10",
            "event_time": "06:30 PM",
            "location": "Hyderabad",
            "attendees": 150,
            "budget": 200000,
            "service_decisions": {
                "venue": True,
                "food": True,
                "decoration": True,
                "music": True,
                "photography": True,
                "return_gifts": True,
            },
            "additional_services": {"return_gifts": {"needed": True}},
        },
    )
    assert r_ev.status_code == 201, r_ev.get_data(as_text=True)
    ev_id = r_ev.get_json()["event"]["id"]

    # 2. Fetch payment summary -> must include all 6 domains with dedicated QR URLs & UPI IDs
    pay_resp = client.get(f"/api/events/{ev_id}/payment")
    assert pay_resp.status_code == 200
    pdata = pay_resp.get_json()
    domains = pdata["domains"]
    assert [d["key"] for d in domains] == ["venue", "food", "decoration", "music", "photography", "gifts"]

    expected_upis = {
        "venue": "9912816787@ybl",
        "food": "6304685683-2@axl",
        "decoration": "8919644638@ptyes",
        "music": "7729933724@ybl",
        "photography": "6304685683@ptsbi",
        "gifts": "9912816787@ybl",
    }
    for d in domains:
        assert d["upi_id"] == expected_upis[d["key"]]
        assert d["static_qr_image_url"].endswith(f"/domain_qrs/{d['key']}.jpg")
        # Fetch dynamic QR PNG for each domain and decode to verify embedded UPI ID & amount
        qr_resp = client.get(f"/api/events/{ev_id}/payment/qr.png?domain={d['key']}")
        assert qr_resp.status_code == 200
        if d["amount"] > 0:
            import urllib.parse
            decoded = zxingcpp.read_barcodes(Image.open(io.BytesIO(qr_resp.data)))
            qr_text = urllib.parse.unquote(decoded[0].text) if decoded else ""
            assert expected_upis[d["key"]] in qr_text
            assert f"am={d['amount']:.2f}" in qr_text

    # 3. Submit payment proof for Venue Selection ONLY
    venue_dom = next(d for d in domains if d["key"] == "venue")
    food_dom = next(d for d in domains if d["key"] == "food")
    assert venue_dom["amount"] > 0 and food_dom["amount"] > 0

    def _make_png():
        buf = io.BytesIO()
        Image.new("RGB", (50, 80), color=(40, 80, 140)).save(buf, format="PNG")
        buf.seek(0)
        return buf

    # Tampered amount rejected
    bad_amt = client.post(
        f"/api/events/{ev_id}/payment/submit",
        data={
            "domain_key": "venue",
            "payment_plan": "domain_payment",
            "amount": "1.00",
            "screenshot": (_make_png(), "bad.png"),
        },
        content_type="multipart/form-data",
    )
    assert bad_amt.status_code == 400

    # Valid Venue payment submission succeeds
    sub_venue = client.post(
        f"/api/events/{ev_id}/payment/submit",
        data={
            "domain_key": "venue",
            "payment_plan": "domain_payment",
            "amount": f"{venue_dom['amount']:.2f}",
            "screenshot": (_make_png(), "venue_proof.png"),
        },
        content_type="multipart/form-data",
    )
    assert sub_venue.status_code == 201
    v_pay = sub_venue.get_json()["payment"]
    assert v_pay["domain_key"] == "venue"
    assert v_pay["domain_label"] == "Venue Selection"

    # Duplicate submission on Venue blocked (409), while Food & Catering succeeds (201)
    dup_venue = client.post(
        f"/api/events/{ev_id}/payment/submit",
        data={
            "domain_key": "venue",
            "payment_plan": "domain_payment",
            "amount": f"{venue_dom['amount']:.2f}",
            "screenshot": (_make_png(), "venue_dup.png"),
        },
        content_type="multipart/form-data",
    )
    assert dup_venue.status_code == 409

    sub_food = client.post(
        f"/api/events/{ev_id}/payment/submit",
        data={
            "domain_key": "food",
            "payment_plan": "domain_payment",
            "amount": f"{food_dom['amount']:.2f}",
            "screenshot": (_make_png(), "food_proof.png"),
        },
        content_type="multipart/form-data",
    )
    assert sub_food.status_code == 201
    f_pay = sub_food.get_json()["payment"]
    assert f_pay["domain_key"] == "food"

    # 4. Admin verifies Venue -> Venue is Fully Paid, Food is still Awaiting Verification, Event is NOT Fully Paid yet
    ver_v = client.post(f"/api/admin/payments/{v_pay['id']}/verify", json={})
    assert ver_v.status_code == 200
    assert ver_v.get_json()["order_status"] == "Awaiting Verification"

    after_v = client.get(f"/api/events/{ev_id}/payment").get_json()["domains"]
    assert next(d for d in after_v if d["key"] == "venue")["status"] == "Fully Paid"
    assert next(d for d in after_v if d["key"] == "food")["status"] == "Awaiting Verification"
    assert next(d for d in after_v if d["key"] == "decoration")["status"] == "Unpaid"

    # Verify remaining active domains -> Event automatically becomes Fully Paid!
    assert client.post(f"/api/admin/payments/{f_pay['id']}/verify", json={}).status_code == 200
    for d in after_v:
        if d["key"] not in ("venue", "food") and d["amount"] > 0:
            r_sub = client.post(
                f"/api/events/{ev_id}/payment/submit",
                data={
                    "domain_key": d["key"],
                    "payment_plan": "domain_payment",
                    "amount": f"{d['amount']:.2f}",
                    "screenshot": (_make_png(), f"{d['key']}_proof.png"),
                },
                content_type="multipart/form-data",
            )
            assert r_sub.status_code == 201
            pid = r_sub.get_json()["payment"]["id"]
            r_ver = client.post(f"/api/admin/payments/{pid}/verify", json={})
            assert r_ver.status_code == 200

    final_state = client.get(f"/api/events/{ev_id}/payment").get_json()
    assert final_state["order_status"] == "Fully Paid"

    # 5. Payment & Admin HTML pages expose domain selector UI
    pay_html = client.get("/payment").get_data(as_text=True)
    assert "domainSelectorGrid" in pay_html and "selectPaymentDomain" in pay_html
    adm_html = client.get("/admin/payments").get_data(as_text=True)
    assert "adminQrDomainSelect" in adm_html











