# Smart Question Paper Balancer – AI-Powered Exam Paper Generator

A complete, modern, responsive, full-stack web application that enables teachers to automatically generate balanced 50-mark examination papers using **AI-assisted question retrieval**, **exact & near-duplicate detection**, **backtracking constraint-satisfaction selection**, and a **strict deterministic quota validation engine**.

## Key Features

- **Secure Teacher Authentication**: Registration, login, salted PBKDF2 password hashing, and JWT sessions.
- **Dashboard & Analytics**: KPI cards and interactive Recharts visualizations (unit-wise marks, difficulty pie chart, marks tier breakdown, CO coverage, blueprint feasibility audit, and compliance percentages).
- **Question Bank Management (60 Pre-Seeded AIML Questions)**: Full CRUD, search & multi-filter, CSV/Excel bulk upload, template download, CSV export, and TF-IDF cosine + fuzzy duplicate detection with one-click cleanup.
- **Visual Exam Blueprint Editor**: Configure unit-wise marks, Section A/B/C mark tiers (2M/5M/10M), difficulty sliders, question type targets, and required learning outcomes (CO1–CO5) with live bank feasibility checks.
- **AI Question Paper Generator**: Optional live Gemini/OpenAI LLM ranking API (configurable via `.env`) with automatic fallback to a deterministic Smart Local Scoring Engine, MRV backtracking CSP solver, conflict auto-replacement loop, and full step-by-step workflow trace.
- **Deterministic Quota Checker**: Rule-based Green / Yellow / Red validator checking total marks, unit quotas, difficulty ratios, section structure, question types, zero duplicates, and CO coverage — **never** claiming an invalid paper is valid, and always reporting exact deficits & suggested fixes.
- **Generated Paper Studio**: Authentic printable university examination format with College header, instructions, Sections A/B/C, student-clean vs faculty-tagged preview toggle, regenerate, quota-safe question replacement modal, inline editing, **PDF export (ReportLab)**, **Word `.docx` export (python-docx)**, and print view.

## Tech Stack

- **Frontend**: React 18, TypeScript, Vite, Tailwind CSS, Recharts, Lucide Icons
- **Backend**: Python 3.11, FastAPI, SQLAlchemy 2.0, Pydantic v2, Pandas, NumPy
- **Database**: SQLite (zero-config default) or PostgreSQL via `DATABASE_URL` (includes `docker-compose.yml`)
- **AI Integration**: Gemini API / OpenAI API via `httpx` + Smart Local Semantic Scoring Engine fallback
- **Document Generation**: ReportLab (PDF) & `python-docx` (Word `.docx`)

## Demo Credentials

- **Email**: `teacher@smartbalancer.edu`
- **Password**: `Teacher@123`

## Quick Start (Windows)

Double-click `start_app.bat` OR run in two terminals:

**Backend (FastAPI):**
```powershell
cd backend
.\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000 --reload
```

**Frontend (React + Vite):**
```powershell
cd frontend
npm.cmd run dev
```

Then open **http://localhost:5173** (API docs available at **http://127.0.0.1:8000/docs**).

## Optional: Enable Live AI LLM Ranking or PostgreSQL

Copy `backend/.env.example` to `backend/.env`:
- Set `GEMINI_API_KEY` or `OPENAI_API_KEY` to enable live LLM question scoring.
- Set `DATABASE_URL=postgresql://postgres:password@localhost:5432/smart_balancer` and run `docker compose up -d` for PostgreSQL.
