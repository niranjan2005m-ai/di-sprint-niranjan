# Gokula MilkFlow

Smart Milk Delivery, Tracking, and Billing Management System for **Gokula Fresh Dairy** (Vijayanagar, Mysuru).

## 1. Problem & Goal

Gokula Fresh Dairy delivers milk every morning to households on monthly subscriptions. Currently, delivery staff record deliveries in paper notebooks, customers inform the owner about pauses through calls or WhatsApp, and the owner manually calculates monthly bills.

Gokula MilkFlow digitizes these operations into a simple, reliable web application for daily tracking, pause/resume management, missed-delivery reporting, owner corrections, and automated monthly billing.

## 2. User Roles

1. **Household Customer**
   - Log in with fictional/assigned phone identifier and PIN.
   - View delivery status and day-by-day delivery history.
   - Pause and resume milk deliveries.
   - View running monthly bill.
   - Report missed deliveries or send messages.

2. **Delivery Staff**
   - Log in to the staff dashboard.
   - View today's active, subscribed, non-paused households, addresses, landmarks, and milk quantities.
   - Mark deliveries as `delivered` or `not_delivered` (with a mandatory non-empty reason).

3. **Dairy Owner**
   - View all households, monthly bills, daily delivery proof, and household messages/complaints.
   - Identify past `unmarked` deliveries and resolve or correct past delivery records with a mandatory reason and preserved audit history.
   - View tomorrow's total milk requirement.

## 3. Tech Stack

- **Frontend**: React, Vite, JavaScript, Tailwind CSS (Vercel free tier)
- **Backend**: Python, FastAPI, SQLAlchemy, REST APIs, pytest (Render free tier)
- **Database**: Supabase PostgreSQL via Session Pooler (`DATABASE_URL` environment variable)
- **AI (Phase 4)**: Gemini API (not integrated in Phases 1–3)

## 4. Architecture & Security

- All application database access goes exclusively through FastAPI using a single `DATABASE_URL` (Supabase Session Pooler URL as the database owner).
- Row Level Security (RLS) is enabled on all six tables with **no policies**, blocking direct access through Supabase's public Data API.
- Role and household access checks are enforced in FastAPI (Phase 2) and covered by tests.
- Never expose `DATABASE_URL`, passwords, secrets, or raw PINs in React, git commits, or logs.

## 5. Database Schema (6 Tables)

1. **`households`**
   - `id` (UUID PK), `household_name`, `address`, `landmark` (nullable), `daily_quantity_ml` (> 0), `start_date` (`DATE`), `is_active` (`BOOLEAN`), `created_at` (`TIMESTAMPTZ`).
2. **`users`**
   - `id` (UUID PK), `name`, `phone` (unique, indexed), `pin_hash`, `role` (`household` | `staff` | `owner`), `household_id` (nullable FK -> `households.id`), `created_at` (`TIMESTAMPTZ`).
   - Constraint: `household` users must have a `household_id`; `staff` and `owner` users must have `household_id IS NULL`.
3. **`deliveries`**
   - `id` (UUID PK), `household_id` (FK -> `households.id`), `delivery_date` (`DATE`), `quantity_ml` (> 0), `price_per_litre_paise` (> 0), `status` (`delivered` | `not_delivered`), `marked_by` (FK -> `users.id`), `not_delivered_reason` (nullable), `created_at` (`TIMESTAMPTZ`), `updated_at` (`TIMESTAMPTZ`).
   - Unique constraint on `(household_id, delivery_date)`.
   - CHECK constraint: when `status = 'not_delivered'`, `not_delivered_reason` must be non-null and non-empty (`length(trim(not_delivered_reason)) > 0`).
4. **`messages`**
   - `id` (UUID PK), `household_id` (FK -> `households.id`), `delivery_id` (nullable FK -> `deliveries.id`), `delivery_date` (nullable `DATE`, indexed via `ix_messages_delivery_date`), `message`, `message_type`, `status`, `created_at` (`TIMESTAMPTZ`).
5. **`pause_periods`**
   - `id` (UUID PK), `household_id` (FK -> `households.id`), `start_date` (`DATE`), `end_date` (nullable `DATE`, `>= start_date`), `created_at` (`TIMESTAMPTZ`), `created_by` (FK -> `users.id`), `message_id` (nullable FK -> `messages.id`), `cancelled_at` (nullable `TIMESTAMPTZ`).
6. **`delivery_corrections`**
   - `id` (UUID PK), `delivery_id` (FK -> `deliveries.id`), `original_status` (`unmarked` | `delivered` | `not_delivered`), `corrected_status` (`delivered` | `not_delivered`), `correction_reason`, `owner_user_id` (FK -> `users.id`), `corrected_at` (`TIMESTAMPTZ`).

## 6. Authoritative Delivery & Business Rules

### Delivery Status Rules
- The `deliveries` table stores **only** `delivered` and `not_delivered`. Never store `paused`, `pending`, or `unmarked` rows.
- Derived statuses (computed dynamically by the backend):
  - `delivered`: delivery row exists with `status = 'delivered'`.
  - `not_delivered`: delivery row exists with `status = 'not_delivered'`.
  - `paused`: date falls within an inclusive active non-cancelled pause (`cancelled_at IS NULL`).
  - `pending`: date is today (`Asia/Kolkata`), household is active and subscribed, not paused, and no delivery row exists.
  - `unmarked`: date is in the past, household was active and subscribed, not paused, and no delivery row exists.
  - `not_subscribed`: date is before `households.start_date`.
- Do not display future dates as `pending` or `unmarked`.
- Staff dashboard shows only active subscribed households that are not paused on the selected delivery date.

### Inactive Households
- When `households.is_active` is `false`:
  - Exclude the household from future delivery lists and future seed generation.
  - Do not show future dates as `pending` or `unmarked`.
  - Preserve all historical deliveries and billing records.
  - Do not introduce unnecessary stored delivery statuses.

### Milk Pricing & Billing Rounding
- Backend configuration constant: `MILK_PRICE_PER_LITRE_PAISE = 5600` (Rs 56/litre).
- Store quantities in integer millilitres and money in integer paise. Never use floating-point arithmetic for money.
- Snapshot `price_per_litre_paise` onto each `deliveries` row on creation; never store `amount_paise` in `deliveries`.
- Central integer billing helper formula with explicit half-up rounding to the nearest whole paise:
  - `amount_paise = (quantity_ml * price_per_litre_paise + 500) // 1000`
  - If `(quantity_ml * price_per_litre_paise) % 1000 >= 500`, round up by 1 paise; otherwise round down.
- Only `delivered` records are charged. Bills use actual calendar month dates and are always computed dynamically.

### Pauses & Resuming
- Pause `start_date` and `end_date` are inclusive; `end_date = NULL` means paused until resumed; `cancelled_at IS NULL` means active.
- No overlapping active pauses; no past pause requests; 9 PM `Asia/Kolkata` previous-day cutoff enforced in Phase 2.
- Resuming on date `R`:
  - `R <= start_date`: cancel pause by setting `cancelled_at`.
  - `start_date < R <= end_date` or `end_date IS NULL`: set `end_date = R - 1 day`.
  - `R > end_date`: leave unchanged.
  - Resuming never extends a pause and preserves pause history.

### Owner Corrections
- Resolving an `unmarked` past date creates a new `deliveries` row with `deliveries.marked_by` set to that owner's user ID, and creates a `delivery_corrections` row with `original_status = 'unmarked'`, `corrected_status`, `correction_reason`, and `owner_user_id`.
- Correcting an existing delivery updates `deliveries.status` (and `not_delivered_reason` when `not_delivered`) and inserts a `delivery_corrections` row with `original_status` (`delivered` or `not_delivered`), `corrected_status`, `correction_reason`, and `owner_user_id`.
- Correction history is immutable and never silently overwritten or deleted.

### Timezone & Demo Data
- Use `Asia/Kolkata` for all business dates and cutoff comparisons; store timezone-aware timestamps.
- Demo users use clearly fictional demo-only login identifiers (`0000000101`–`0000000108`, `0000000201`, `0000000901`), never real personal phone numbers.

## 7. Development Phases

- **Phase 1 — Project Foundation**: `PROJECT.md`, repo setup, 6 SQLAlchemy models, `init_db.py` + RLS, rerunnable `seed.py`, `GET /health` (`SELECT 1`), React health page, deployment configs, and unit/integration tests.
- **Phase 2 — Core Auth, Dashboards & Billing**: Phone+PIN auth, FastAPI RBAC & household isolation, household/staff/owner APIs & UI, 9 PM cutoff & pause/resume, owner corrections, and dynamic billing.
- **Phase 3 — Polish & Verification**: End-to-end verification, edge-case hardening, UI refinements, and live deployment verification.
- **Phase 4 — AI Pause Assistant**: Gemini API integration for natural-language pause parsing linked to `messages` and `pause_periods.message_id`.
