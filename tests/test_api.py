from datetime import datetime, timedelta, timezone

from tests.conftest import ADMIN

LEAD = {"name": "Test Lead", "phone": "01712345678", "email": "lead@example.com",
        "message": "I want to order, price please, urgent, budget 5000", "source": "test"}
ORDER = {"customer_name": "Test Customer", "phone": "01812345678", "address": "Dhaka",
         "items": [{"name": "Widget", "qty": 2, "unit_price": 600},
                   {"name": "Gadget", "qty": 1, "unit_price": 300}]}


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"


def test_dashboard_served(client):
    r = client.get("/")
    assert r.status_code == 200 and "Admin Dashboard" in r.text


def test_lead_create_scores_and_classifies(client):
    r = client.post("/api/v1/leads", json=LEAD)
    assert r.status_code == 201
    body = r.json()
    assert body["phone"] == "+8801712345678"
    assert body["intent"] in ("order", "pricing")
    assert 70 <= body["score"] <= 100
    assert body["priority"] == "high"
    assert body["status"] == "new"
    assert "Test Lead" in body["draft_reply"]


def test_lead_bangla_message(client):
    r = client.post("/api/v1/leads", json={
        "name": "বাংলা লিড", "phone": "+8801912345678",
        "message": "আমি কোর্সের দাম জানতে চাই, জরুরি"})
    assert r.status_code == 201
    assert r.json()["intent"] in ("course", "pricing")
    assert "আসসালামু আলাইকুম" in r.json()["draft_reply"]


def test_lead_invalid_phone_rejected(client):
    r = client.post("/api/v1/leads", json={**LEAD, "phone": "12345"})
    assert r.status_code == 422


def test_admin_auth_required(client):
    assert client.get("/api/v1/leads").status_code == 401
    assert client.get("/api/v1/leads", headers={"X-API-Key": "wrong"}).status_code == 401
    assert client.get("/api/v1/stats").status_code == 401
    assert client.get("/api/v1/leads", headers=ADMIN).status_code == 200


def test_lead_status_patch(client):
    lead_id = client.post("/api/v1/leads", json=LEAD).json()["id"]
    r = client.patch(f"/api/v1/leads/{lead_id}", json={"status": "qualified"}, headers=ADMIN)
    assert r.status_code == 200 and r.json()["status"] == "qualified"
    assert client.patch("/api/v1/leads/999999", json={"status": "lost"},
                        headers=ADMIN).status_code == 404


def test_order_totals_and_pending(client):
    r = client.post("/api/v1/orders", json=ORDER)
    assert r.status_code == 201
    body = r.json()
    assert body["subtotal"] == 1500 and body["delivery_fee"] == 60
    assert body["grand_total"] == 1560
    assert body["status"] == "pending_approval"


def test_order_invalid_items(client):
    assert client.post("/api/v1/orders", json={**ORDER, "items": []}).status_code == 422
    bad = {**ORDER, "items": [{"name": "X", "qty": 0, "unit_price": 10}]}
    assert client.post("/api/v1/orders", json=bad).status_code == 422


def test_order_approve_then_invalid_transition(client):
    oid = client.post("/api/v1/orders", json=ORDER).json()["id"]
    r = client.post(f"/api/v1/orders/{oid}/approve", headers=ADMIN)
    assert r.status_code == 200 and r.json()["status"] == "approved"
    assert r.json()["decided_at"] is not None
    assert client.post(f"/api/v1/orders/{oid}/approve", headers=ADMIN).status_code == 409
    assert client.post(f"/api/v1/orders/{oid}/reject", headers=ADMIN).status_code == 409


def test_order_reject_and_auth(client):
    oid = client.post("/api/v1/orders", json=ORDER).json()["id"]
    assert client.post(f"/api/v1/orders/{oid}/reject").status_code == 401
    r = client.post(f"/api/v1/orders/{oid}/reject", headers=ADMIN)
    assert r.status_code == 200 and r.json()["status"] == "rejected"


def test_followup_due_and_done(client):
    lead_id = client.post("/api/v1/leads", json=LEAD).json()["id"]
    past = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    r = client.post("/api/v1/followups", headers=ADMIN, json={
        "lead_id": lead_id, "due_at": past, "channel": "phone", "message": "Call back"})
    assert r.status_code == 201
    fid = r.json()["id"]
    due = client.get("/api/v1/followups/due", headers=ADMIN).json()
    assert any(f["id"] == fid for f in due)
    done = client.post(f"/api/v1/followups/{fid}/done", headers=ADMIN)
    assert done.status_code == 200 and done.json()["status"] == "done"
    assert client.post(f"/api/v1/followups/{fid}/done", headers=ADMIN).status_code == 409
    missing = client.post("/api/v1/followups", headers=ADMIN, json={
        "lead_id": 999999, "due_at": past, "message": "x"})
    assert missing.status_code == 404


def test_logs_written(client):
    client.post("/api/v1/leads", json=LEAD)
    logs = client.get("/api/v1/logs", headers=ADMIN).json()
    events = {log["event"] for log in logs}
    assert "lead.created" in events
    lead_log = next(log for log in logs if log["event"] == "lead.created")
    assert "skipped: not configured" in lead_log["detail"]  # notifications never fake-sent


def test_stats_counts(client):
    client.post("/api/v1/orders", json=ORDER)
    stats = client.get("/api/v1/stats", headers=ADMIN).json()
    assert stats["orders_by_status"].get("pending_approval", 0) >= 1
    assert stats["total_logs"] >= 1


def test_demo_seed_labelled(client):
    r = client.post("/api/v1/demo/seed", headers=ADMIN)
    assert r.status_code == 200
    assert len(r.json()["seeded"]["lead_ids"]) == 3
    leads = client.get("/api/v1/leads", headers=ADMIN).json()
    demo = [x for x in leads if x["source"] == "demo-seed"]
    assert demo and all(x["is_demo"] for x in demo)
