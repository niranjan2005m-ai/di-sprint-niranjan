# di-sprint-niranjan
Gokula MilkFlow – AI-powered milk delivery and billing management system

## Overview

Gokula MilkFlow digitizes daily morning milk deliveries, pause management, customer complaints, and monthly billing for **Gokula Fresh Dairy** (Vijayanagar, Mysuru).

See [PROJECT.md](./PROJECT.md) for the complete system specification, database schema, business rules, and phase roadmap.

## Current Status: Phase 2 — Authentication, Dashboards, and Business APIs

- Phase 1 foundation preserved (`GET /health`, React `/health` page, 6 SQLAlchemy models, PostgreSQL Session Pooler + RLS, idempotent `seed.py`)
- JWT authentication (`POST /auth/login`, `GET /auth/me`) with mandatory `JWT_SECRET_KEY` and PostgreSQL-backed role checks
- Role-based FastAPI APIs & React dashboards for Customer, Delivery Staff (today's route only), and Dairy Owner
- Pause/resume 9 PM `Asia/Kolkata` cutoff, missed-delivery reporting (`messages.delivery_date`), owner corrections & immutable audit trail, and dynamic integer-paise monthly billing

## Local Setup

### 1. Environment Variables

Copy `.env.example` to `.env` in the repository root and set your values:

```bash
cp .env.example .env
```

- `DATABASE_URL`: Supabase PostgreSQL **Session Pooler** URL (port `5432`, `sslmode=require`)
- `JWT_SECRET_KEY`: Strong random secret (`>= 32` characters, never a placeholder)
- `CORS_ORIGINS`: `http://localhost:5173`
- `VITE_API_BASE_URL`: `http://localhost:8000`

*(Also create `frontend/.env` with `VITE_API_BASE_URL=http://localhost:8000` if running Vite without copying root `.env` variables.)*

### 2. Backend (Python 3.11+ / FastAPI)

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
pytest
```

### 3. Frontend (Node.js 20+ / React + Vite)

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

## Fictional Demonstration Accounts (Testing Only)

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
