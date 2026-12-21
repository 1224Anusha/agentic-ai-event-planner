# AGENTIC AI EVENT PLANNER

A complete, full-stack **Agentic AI & Generative AI Event Planning Platform** built as a final-year B.Tech Information Technology major project.

The system automates end-to-end event planning through a central **Coordinator Agent** orchestrating specialized AI agents backed by Flask REST APIs, SQLAlchemy ORM (SQLite), ReportLab PDF generation, Chart.js analytics, and a modern responsive UI.

---

## Key Features

- **Multi-Agent AI Architecture (`backend/agents/`):**
  - **Coordinator Agent (`coordinator_agent.py`):** Controls the end-to-end staged workflow (`Event Input → Coordinator → Venue → Budget → Schedule → Final Proposal → Payment → Completed`), cascades `Needs Revision` across downstream dependencies on edits, manages approval/version snapshots, and handles intelligent re-planning.
  - **Venue Selection Agent (`venue_agent.py`):** Evaluates location, attendee capacity, category, budget, and required facilities to shortlist candidate venues for selection, comparison, and rejection.
  - **Budget Agent (`budget_agent.py`):** Calculates deterministic Venue, Catering, Decoration, Equipment & AV, Staff, Transportation, and Contingency totals (`Remaining Budget = Total Budget - Total Estimated Cost`), flags budget overruns, and recommends cost-saving adjustments.
  - **Resource Estimation Agent (`resource_agent.py`):** Calculates quantities for seating, tables, meals, hydration, staff, volunteers, microphones, PA speakers, projectors, lighting, decor kits, and security.
  - **Schedule Agent (`schedule_agent.py`):** Generates editable pre-event preparation milestones and a chronological event-day run-of-show respecting date and duration.
  - **Generative AI Proposal Agent (`proposal_agent.py`):** Synthesizes all approved stage outputs into an executive proposal ready for PDF export and Payment checkout.
- **Configurable AI Service Layer (`backend/services/ai_service.py`):**
  - Supports **Google Gemini** (`GEMINI_API_KEY`) and **OpenAI** (`OPENAI_API_KEY`) structured JSON outputs, with a **deterministic fallback engine** when API keys are not configured (while preserving strict error + retry behavior in staged mode when a configured live API call fails).
- **Automatic Re-Planning & Plan Versioning:**
  - Editing any approved stage or changing requirements cascades `Needs Revision` to dependent stages, re-executes affected agents, preserves historical `PlanVersion` and `ApprovalHistory` snapshots, and supports side-by-side comparison.
- **UPI QR Code Payment, Admin Verification & ReportLab PDF Downloads (`backend/reports/pdf_generator.py`):**
  - Configurable advance booking deposit (`ADVANCE_PAYMENT_PERCENT`, default `25%`), user-supplied exact UPI QR code image display, optional Copy UPI ID, screenshot upload + UTR transaction ID submission (`Awaiting Verification`), Admin verification dashboard (`/admin/payments`) to mark orders `Paid` or `Rejected`, and branded PDFs for **AI Proposal**, **Detailed Budget**, **Resource Report**, **Payment Receipt**, and **Complete Event Report**.
- **Custom RAG + Live Database + OpenRouter LLM Chatbot (`backend/services/chatbot_service.py`, `docs/PROJECT_FAQ_KNOWLEDGE_BASE.md`):**
  - Site-wide floating AI Assistant anchored to the 3D Robot launcher + dedicated **AI Assistant & FAQ Hub** (`/assistant`).
  - Indexes `docs/PROJECT_FAQ_KNOWLEDGE_BASE.md` via BM25 RAG retrieval, grounds answers in the authenticated user's live SQLite database records (events, budgets, expenses, schedules, payments, notifications), synthesizes responses via **OpenRouter LLM** (`OPENROUTER_API_KEY`) with automatic local RAG fallback, and supports smart page redirects (`/payment`, `/budget`, `/ai-planner`, `/reports`, etc.).
- **Authentication & Data Isolation:**
  - Login-first entry, modal login popup preserving selected event category redirects, secure registration/login (`Flask-Login`, Werkzeug password hashing), session protection, and strict per-user data ownership across 17 SQLAlchemy database tables (`WorkflowStage`, `VenueRecommendation`, `ApprovalHistory`, `Payment`, and more).

---

## Project Structure

```text
agentic-ai-event-planner/
├── frontend/                  # HTML5, CSS3, Bootstrap 5, Chart.js, Lucide UI pages
│   ├── index.html             # Authenticated homepage with clickable event categories
│   ├── login.html / register.html / verify_otp.html / forgot_password.html
│   ├── category_*.html        # 6 dedicated category planning pages
│   ├── dashboard.html         # Analytics & KPI overview
│   ├── create_event.html      # Unified staged AI workflow planner
│   ├── my_events.html         # Saved events, edit/re-plan & version comparison
│   ├── agents.html            # Live AI agent monitoring & workflow diagram
│   ├── budget.html            # Budget analytics & charts
│   ├── resources.html         # Resource estimation table & cards
│   ├── schedule.html          # Timeline & calendar grid views
│   ├── proposals.html         # Executive proposal preview & PDF export
│   ├── reports.html           # PDF report generation & download history
│   ├── payment.html           # Post-planning event booking & payment checkout
│   ├── assistant.html         # Full-screen RAG + Live DB AI Assistant & FAQ Hub
│   ├── notifications.html     # In-app notifications
│   ├── profile.html           # Organizer profile, OTP contact updates & audit logs
│   └── assets/{css,js,images}
├── backend/
│   ├── app.py                 # Flask app factory & verified-account route guards
│   ├── config.py              # Env-based configuration & TestConfig
│   ├── extensions.py          # SQLAlchemy, LoginManager, CORS
│   ├── models/                # 19 SQLAlchemy ORM tables (including OtpChallenge & AuthAuditLog)
│   ├── routes/                # REST APIs & protected page routes
│   ├── agents/                # Coordinator + Venue + specialized AI agents
│   ├── services/              # SupabaseAuthService, ConfigService, AIService & Notifications
│   ├── database/              # DB init & demo venue catalog
│   ├── reports/               # ReportLab PDF generator
│   └── utils/                 # E.164 phone, masking, validation & date helpers
├── scripts/setup_credentials.py # Server-side terminal setup wizard for .env secrets
├── supabase/                  # Postgres profiles schema & branded Email OTP HTML template
├── static/assets/images/      # Local event & AI visual assets
├── tests/test_app.py          # End-to-end pytest suite
├── requirements.txt
├── .env.example
└── run.py
```

---

## Setup & Installation

1. **Create and activate a virtual environment (recommended):**
   ```bash
   python -m venv .venv
   # Windows:
   .venv\Scripts\activate
   # Linux/macOS:
   source .venv/bin/activate
   ```

2. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

3. **Configure environment variables (Supabase, SMTP, Twilio, AI, UPI QR):**
   Run the interactive server-side credential wizard (secrets are written ONLY to `.env` locally and never sent to the browser):
   ```bash
   python scripts/setup_credentials.py
   ```
   Or copy `.env.example` to `.env` and populate the variables manually, apply [supabase/schema.sql](file:///D:/majarpro/supabase/schema.sql) in your Supabase SQL Editor, and paste [supabase/email_otp_template.html](file:///D:/majarpro/supabase/email_otp_template.html) into Supabase Auth → Email Templates.
   - Real Email & Mobile OTP registration strictly requires `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, SMTP credentials (`SMTP_*`), and Twilio credentials (`TWILIO_*`).
   - Without `GEMINI_API_KEY` or `OPENAI_API_KEY`, the AI planning engine can use **Deterministic Fallback Mode**.

4. **Run the application:**
   ```bash
   python run.py
   ```
   Open [http://127.0.0.1:5000](http://127.0.0.1:5000) in your browser.

---

## Running Automated Tests

```bash
pytest -v
```
