# Agentic AI Event Planner — Complete Project FAQ & Knowledge Base

This document is the authoritative Knowledge Base and Frequently Asked Questions (FAQ) guide for the **Agentic AI Event Planner** platform. It is indexed directly by the platform's **RAG (Retrieval-Augmented Generation) + Live Database Chatbot** to answer user, organizer, developer, and reviewer doubts accurately with up-to-date project information.

---

## 1. Project Overview & Architecture

### Q1.1: What is the Agentic AI Event Planner?
The **Agentic AI Event Planner** is a full-stack **Agentic AI & Generative AI Event Planning Platform** built with **Flask**, **SQLAlchemy ORM (SQLite)**, **Supabase Auth / OTP verification**, **Chart.js**, **ReportLab PDF generation**, and a **Multi-Agent AI architecture**. It automates end-to-end event planning — from capturing requirements and natural-language prompts to venue recommendations, 5-service customization, budget governance, resource estimation, scheduling, executive proposals, branded PDF downloads, and UPI QR payment verification.

### Q1.2: What is the tech stack used in this project?
- **Backend:** Python, Flask, Flask-SQLAlchemy, Flask-Login, Flask-CORS, SQLite (configurable to PostgreSQL via `DATABASE_URL`).
- **AI & RAG Layer:** OpenRouter LLM (OpenAI-compatible API), Google Gemini (`google-genai`), OpenAI (`openai`), custom BM25/TF-IDF RAG Retriever + Live SQLite Database Grounding, plus a deterministic fallback engine when external API keys are not configured.
- **Authentication & Notifications:** Supabase Auth, Email OTP (SMTP / Gmail), Mobile SMS OTP (Twilio Verify), Werkzeug password hashing, and in-app notifications.
- **Frontend:** HTML5, CSS3 (navy/blue glassmorphic theme), Bootstrap 5, Chart.js 4, Lucide Icons, Three.js / interactive 3D Robot Assistant.
- **Reporting & Payments:** ReportLab PDF engine (`backend/reports/pdf_generator.py`), dynamic UPI QR generation (`qrcode`, `Pillow`, `zxing-cpp`), and Admin screenshot verification workflow.

### Q1.3: Which AI Agents are active in the system?
The platform uses a central **Coordinator Agent** orchestrating specialized agents:
1. **Coordinator Agent (`coordinator_agent.py`):** Decomposes requirements, manages the staged approval workflow, tracks downstream dependencies, and runs versioned re-planning.
2. **Venue Selection Agent (`venue_agent.py`):** Recommends and ranks venues by city, capacity, event type, facilities, and affordability.
3. **Budget Agent (`budget_agent.py`):** Computes category-wise budgets (Venue, Decoration, Catering, Photography, Equipment, Staff, Transportation, Other), ensures estimates stay strictly within the customer's budget, and provides cost-saving tips.
4. **Resource Estimation Agent (`resource_agent.py`):** Calculates operational quantities for chairs, tables, meal portions, water bottles, staff, security, microphones, PA speakers, projectors, lighting, and decor kits.
5. **Schedule Agent (`schedule_agent.py`):** Generates pre-event preparation milestones and a chronological 12-hour AM/PM run-of-show tailored to event date and duration.
6. **Generative AI Proposal Agent (`proposal_agent.py`):** Synthesizes all outputs into an executive proposal with objectives, requirements summary, recommendations, and PDF export.

> **Note:** The legacy **Vendor Discovery** (`/vendors`) and **Sponsor Matching** (`/sponsors`) sections have been completely removed from the platform. Service partner selection is now handled directly inside the **AI Event Planner** (`/ai-planner`) 5-service customization workspace.

### Q1.4: Are Vendor Discovery and Sponsor Matching still part of the project?
No. **Vendor Discovery** (`/vendors`) and **Sponsor Matching** (`/sponsors`) have been completely removed from the navigation, dashboard, AI agents pipeline, PDF reports, and backend APIs. Instead, organizers customize Venue, Food & Catering, Tent House & Decoration, Music & Entertainment, Photography & Video, and Gifts / Return Favors directly inside the **AI Event Planner** (`/ai-planner`).

---

## 2. Authentication, OTP Verification & Account Security

### Q2.1: How do I register and sign in?
1. Visit **Register** (`/register`) and enter your Full Name, Email, optional Mobile Number (`+91...`), and Password.
2. Complete **Email or Mobile OTP Verification** at **Verify OTP** (`/verify-otp`).
3. Once verified, sign in anytime at **Login** (`/login`) using your email/phone and password.

### Q2.2: Why am I redirected to `/verify-otp` when opening pages?
Protected modules (Dashboard, Create Event, AI Planner, Budget, Payment, Reports, etc.) require a verified account (`is_verified = True`). If your account is still `Pending Verification`, the app automatically directs you to `/verify-otp` so you can enter your 6-digit OTP code.

### Q2.3: How do I reset a forgotten password?
Go to **Forgot Password** (`/forgot-password`), enter your registered email address, verify the OTP sent to you, and set a new password.

### Q2.4: How do I update my profile, email, phone number, or view security logs?
Open **Settings / Profile** (`/profile`). You can edit your profile details, verify a new email or phone number via OTP, and inspect your **Authentication Audit Logs**.

### Q2.5: Is user data isolated between different accounts?
Yes. Every event, budget plan, expense, schedule, proposal, report, notification, and payment is strictly scoped to `current_user.id`. One organizer can never view, modify, or delete another user's events. The RAG Chatbot also strictly queries only the currently authenticated user's database records.

---

## 3. Dashboard & Live Analytics

### Q3.1: What does the Dashboard (`/dashboard`) display?
The **Dashboard** (`/dashboard`) provides a real-time, database-synced control center featuring:
- **4 KPI Cards:** Total Events Planned, Upcoming Events, Completed Events, and Total Estimated Budget.
- **Analytics Charts:** Allocated vs. Estimated Budget by Event (Bar Chart) and Event Category Distribution (Doughnut Chart).
- **Recent Event Plans:** Cards showing event date, venue/location, guest count, completion status, payment status pill (`Unpaid`, `Awaiting Verification`, `Fully Paid`, `Payment Rejected`), progress bar, quick **Pay Full Amount / Receipt** button, and **Open Plan →** link.
- **AI Agent Activity Status:** Live execution logs from the database with timestamps and latency in milliseconds.
- **Latest Notifications:** Real-time alerts for event creation, agent completion, PDF generation, and payment verification.

### Q3.2: Does the Dashboard auto-refresh without reloading the page?
Yes. The app uses `BroadcastChannel` (`agentic_planner_sync`), `localStorage` sync stamps, window focus listeners, and periodic background polling so changes made in other tabs (such as creating an event, adding expenses, or verifying payments) reflect automatically on `/dashboard`.

---

## 4. Creating Events & Dynamic Requirements Builder

### Q4.1: How do I create a new event?
You can create an event in three ways:
1. **Smart Event Requirements Builder (`/create-event`):** Choose an event category (Birthday Party, Wedding, Engagement, Corporate Event, College Fest, Anniversary, Private Party, Other Events), enter date, 12-hour AM/PM start time, location, guests, and budget (`₹100` to `₹1,00,00,000`), and toggle **YES / NO** for each service you need.
2. **AI Event Planner (`/ai-planner`):** Type a natural-language description of your event (e.g., *"Plan a wedding in Hyderabad for 200 guests on 20 Dec with 5 lakh budget"*). The AI extracts structured fields, asks only for missing details, and launches a customizable plan.
3. **Category-Specific Planners (`/category/...`):** Dedicated forms for College Fests (`/category/college-fests`), Corporate Summits (`/category/corporate-summits`), Weddings (`/category/weddings`), Music Concerts (`/category/music-concerts`), Birthday Galas (`/category/birthday-galas`), and Catering/Decor/Venues (`/category/catering-decor-venues`).

### Q4.2: What budget range is supported?
The platform supports flexible dynamic budgets from **₹100** up to **₹1,00,00,000 (1 Crore INR)** (or equivalent in USD, EUR, GBP). Budgets automatically classify into tiers (Basic, Small, Medium, Premium, Luxury) and scale venue, catering, decor, and resource recommendations so estimated costs never exceed your entered budget.

### Q4.3: How does the Yes/No conditional service selection work?
In `/create-event`, selecting **NO** for a service (such as Music, Photography, or Decoration) completely skips generating recommendations and costs for that service, keeping your event plan focused and allocating 100% of your budget across only the services marked **YES**.

---

## 5. AI Event Planner & 5-Service Customization Studio

### Q5.1: What can I customize in the AI Event Planner (`/ai-planner`)?
The **AI Event Planner** (`/ai-planner`) provides a step-by-step interactive studio covering:
1. **Venue Selection:** Compare venues side-by-side, check capacity, facilities, estimated price, and open Google Maps links.
2. **Food & Catering:** Choose from 4 restaurant catering partners, inspect manager name, phone number, branch location, select combo packages (e.g., Classic, Royal, Grand), and adjust exact plate counts with instant cost recalculation.
3. **Tent House & Decoration:** Pick decoration themes, stage setups, and floral/lighting packages scaled to your budget.
4. **Music & Entertainment:** Select DJ, live band, or acoustic setups with equipment details and package pricing.
5. **Photography & Video:** Choose photography/videography crews, candid/drone/cinema packages, and deliverables.
6. **Optional Add-ons (Gifts / Return Favors):** Add custom favor packages if enabled.
7. **Review, Live Budget & Expense Tracker:** Inspect combined breakdown charts, recalibrate all options to a new budget, manage your execution checklist, and proceed to payment.

### Q5.2: Can I change my budget after generating a plan?
Yes. Both `/ai-planner` (using **Recalibrate to Budget**) and `/budget` (using **Update Budget & Re-plan**) let you enter a revised budget (`₹100 – ₹1,00,00,000`). The system automatically recalculates all allocations, creates a new plan version, and keeps total estimated expenses safely within the updated budget.

---

## 6. Budget Overview, Live Expense Tracker & Re-Planning

### Q6.1: What is the difference between Estimated Budget and Actual Recorded Expenses?
- **Plan Estimates (Budget Plan):** AI-calculated category allocations (Venue, Catering, Decoration, Photography, Equipment, Staff, Transportation, Other) derived from your target budget and selected services.
- **Actual Recorded Expenses (`EventExpense`):** Real-world invoices and payments you log manually in the **Live Expense Tracker** (with status `Paid` or `Pending`, vendor/payee name, amount, and notes) plus verified UPI payments.
- **Strict Separation:** Recording a `Pending` expense increases your Pending Obligations without inflating `Actual Paid`; marking it `Paid` updates `Actual Spent`, `Remaining Balance`, and triggers real-time overrun alerts if actual spending exceeds your target budget.

### Q6.2: How do I check my event budget or add an expense?
- Visit **Budget Overview** (`/budget`) to view KPI cards, category bar/doughnut charts, optimization tips, payment status, and adjust your target budget.
- Visit **AI Event Planner** (`/ai-planner`) → **Budget & Expense Tracker** section to record, edit, or delete real `Paid`/`Pending` expense line items.

### Q6.3: How does Versioned Re-Planning work?
In **My Events** (`/my-events`) or **Budget Overview** (`/budget`), editing an event's budget, guest count, date, duration, or requirements triggers `CoordinatorAgent.replan_event()`. Only impacted agents re-run, the event version increments (`v1 → v2 → v3`), and full historical snapshots are preserved in `PlanVersion` so you can compare versions side-by-side in **AI Proposals** (`/proposals`).

---

## 7. AI Agents, Resources, Schedule, Proposals & PDF Reports

### Q7.1: How do I run or monitor the AI Agents?
Open **AI Agents** (`/agents`), choose your event from the top dropdown, and click **Execute AI Agents**. You can monitor the 5-agent workflow (Coordinator, Budget, Resource Estimation, Schedule, and Proposal), view execution mode (`Live AI` vs. `Fallback`), execution latency in milliseconds, and structured output summaries.

### Q7.2: Where can I view equipment, seating, catering, and staff quantities?
Open **Resource Estimation** (`/resources`) to view categorized quantities for Chairs, Tables, Meal Portions, Water Bottles, Stage/AV Equipment, Lighting, Security Guards, and Coordination Staff.

### Q7.3: How do I view or mark tasks completed in the Event Schedule?
Open **Event Schedule** (`/schedule`) to see both pre-event preparation milestones (T-14 days, T-1 day) and the chronological 12-hour AM/PM event-day timeline. You can toggle tasks between `Pending` and `Completed`, and changes persist immediately to the database.

### Q7.4: Where do I preview the Executive Proposal and download PDF reports?
- Open **AI Proposals** (`/proposals`) to read the synthesized executive proposal, strategic objectives, budget summary, AI recommendations, and version history, or click **Download Proposal PDF**.
- Open **Reports & Downloads** (`/reports`) to generate and download branded ReportLab PDFs:
  - **AI Proposal PDF** (`proposal`)
  - **Detailed Budget PDF** (`budget`) — includes embedded cost chart
  - **Resource Report PDF** (`resources`)
  - **Complete Event Report PDF** (`complete`) — all-in-one master dossier
  - **Official Payment Receipt PDF** (`receipt`) — available after admin verifies your payment as `Fully Paid`

---

## 8. Payments, UPI QR Code & Admin Verification

### Q8.1: How does the Event Payment process work?
1. Complete your event plan (ensure Budget and Proposal are generated — happens automatically when creating an event via `/create-event`, `/ai-planner`, or running `/agents`).
2. Open **Event Payment** (`/payment` or `/payment?event_id=<id>`).
3. You can pay in **two ways**:
   - **100% Full Event Payment:** Pay the complete final event cost in one single UPI QR transaction.
   - **Separate Domain-Wise QR Payments (6 Domains):** Click any domain card or row in the **Final Event Cost Breakdown** — **Venue Selection**, **Food & Catering**, **Tent House & Decoration**, **Music & Entertainment**, **Photography & Videography**, or **Gifts / Return Favors** — to display that domain's dedicated UPI QR code (`/api/events/<id>/payment/qr.png?domain=<key>`) with its own payee UPI ID and exact domain cost pre-filled (plus a toggle to view the original uploaded QR image).
4. Scan the QR code using any UPI app (Google Pay, PhonePe, Paytm, BHIM) and complete the payment.
5. Enter your Billing Name and Billing Email, **upload the mandatory payment screenshot proof** (PNG, JPG, JPEG, or WEBP, max 5 MB), and submit.
6. The selected section immediately updates to **`Awaiting Verification`**, and once verified by Admin updates to **`Fully Paid`**. When all active event domains are verified (or a 100% Full Payment is verified), the entire event order automatically updates to **`Fully Paid`**.

### Q8.2: Why can't I pay for an event yet?
Payments require that event planning has been completed (`BudgetPlan` and `EventPlan` must exist). If you created a draft event via the basic API without running agents, open **AI Agents** (`/agents`) and click **Execute AI Agents** first, then return to `/payment`.

### Q8.3: Can I pay separately for Venue, Food, Decoration, Music, Photography, and Gifts?
Yes! On `/payment`, click any of the **6 domain sections** (**Venue Selection**, **Food & Catering**, **Tent House & Decoration**, **Music & Entertainment**, **Photography & Videography**, or **Gifts / Return Favors**) to open that domain's dedicated UPI QR code and exact payable amount, upload its payment screenshot, and repeat the exact same procedure for the remaining domains. Duplicate payments on the same domain are blocked (`409 Conflict`), and tampered amounts are rejected. Admins can also update any individual domain's QR image from `/admin/payments`.

### Q8.4: How does Admin Payment Verification work (`/admin/payments`)?
Admins (users whose email is listed in `ADMIN_EMAILS` in `.env` or who have `is_admin = True`) get a **Verify Payments** link in the sidebar leading to `/admin/payments`. On that page, admins can:
- Review all submitted payments filtered by status (`Awaiting Verification`, `Fully Paid`, `Rejected`).
- Inspect uploaded payment screenshots and UPI Transaction IDs (UTRs).
- Click **Verify & Mark Fully Paid** — updates the payment and event `order_status` to **`Fully Paid`**, marks the event `completed`, unlocks the **Official Payment Receipt PDF**, and sends a confirmation notification/email to the organizer.
- Click **Reject** with a reason — sets status to **`Payment Rejected`** so the organizer can re-submit valid proof.
- Upload/update the Merchant UPI QR Code image and Merchant UPI ID in **Payment Settings**.

### Q8.5: How do I download my Payment Receipt PDF?
Once an admin verifies your payment as **Fully Paid**, go to **Event Payment** (`/payment?event_id=<id>`) and click **Download Official Receipt PDF** (or generate a `receipt` report via `/api/reports/generate/<event_id>`).

---

## 9. Chatbot, RAG Architecture & Smart Page Redirects

### Q9.1: How does this AI Chatbot work?
This chatbot uses a **Hybrid RAG (Retrieval-Augmented Generation) + Live Database + OpenRouter LLM** pipeline:
1. **FAQ Knowledge Base Retrieval (RAG):** Indexes `docs/PROJECT_FAQ_KNOWLEDGE_BASE.md` into searchable sections and retrieves the top relevant FAQ chunks using BM25 + phrase/synonym scoring.
2. **Live Database Grounding:** On every message, queries the SQLite database in real time for your latest events, budgets, recorded expenses, schedules, resources, payment statuses, reports, and notifications (strictly isolated to your account).
3. **LLM Synthesis (OpenRouter):** Combines retrieved FAQ knowledge + your real-time database snapshot + conversation history and calls the configured OpenRouter LLM to produce accurate, concise, up-to-date answers.
4. **Smart Page Redirects:** Automatically detects when you want to visit a module (like Payment, Budget, Reports, AI Planner, Schedule, Dashboard, or Admin Payments), matches your specific event if mentioned, and provides one-click navigation buttons or smooth auto-redirect.

### Q9.2: What pages can the chatbot redirect me to?
You can ask the chatbot to open or redirect you to any page in the application:
- **Dashboard:** `/dashboard` — Analytics, KPIs, recent events & live sync
- **Create New Event:** `/create-event` — Dynamic conditional event builder
- **My Events:** `/my-events` — Manage, edit, delete, or re-plan saved events
- **AI Event Planner:** `/ai-planner` — 5-service interactive customization studio & expense tracker
- **Budget Overview:** `/budget` — Financial breakdown, charts & budget updates
- **AI Agents:** `/agents` — Multi-agent workflow monitor & pipeline execution
- **Resource Estimation:** `/resources` — Chairs, catering portions, AV, staff & security checklist
- **Event Schedule:** `/schedule` — Timeline, prep milestones & task completion
- **AI Proposals:** `/proposals` — Executive proposal preview & version comparison
- **Reports & Downloads:** `/reports` — Generate & download Proposal, Budget, Resource & Complete PDFs
- **Event Payment:** `/payment` — Dynamic UPI QR payment checkout, proof upload & receipt download
- **Notifications:** `/notifications` — Alerts & activity log
- **Settings / Profile:** `/profile` — Account info, OTP verification & security audit logs
- **Admin Payment Verification:** `/admin/payments` — Verify/reject UPI payments & manage QR settings (Admins only)
- **AI Assistant & FAQ Hub:** `/assistant` — Full-screen RAG chatbot + searchable FAQ documentation
- **Category Planners:** `/category/college-fests`, `/category/corporate-summits`, `/category/weddings`, `/category/music-concerts`, `/category/birthday-galas`, `/category/catering-decor-venues`

---

## 10. Troubleshooting & Common Questions

### Q10.1: What if my event budget shows an overrun?
Check **Budget Overview** (`/budget`) or **AI Event Planner** (`/ai-planner`). Review your logged real expenses in the Expense Tracker, adjust catering combo/plate count or venue tier, or increase your target budget and click **Recalibrate to Budget**.

### Q10.2: Why does an agent show "Deterministic Fallback Mode"?
When `GEMINI_API_KEY` or `OPENAI_API_KEY` is not set (or `AI_PROVIDER=fallback`), the planning agents use the built-in deterministic calculation engine so the application remains 100% functional without crashing. The RAG Chatbot uses `OPENROUTER_API_KEY` independently when configured in `.env`.

### Q10.3: Where are uploaded payment screenshots and generated PDF reports stored?
- Payment screenshots are saved securely in `instance/payment_screenshots/` and served only to the payment owner or an Admin via `/api/payments/<id>/screenshot`.
- Generated PDF reports are saved in `backend/reports/generated/` and downloaded via `/api/reports/<id>/download`.

### Q10.4: How can I update the FAQ knowledge base?
Edit `docs/PROJECT_FAQ_KNOWLEDGE_BASE.md`. The chatbot's RAG engine monitors the file's modification timestamp and automatically re-indexes updated sections on the very next query — no server restart required.
