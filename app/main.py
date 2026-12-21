import secrets
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .config import settings
from .database import Base, engine, get_db
from .models import AutomationLog, FollowUp, Lead, Order, utcnow
from .notifications import notify
from .schemas import FollowUpCreate, LeadCreate, LeadStatusPatch, OrderCreate
from .services import classify_lead, draft_reply, order_totals, write_log

STATIC = Path(__file__).resolve().parent.parent / "static" / "index.html"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Base.metadata.create_all(bind=engine)
    yield


app = FastAPI(title="AI Business Automation Platform", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["GET", "POST", "PATCH"],
    allow_headers=["Content-Type", "X-API-Key"],
)


def require_admin(x_api_key: str | None = Header(default=None)) -> None:
    if not x_api_key or not secrets.compare_digest(x_api_key, settings.admin_api_key):
        raise HTTPException(status_code=401, detail="valid X-API-Key header required")


def lead_out(lead: Lead) -> dict:
    return {c: getattr(lead, c) for c in
            ("id", "name", "phone", "email", "message", "source", "intent", "score",
             "priority", "draft_reply", "status", "is_demo", "created_at")}


def order_out(order: Order) -> dict:
    return {c: getattr(order, c) for c in
            ("id", "customer_name", "phone", "address", "items", "subtotal",
             "delivery_fee", "grand_total", "status", "source", "is_demo",
             "created_at", "decided_at")}


def followup_out(f: FollowUp) -> dict:
    return {c: getattr(f, c) for c in
            ("id", "lead_id", "due_at", "channel", "message", "status",
             "created_at", "completed_at")}


@app.get("/health")
def health():
    return {"status": "ok", "service": "ai-business-automation-platform"}


@app.get("/", include_in_schema=False)
def dashboard():
    return FileResponse(STATIC)


# ---------- Leads ----------
@app.post("/api/v1/leads", status_code=201)
def create_lead(payload: LeadCreate, db: Session = Depends(get_db)):
    intent, score, priority = classify_lead(payload.message, payload.email)
    lead = Lead(**payload.model_dump(), intent=intent, score=score, priority=priority,
                draft_reply=draft_reply(payload.name, intent, payload.message), status="new")
    db.add(lead)
    db.flush()
    note = notify("lead.created", f"New {priority} lead #{lead.id} ({intent}, score {score})")
    write_log(db, "lead.created", "lead", lead.id,
              f"intent={intent} score={score} priority={priority} notify={note['channels']}")
    db.commit()
    db.refresh(lead)
    return lead_out(lead)


@app.get("/api/v1/leads", dependencies=[Depends(require_admin)])
def list_leads(status: str | None = None, db: Session = Depends(get_db)):
    q = select(Lead).order_by(Lead.id.desc())
    if status:
        q = q.where(Lead.status == status)
    return [lead_out(x) for x in db.scalars(q)]


@app.patch("/api/v1/leads/{lead_id}", dependencies=[Depends(require_admin)])
def patch_lead(lead_id: int, payload: LeadStatusPatch, db: Session = Depends(get_db)):
    lead = db.get(Lead, lead_id)
    if not lead:
        raise HTTPException(404, "lead not found")
    lead.status = payload.status
    write_log(db, "lead.status_changed", "lead", lead.id, f"status={payload.status}")
    db.commit()
    db.refresh(lead)
    return lead_out(lead)


# ---------- Orders (human approval) ----------
@app.post("/api/v1/orders", status_code=201)
def create_order(payload: OrderCreate, db: Session = Depends(get_db)):
    items = [i.model_dump() for i in payload.items]
    subtotal, fee, total = order_totals(items)
    order = Order(customer_name=payload.customer_name, phone=payload.phone,
                  address=payload.address, items=items, subtotal=subtotal,
                  delivery_fee=fee, grand_total=total, source=payload.source,
                  is_demo=payload.is_demo, status="pending_approval")
    db.add(order)
    db.flush()
    note = notify("order.pending_approval", f"Order #{order.id} awaits approval, total BDT {total}")
    write_log(db, "order.created", "order", order.id,
              f"total={total} status=pending_approval notify={note['channels']}")
    db.commit()
    db.refresh(order)
    return order_out(order)


@app.get("/api/v1/orders", dependencies=[Depends(require_admin)])
def list_orders(status: str | None = None, db: Session = Depends(get_db)):
    q = select(Order).order_by(Order.id.desc())
    if status:
        q = q.where(Order.status == status)
    return [order_out(x) for x in db.scalars(q)]


def _decide(order_id: int, decision: str, db: Session) -> dict:
    order = db.get(Order, order_id)
    if not order:
        raise HTTPException(404, "order not found")
    if order.status != "pending_approval":
        raise HTTPException(409, f"order is already {order.status}; only pending_approval can be decided")
    order.status = decision
    order.decided_at = utcnow()
    write_log(db, f"order.{decision}", "order", order.id, "human approval decision")
    db.commit()
    db.refresh(order)
    return order_out(order)


@app.post("/api/v1/orders/{order_id}/approve", dependencies=[Depends(require_admin)])
def approve_order(order_id: int, db: Session = Depends(get_db)):
    return _decide(order_id, "approved", db)


@app.post("/api/v1/orders/{order_id}/reject", dependencies=[Depends(require_admin)])
def reject_order(order_id: int, db: Session = Depends(get_db)):
    return _decide(order_id, "rejected", db)


# ---------- Follow-ups ----------
@app.post("/api/v1/followups", status_code=201, dependencies=[Depends(require_admin)])
def create_followup(payload: FollowUpCreate, db: Session = Depends(get_db)):
    if not db.get(Lead, payload.lead_id):
        raise HTTPException(404, "lead not found")
    f = FollowUp(**payload.model_dump(), status="pending")
    db.add(f)
    db.flush()
    write_log(db, "followup.scheduled", "followup", f.id, f"lead={f.lead_id} due={f.due_at}")
    db.commit()
    db.refresh(f)
    return followup_out(f)


@app.get("/api/v1/followups/due", dependencies=[Depends(require_admin)])
def due_followups(before: datetime | None = Query(default=None), db: Session = Depends(get_db)):
    cutoff = before or datetime.now(timezone.utc)
    rows = db.scalars(select(FollowUp).where(FollowUp.status == "pending",
                                             FollowUp.due_at <= cutoff)
                      .order_by(FollowUp.due_at))
    return [followup_out(x) for x in rows]


@app.post("/api/v1/followups/{followup_id}/done", dependencies=[Depends(require_admin)])
def complete_followup(followup_id: int, db: Session = Depends(get_db)):
    f = db.get(FollowUp, followup_id)
    if not f:
        raise HTTPException(404, "followup not found")
    if f.status == "done":
        raise HTTPException(409, "followup already done")
    f.status = "done"
    f.completed_at = utcnow()
    write_log(db, "followup.done", "followup", f.id, "")
    db.commit()
    db.refresh(f)
    return followup_out(f)


# ---------- Logs & stats ----------
@app.get("/api/v1/logs", dependencies=[Depends(require_admin)])
def list_logs(limit: int = Query(default=100, le=500), db: Session = Depends(get_db)):
    rows = db.scalars(select(AutomationLog).order_by(AutomationLog.id.desc()).limit(limit))
    return [{c: getattr(r, c) for c in ("id", "event", "entity_type", "entity_id", "detail", "created_at")}
            for r in rows]


def _counts(db: Session, model) -> dict:
    return {status: count for status, count in
            db.execute(select(model.status, func.count()).group_by(model.status))}


@app.get("/api/v1/stats", dependencies=[Depends(require_admin)])
def stats(db: Session = Depends(get_db)):
    return {
        "leads_by_status": _counts(db, Lead),
        "orders_by_status": _counts(db, Order),
        "followups_by_status": _counts(db, FollowUp),
        "total_logs": db.scalar(select(func.count()).select_from(AutomationLog)),
    }


# ---------- Demo seed (clearly labelled sample data) ----------
@app.post("/api/v1/demo/seed", dependencies=[Depends(require_admin)])
def seed_demo(db: Session = Depends(get_db)):
    samples = [
        LeadCreate(name="Demo Customer A", phone="01712345678", email="demo-a@example.com",
                   message="আমি কোর্সের দাম জানতে চাই, জরুরি", source="demo-seed", is_demo=True),
        LeadCreate(name="Demo Customer B", phone="01812345678",
                   message="I want to order 2 items, price please, budget 5000",
                   source="demo-seed", is_demo=True),
        LeadCreate(name="Demo Customer C", phone="01912345678",
                   message="Need help, my delivery is not working", source="demo-seed", is_demo=True),
    ]
    created_leads = []
    for payload in samples:
        intent, score, priority = classify_lead(payload.message, payload.email)
        lead = Lead(**payload.model_dump(), intent=intent, score=score, priority=priority,
                    draft_reply=draft_reply(payload.name, intent, payload.message), status="new")
        db.add(lead)
        db.flush()
        created_leads.append(lead.id)
        write_log(db, "lead.created", "lead", lead.id, "demo seed sample data")
    created_orders = []
    for name, phone, items in [
        ("Demo Customer A", "+8801712345678", [{"name": "Demo Product 1", "qty": 2, "unit_price": 600}]),
        ("Demo Customer B", "+8801812345678", [{"name": "Demo Product 2", "qty": 1, "unit_price": 1500}]),
    ]:
        subtotal, fee, total = order_totals(items)
        order = Order(customer_name=name, phone=phone, address="Demo address, Dhaka",
                      items=items, subtotal=subtotal, delivery_fee=fee, grand_total=total,
                      source="demo-seed", is_demo=True, status="pending_approval")
        db.add(order)
        db.flush()
        created_orders.append(order.id)
        write_log(db, "order.created", "order", order.id, "demo seed sample data")
    f = FollowUp(lead_id=created_leads[0],
                 due_at=datetime.now(timezone.utc) + timedelta(hours=1),
                 channel="phone", message="Demo follow-up call (sample data)", status="pending")
    db.add(f)
    db.flush()
    write_log(db, "followup.scheduled", "followup", f.id, "demo seed sample data")
    db.commit()
    return {"seeded": {"lead_ids": created_leads, "order_ids": created_orders,
                       "followup_id": f.id},
            "note": "All seeded rows are demo/sample data (is_demo=true)."}
