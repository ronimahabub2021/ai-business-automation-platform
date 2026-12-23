# AI Business Automation Platform

Lead + order automation backend that **n8n workflows call**, with a human-approval
queue, follow-up scheduling, execution logs and an admin dashboard.

> **Demo project.** Seeded/example rows are sample data (`is_demo=true`, source
> `demo-seed`). The ৳60 delivery fee is a demo value, not a real business rate.
> No customers, revenue or performance metrics are claimed.

## Problem → Solution → Result

**Problem:** Small businesses collect leads and orders through forms, chat and
phone, then copy them into spreadsheets by hand. Replies are slow, orders get
confirmed without checking, and nobody can see what the automation actually did.

**Solution:** n8n workflows validate and enrich incoming leads/orders, then POST
them to this FastAPI backend. Leads are intent-classified (Bangla + English
keywords), scored 0–100 and given a draft reply. Orders wait in a
**human-approval queue** — nothing is confirmed until an admin approves.
Follow-ups are scheduled, and every intake/decision writes an execution log.

**Result:** One API + dashboard where an owner can see new leads by priority,
approve/reject orders, track due follow-ups and audit automation logs.
(Verified by the automated test suite below; no usage metrics are claimed.)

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

Diagram source: [`docs/architecture/architecture.mmd`](docs/architecture/architecture.mmd)

## Tech stack

| Layer | Technology |
|---|---|
| Backend | Python 3.12, FastAPI, Pydantic validation |
| Database | SQLAlchemy 2 — SQLite by default, PostgreSQL via `DATABASE_URL` |
| Automation | n8n workflows in [`workflows/`](workflows/) (importable JSON) |
| Dashboard | Static HTML/JS served by FastAPI (no build step) |
| Auth | `X-API-Key` header for admin endpoints (env `ADMIN_API_KEY`) |
| Tests / CI | pytest + httpx TestClient, GitHub Actions |
| Deployment | Docker + docker-compose (optional n8n profile) |

## Quick start (local)

```bash
git clone https://github.com/ronimahabub2021/ai-business-automation-platform.git
cd ai-business-automation-platform
python -m venv .venv
# Windows: .venv\Scripts\activate   |   macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
# set ADMIN_API_KEY to a long random value in your shell / .env
uvicorn app.main:app --reload --port 8000
```

Open http://localhost:8000 (dashboard), http://localhost:8000/docs (API docs),
http://localhost:8000/health. In the dashboard, paste your `ADMIN_API_KEY`,
then click **Seed demo data** to load labelled sample rows.

Try the public intake endpoints:

```bash
curl -X POST http://localhost:8000/api/v1/leads -H "Content-Type: application/json" \
  --data-binary @examples/sample-lead.json
curl -X POST http://localhost:8000/api/v1/orders -H "Content-Type: application/json" \
  --data-binary @examples/sample-order.json
```

## Quick start (Docker)

```bash
ADMIN_API_KEY=change-me-to-a-long-random-value docker compose up --build
# optional, also start n8n on :5678
ADMIN_API_KEY=change-me-to-a-long-random-value docker compose --profile n8n up --build
```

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

Import any file from [`workflows/`](workflows/) into n8n
(Workflows → Import from file):

1. `01-ai-order-automation.json` — webhook order intake, validation,
   Bangla/English confirmation, then POSTs the order to this API's approval queue.
2. `02-lead-capture-ai-reply.json` — webhook lead intake, intent scoring,
   reply draft, then POSTs the lead to this API. Optional LLM node ships disabled.
3. `03-daily-reminder-telegram.json` — daily 9 AM (Asia/Dhaka) Telegram reminder;
   set your own bot credential and chat ID.

The HTTP nodes call `http://host.docker.internal:8000/...` (API on the host,
n8n in Docker). Adjust the host if your setup differs, and replace the
`YOUR_ADMIN_API_KEY` header placeholder with your own key or an n8n Header Auth
credential. Never commit real keys into workflow JSON.

## Environment variables

See [`.env.example`](.env.example): `DATABASE_URL`, `ADMIN_API_KEY`,
`CORS_ORIGINS`, and optional `TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID` /
`SMTP_*` notification settings.

**Notifications are honest stubs:** Telegram/email are never fake-sent. When
unconfigured, logs record `skipped: not configured`; when configured, this demo
build records `configured but not sent (demo stub)`. Wire a real sender or an
n8n notification workflow before production use.

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest -q
```

The suite covers lead scoring/classification (English + Bangla), invalid phone
rejection, order totals, approve/reject transitions and invalid-transition
409s, admin auth, follow-up due/done flow, log writing, stats and demo seeding.
CI runs the same suite on every push (`.github/workflows/ci.yml`).
Measured 2026-12-24: **15/15 pytest tests pass.**

## Evaluation (measured 2026-12-24)

```bash
python evals/run_evals.py
```

31 labelled cases in [`evals/cases.json`](evals/cases.json) run against the
real API (throwaway SQLite DB, notifications unconfigured and honestly logged
as skipped — no external keys or services). Case labels are human judgements
of correct behaviour, written before running.

| Category | Result |
|---|---|
| Lead intent (English / Bangla / Banglish) | 9/10 = 90.0% |
| Lead scoring / priority | 3/3 = 100% |
| Input validation + admin auth | 8/8 = 100% |
| Order totals | 2/2 = 100% |
| Human approval transitions | 5/5 = 100% |
| Follow-up due/done flow | 3/3 = 100% |
| **Overall** | **30/31 = 96.8%** |

The one failure is documented, not hidden: *"I need a refund for my order"*
is classified `order` instead of `support`, because the keyword classifier
ties 1–1 (`refund` vs `order`) and list order breaks the tie. Keyword intent
is transparent but shallow — an LLM classifier or weighted keywords is the
roadmap fix. This eval measures API behaviour on labelled demo cases; it is
not a claim about real customer traffic, conversion, or revenue.

## Security notes

- Admin endpoints require `X-API-Key`, compared in constant time.
- The dev default key (`change-me-dev-key`) must be changed via `ADMIN_API_KEY`.
- All queries go through SQLAlchemy ORM (parameterized); inputs are validated
  by Pydantic. No secrets are committed; `.env` is gitignored.

## Limitations & roadmap

- Single API key, no user accounts/roles yet; add JWT + RBAC for multi-staff use.
- Lead scoring is transparent keyword logic, not an ML model; an LLM reply node
  is included in the n8n workflow but disabled until you add your own API key.
- Notifications are stubs (above). Google Sheets/CRM sync belongs in n8n nodes
  calling this API; not bundled to avoid fake integrations.
- SQLite default suits demo/small scale; switch `DATABASE_URL` to PostgreSQL
  (install a driver such as `psycopg`) for production.
- Roadmap: live free-tier deployment, screenshots, demo video
  (script ready in [`docs/demo-script.md`](docs/demo-script.md), video PENDING),
  CRM/Sheets n8n nodes, role-based auth.

## Author

Md. Roni Mahabub — AI Engineer | AI Automation Engineer, Bangladesh
GitHub: https://github.com/ronimahabub2021 ·
LinkedIn: https://www.linkedin.com/in/ronimahabub ·
Email: ronimahabub2021@gmail.com

MIT License — see [LICENSE](LICENSE).
