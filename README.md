# di-sprint-niranjan
Gokula MilkFlow – AI-powered milk delivery and billing management system

## 1. Client Problem

**Gokula Fresh Dairy** (Vijayanagar, Mysuru) delivers fresh milk every morning to households on monthly subscriptions. Before digitization, daily operations relied on manual workflows:

- **180 households** tracked across paper delivery notebooks.
- Customers requested pauses via phone calls or WhatsApp messages, risking missed updates.
- **2 full days spent every month** manually tallying deliveries and computing bills.
- **Approximately 12 bill disputes per month** due to disputed or unverified delivery days.

## 2. Project Solution

**Gokula MilkFlow** is a full-stack web application that digitizes morning delivery tracking, pause/resume management, missed-delivery reporting, owner audit corrections, automated integer-paise monthly billing, and an AI Pause Assistant backed by explicit customer/owner confirmation.

See [PROJECT.md](./PROJECT.md) for the authoritative database schema and business rules.

## 3. Features

### Household Customer
- Phone identifier + PIN login with session-scoped JWT authentication.
- Live status for today and tomorrow (`tomorrow_is_scheduled` / `Paused` / `Not Subscribed`).
- Interactive monthly delivery calendar (`Delivered`, `Paused`, `Not Delivered`, `Unmarked`, `Pending`, `Not Subscribed`) with selected-date inspection and one-click **"I didn't get milk"** complaint reporting.
- Dynamic calendar-month running bill calculated strictly on the backend.
- Manual pause & resume forms with confirmation dialogs and 9 PM `Asia/Kolkata` previous-day cutoff enforcement.
- Cutoff is inclusive at exactly `21:00:00` IST on the previous day; later instants are rejected. AI previews display the backend evaluation time and deadline in IST.
- **Gemini AI Pause Assistant**: parses natural-language pause/resume messages into structured dates, shows a validated preview, asks for clarification on ambiguous dates, and only saves after explicit customer confirmation.

### Delivery Staff
- Mobile-first single-column route view restricted strictly to **today's** active, subscribed, non-paused households.
- Large **Delivered** and **Not Delivered** buttons (requiring a reason + confirmation when not delivered).
- Duplicate-delivery protection (database unique constraint + clean `409 Conflict` handling).
- Separate **Paused Households Excluded Today** section explaining skipped households.

### Dairy Owner
- Executive overview: total active households, today's delivery progress, pending deliveries, tomorrow's total milk requirement, and total monthly billing across all households.
- **Individual Household View**: profile, monthly bill breakdown (`delivered`, `paused`, `not_delivered`, `unmarked`), full day-by-day history, and inline correction access.
- Past unmarked delivery resolution and existing delivery corrections with immutable `delivery_corrections` audit history.
- Messages & complaints inbox with **Open**, **Under Review**, and **Resolved** actions.
- **Optional Pasted-WhatsApp Assistant**: owner selects a household, pastes a WhatsApp message, previews Gemini's extracted dates + backend validation, and confirms before saving (never claims direct WhatsApp integration).

### System Health
- Dedicated `/health` route displaying real-time Frontend, FastAPI Backend, and PostgreSQL (`SELECT 1`) connectivity.

## 4. Client Value & Numbers

### Original Client Baseline (180 Households)
- **180** daily subscribed households.
- **2 full days** spent manually calculating monthly bills.
- **~12 bill disputes** per month.

### Measured Eight-Household November 2026 Demo Results (Rs 56 / Litre)
- **Scheduled volume:** 285 litres
- **Paused volume:** 11 litres (Khan: 5 L across Nov 5–9; Reddy: 6 L across Nov 20–22)
- **Delivered volume:** 274 litres
- **Total November bill:** **Rs 15,344**
- **Khan's paused deliveries excluded:** **Rs 280** (5 L × Rs 56) — Khan's bill: Rs 1,400
- **Reddy's paused deliveries excluded:** **Rs 336** (6 L × Rs 56) — Reddy's bill: Rs 3,024
- **Total amount excluded due to pauses:** **Rs 616**

Daily delivery records provide verifiable bill proof and automatic exclusion of paused and undelivered milk. *(Note: The November figures above are measured results from the seeded 8-household demonstration dataset. Reducing the 2-day billing effort and ~12 monthly disputes across all 180 households is the projected operational benefit once adopted in full production—not a claim that the prototype has already eliminated real-world disputes.)*

## 5. Technology Stack

- **Frontend:** React 18, Vite 6, JavaScript, React Router, Tailwind CSS, Vitest
- **Backend:** Python 3.11+, FastAPI, SQLAlchemy 2.0, Pydantic, `bcrypt`, `PyJWT`, `google-genai`, `pytest`
- **Database:** Supabase PostgreSQL (Session Pooler)
- **AI:** Google Gemini (configured by `GEMINI_MODEL`, via `google-genai` GenerateContent API)

## 6. Architecture

1. **React SPA (Vercel)** communicates over HTTPS REST APIs (`Authorization: Bearer <token>`) with FastAPI. It holds no database credentials, no Gemini keys, and no duplicated billing/pause logic.
2. **FastAPI Backend (Render)** enforces JWT verification, loads user roles strictly from PostgreSQL, enforces RBAC and household isolation, computes integer-paise billing (`(ml * 5600 + 500) // 1000`), validates 9 PM `Asia/Kolkata` cutoffs, and mediates all Gemini calls.
3. **Supabase PostgreSQL** stores all 6 tables with **Row Level Security enabled and zero policies**, blocking Supabase's public Data API while FastAPI connects as owner through the Session Pooler.
4. **Gemini GenerateContent API** acts strictly as a stateless structured-JSON parser inside preview endpoints and never writes to the database directly. It receives no interaction history or database credentials.

## 7. Database Design

1. `households`: subscription details, daily milk quantity (ml), start date, `is_active`.
2. `users`: unique fictional phone identifier, `pin_hash` (`bcrypt`), role (`household` | `staff` | `owner`), constrained `household_id` link.
3. `deliveries`: unique `(household_id, delivery_date)`, stored statuses (`delivered` | `not_delivered`), mandatory non-empty `not_delivered_reason` when `not_delivered`, snapshotted `price_per_litre_paise`, `marked_by`.
4. `pause_periods`: inclusive `start_date`, nullable `end_date`, `created_by`, optional `message_id`, nullable `cancelled_at`.
5. `delivery_corrections`: immutable audit history (`original_status` in `unmarked` | `delivered` | `not_delivered`, `corrected_status`, `correction_reason`, `owner_user_id`, `corrected_at`).
6. `messages`: customer complaints, missed-delivery reports (`delivery_date`, optional `delivery_id`), and AI pause requests (`open` | `under_review` | `resolved`).

## 8. How to Run Locally

### 1. Configure Environment Variables

Copy `.env.example` to `.env` in the repository root:

```bash
cp .env.example .env
```

Set actual secrets in `.env` (never commit `.env`):
- `DATABASE_URL` — Supabase PostgreSQL Session Pooler URL (`port 5432`, `sslmode=require`)
- `JWT_SECRET` (or `JWT_SECRET_KEY`) — strong random secret (`>= 32` characters)
- `GEMINI_API_KEY` — Google Gemini API key (optional if testing manual pause/resume only)
- `GEMINI_MODEL` — `gemini-3.8-flash`
- `GEMINI_TIMEOUT_SECONDS` — total provider-call timeout in seconds (default `60`), including at most one retry for HTTP 503/504 after 0.5 seconds of backoff. Authentication, permission, invalid-request and other errors are not retried. On timeout or provider failure, retry or use the manual form.
- `CORS_ORIGINS` — `http://localhost:5173`
- `VITE_API_BASE_URL` — `http://localhost:8000`

*(Also create `frontend/.env` with `VITE_API_BASE_URL=http://localhost:8000` if needed by Vite.)*

### 2. Backend Setup

```bash
cd backend
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python init_db.py
python migrate_phase2.py
python seed.py
uvicorn app.main:app --reload --port 8000
```

Run backend tests:

```bash
cd backend
python -m pytest -v
```

### 3. Frontend Setup

```bash
cd frontend
npm install
npm test
npm run dev
```

Build frontend for production:

```bash
cd frontend
npm run build
```

## 9. Fictional Demonstration Accounts (Testing Only)

> **Notice:** All accounts and phone identifiers below are **100% fictional demonstration credentials** for local testing and evaluation only. They do not belong to real people.

| Role | Name | Fictional Demo Identifier | Demo PIN | Daily Quantity |
| --- | --- | --- | --- | --- |
| Household | Anil Sharma (`Sharma`) | `0000000101` | `1234` | 1000 ml (1.0 L) |
| Household | Meera Rao (`Rao`) | `0000000102` | `1234` | 500 ml (0.5 L) |
| Household | Suresh Iyer (`Iyer`) | `0000000103` | `1234` | 2000 ml (2.0 L) |
| Household | Imran Khan (`Khan`) | `0000000104` | `1234` | 1000 ml (1.0 L) |
| Household | Kavitha Gowda (`Gowda`) | `0000000105` | `1234` | 1500 ml (1.5 L) |
| Household | Joseph Thomas (`Thomas`) | `0000000106` | `1234` | 500 ml (0.5 L) |
| Household | Raghu Bhat (`Bhat`) | `0000000107` | `1234` | 1000 ml (1.0 L) |
| Household | Lakshmi Reddy (`Reddy`) | `0000000108` | `1234` | 2000 ml (2.0 L) |
| Delivery Staff | Ramesh Delivery Staff | `0000000201` | `2345` | — |
| Dairy Owner | Gokula Dairy Owner | `0000000901` | `9999` | — |

## 10. Free-Tier Deployment Instructions

### Step 1: Supabase PostgreSQL
1. Create a free Supabase project and save your database password securely.
2. Open **Connect → Session Pooler** (`port 5432`, user `postgres.<project-ref>`) and copy the URI.
3. Run `python init_db.py`, `python migrate_phase2.py`, and `python seed.py` once from `backend/` against that `DATABASE_URL` (verify RLS is enabled on all 6 tables with 0 policies).

### Step 2: Render (FastAPI Backend)
1. Create a new **Web Service** on Render pointing to this GitHub repository (or use `render.yaml`).
2. Root Directory: `backend`
3. Build Command: `pip install -r requirements.txt`
4. Start Command: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
5. Health Check Path: `/health`
6. Set environment variables in Render Dashboard:
   - `DATABASE_URL` (Supabase Session Pooler URI with `?sslmode=require`)
   - `JWT_SECRET` (strong random secret >= 32 characters)
   - `GEMINI_API_KEY` (your Gemini API key)
   - `GEMINI_MODEL` = `gemini-3.8-flash`
   - `CORS_ORIGINS` = `https://<your-vercel-app>.vercel.app` (update after Vercel deploy)
7. Verify `https://<your-render-service>.onrender.com/health` returns `{"status":"ok","backend":"connected","database":"connected"}`.

### Step 3: Vercel (React Frontend)
1. Import this GitHub repository in Vercel and set **Root Directory** to `frontend`.
2. Framework Preset: `Vite` (Build Command: `npm run build`, Output Directory: `dist`; `vercel.json` handles SPA routing).
3. Add environment variable:
   - `VITE_API_BASE_URL` = `https://<your-render-service>.onrender.com`
4. Deploy and copy your Vercel URL into Render's `CORS_ORIGINS` (redeploy Render if needed).
5. Open the published Vercel URL, visit `/health` to confirm live backend + DB status, and test all three demo logins.

## 11. AI Tools Used

- **Google Gemini API (`google-genai` SDK, configured `GEMINI_MODEL`)** via GenerateContent with `response_mime_type="application/json"`, the `GeminiPauseExtraction` Pydantic response schema and low thinking. Preview remains read-only; database changes require explicit confirmation. To check the configured provider without database access, run `.venv/bin/python backend/check_gemini_pause.py` (a real API call with a separate 120-second diagnostic timeout).
- **Antigravity AI coding assistant** used during development under human review and test verification.
