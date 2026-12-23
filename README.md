# AI Business Automation Platform

Lead + order automation backend that **n8n workflows call** — with a human-approval queue, so nothing is confirmed without a person checking it.

**[▶ Live demo](https://ai-business-automation-platform-rmqc.onrender.com)** (Render free tier — first load may take ~50s) · [Demo video](docs/demo-video.mp4)

> **Headline result (measured 2026-12-24):** **30/31 = 96.8%** on a labelled eval of the real API — intent, scoring, validation, approval and follow-up behaviour. The one failure is documented below, not hidden.
>
> **Demo project.** Seeded/example rows are sample data (`is_demo=true`, source `demo-seed`). The ৳60 delivery fee is a demo value, not a real business rate. No customers, revenue or performance metrics are claimed. Stack: FastAPI · n8n · SQLAlchemy (SQLite/PostgreSQL) · Docker.

## The problem

Small businesses in Bangladesh collect leads and orders through forms, chat and phone, then copy them into spreadsheets by hand. Replies are slow, orders get confirmed without checking, follow-ups are forgotten, and nobody can see what the automation actually did. Full CRM software is often too expensive or too heavy for a small team — but a spreadsheet has no validation, no approval step and no audit trail.

## What I built

- **Public intake APIs** for leads and orders that n8n workflows (or any form/webhook) POST to.
- **Lead handling:** Bangladeshi phone validation, intent classification from Bangla + English + Banglish keywords, a transparent 0–100 score with priority, and a draft reply.
- **Human-approval queue:** every order lands as `pending_approval`; an admin approves or rejects from the dashboard. Double-deciding returns 409 — the state machine does not allow silent overwrites.
- **Follow-up scheduling** with a due list, and an **execution log** for every intake and decision, so the owner can audit what the automation did.
- **Admin dashboard** (static HTML/JS, no build step) plus importable n8n workflow JSON in [`workflows/`](workflows/).

## Architecture

```mermaid
flowchart LR
  Form[Website form / chat] -->|webhook| N8N[n8n workflows]
  N8N -->|POST /api/v1/leads, /orders| API[FastAPI backend]
  API --> DB[(SQLite default / PostgreSQL via DATABASE_URL)]
  API --> Logs[automation_logs]
  Admin[Admin dashboard static HTML/JS] -->|X-API-Key| API
  API -->|approve / reject| Queue[Human approval queue]
  API -.->|optional stub, never fake-sent| Notify[Telegram / Email]
```

Diagram source: [`docs/architecture/architecture.mmd`](docs/architecture/architecture.mmd). Data flow: n8n validates and enriches at the edge, this backend owns state — scoring, approval, follow-ups, logs — so the business rules live in one tested place instead of being scattered across workflow nodes.

## Key decisions & tradeoffs

- **Rules where money and state are decided, AI where language is.** Scoring, totals, approval transitions and validation are deterministic code; intent keywords and draft replies handle the language side. An optional LLM node ships in the n8n workflow **disabled** until the owner adds their own key — the system is useful with zero API keys.
- **Human approval before confirmation.** Full auto-confirmation is faster and wrong for cash-on-delivery orders with bad phone numbers. The queue costs one click and prevents the expensive mistake.
- **Transparent keyword scoring, not a black-box model.** Intent base score + keyword hits + urgency/budget signals, capped at 100, 70+ = high priority. The owner can read *why* a lead scored high — and the eval below shows exactly where this approach breaks.
- **Notifications are honest stubs.** Telegram/email are never fake-sent: unconfigured logs `skipped: not configured`; configured logs `configured but not sent (demo stub)`. A demo that pretends to notify teaches the wrong lesson.
- **SQLite by default, PostgreSQL by one env var** (`DATABASE_URL`) — free to run for a demo, a real database when it matters.

## Measured results (2026-12-24)

31 labelled cases in [`evals/cases.json`](evals/cases.json) run against the real API (throwaway SQLite DB, notifications unconfigured and honestly logged as skipped, no external keys). Labels were written before running. Reproduce: `python evals/run_evals.py`

| Category | Result |
|---|---|
| Lead intent (English / Bangla / Banglish) | 9/10 = 90.0% |
| Lead scoring / priority | 3/3 = 100% |
| Input validation + admin auth | 8/8 = 100% |
| Order totals | 2/2 = 100% |
| Human approval transitions | 5/5 = 100% |
| Follow-up due/done flow | 3/3 = 100% |
| **Overall** | **30/31 = 96.8%** |

Pytest: **15/15 pass** (`python -m pytest -q`), same suite in CI on every push.

## What broke, and what I learned

The one failing case: *"I need a refund for my order"* is classified `order` instead of `support`, because the keyword classifier ties 1–1 (`refund` vs `order`) and list order breaks the tie. I kept the case labelled as the failure it is instead of relabelling it to protect the score. The lesson is the honest boundary of keyword intent: transparent and free, but shallow on mixed-intent messages. Weighted keywords or an LLM classifier is the roadmap fix — with a fresh eval set to prove it, not the same cases re-used.

## Honest limitations

- This eval measures API behaviour on labelled demo cases. It is **not** a claim about real customer traffic, conversion, or revenue — there is no client deployment behind these numbers.
- Single admin API key, no user accounts/roles yet; JWT + RBAC needed for multi-staff use.
- Lead scoring is keyword logic, not an ML model; draft replies are templates until an LLM key is wired in.
- Notifications are stubs (above). Google Sheets/CRM sync belongs in n8n nodes calling this API; not bundled, to avoid fake integrations.
- n8n workflow import is documented but the eval does not cover a live n8n instance.

## Roadmap

Weighted/LLM intent classification with fresh-case re-test · real notification sender · role-based auth · CRM/Sheets n8n nodes · screenshots.

## Quick start

```bash
git clone https://github.com/ronimahabub2021/ai-business-automation-platform.git
cd ai-business-automation-platform
python -m venv .venv   # Windows: .venv\Scripts\activate | macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
# set ADMIN_API_KEY to a long random value in your shell / .env
uvicorn app.main:app --reload --port 8000
```

Open http://localhost:8000 (dashboard), http://localhost:8000/docs, http://localhost:8000/health. Paste your `ADMIN_API_KEY` in the dashboard, then **Seed demo data** for labelled sample rows.

```bash
curl -X POST http://localhost:8000/api/v1/leads -H "Content-Type: application/json" --data-binary @examples/sample-lead.json
curl -X POST http://localhost:8000/api/v1/orders -H "Content-Type: application/json" --data-binary @examples/sample-order.json
```

Docker: `ADMIN_API_KEY=change-me-to-a-long-random-value docker compose up --build` (add `--profile n8n` to also start n8n on :5678).

## API overview

| Endpoint | Auth | Purpose |
|---|---|---|
| `GET /health` | public | health check |
| `GET /` | public | admin dashboard (asks for API key in browser) |
| `POST /api/v1/leads` | public intake | validate BD phone, classify intent, score, draft reply |
| `GET /api/v1/leads` | admin | list leads (`?status=`) |
| `PATCH /api/v1/leads/{id}` | admin | set status new/contacted/qualified/converted/lost |
| `POST /api/v1/orders` | public intake | validate items, totals, status `pending_approval` |
| `GET /api/v1/orders` | admin | list orders (`?status=`) |
| `POST /api/v1/orders/{id}/approve` | admin | human approval (409 if already decided) |
| `POST /api/v1/orders/{id}/reject` | admin | human rejection (409 if already decided) |
| `POST /api/v1/followups` | admin | schedule follow-up for a lead |
| `GET /api/v1/followups/due` | admin | pending follow-ups due by now (`?before=`) |
| `POST /api/v1/followups/{id}/done` | admin | mark follow-up done |
| `GET /api/v1/logs` | admin | automation execution logs |
| `GET /api/v1/stats` | admin | real database counts by status |
| `POST /api/v1/demo/seed` | admin | insert clearly-labelled sample data |

## n8n integration

Import from [`workflows/`](workflows/) (Workflows → Import from file):
`01-ai-order-automation.json` (order intake → approval queue) ·
`02-lead-capture-ai-reply.json` (lead intake, scoring, reply draft; optional LLM node disabled) ·
`03-daily-reminder-telegram.json` (daily 9 AM Asia/Dhaka reminder; set your own bot credential/chat ID).

HTTP nodes call `http://host.docker.internal:8000/...` (API on host, n8n in Docker) — adjust the host for your setup and replace the `YOUR_ADMIN_API_KEY` placeholder with your own key or an n8n Header Auth credential. Never commit real keys into workflow JSON.

## Environment & security

See [`.env.example`](.env.example): `DATABASE_URL`, `ADMIN_API_KEY`, `CORS_ORIGINS`, optional `TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID` / `SMTP_*`. Admin endpoints require `X-API-Key`, compared in constant time; the dev default key must be changed. All queries go through SQLAlchemy ORM (parameterized), inputs validated by Pydantic, no secrets committed, `.env` gitignored.

## Author

Md. Roni Mahabub — AI Engineer | AI Automation Engineer, Bangladesh ·
[GitHub](https://github.com/ronimahabub2021) ·
[LinkedIn](https://www.linkedin.com/in/ronimahabub) ·
[Portfolio](https://ronimahabub2021.github.io/Roni-Mahabub/) ·
ronimahabub2021@gmail.com

MIT License — see [LICENSE](LICENSE).
