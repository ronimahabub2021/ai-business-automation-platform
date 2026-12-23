"""Behavioural eval for the automation API — no external keys or services.

Runs the 31 cases in evals/cases.json against the real FastAPI app
(TestClient, throwaway SQLite DB, notifications unconfigured so they are
honestly logged as skipped, never fake-sent). Categories: lead intent
classification (English / Bangla script / Banglish), lead scoring/priority,
input validation, order totals, human-approval transitions, follow-ups.

Case labels are human judgements of correct behaviour. A failing case is
reported as-is; fix the code or document the weakness — do not relabel a
case just to raise the score.

Run: python evals/run_evals.py
"""
import json
import os
import sys
import tempfile
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

os.environ["DATABASE_URL"] = f"sqlite:///{tempfile.mkdtemp()}/eval.db"
os.environ["ADMIN_API_KEY"] = "eval-admin-key"
for var in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "SMTP_HOST",
            "SMTP_FROM", "NOTIFY_EMAIL_TO"):
    os.environ.pop(var, None)  # notifications must stay honest stubs
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

ADMIN = {"X-API-Key": "eval-admin-key"}
LEAD = {"name": "Eval Lead", "phone": "01712345678", "source": "eval", "is_demo": True}
ORDER = {"customer_name": "Eval Customer", "phone": "01812345678",
         "address": "Eval address, Dhaka", "source": "eval", "is_demo": True,
         "items": [{"name": "Demo Product", "qty": 1, "unit_price": 500}]}


def run_case(client, case):
    """Return (passed: bool, detail: str)."""
    action = case["action"]
    if action == "lead":
        payload = {**LEAD, "message": case["message"]}
        if case.get("email"):
            payload["email"] = case["email"]
        r = client.post("/api/v1/leads", json=payload)
        if r.status_code != 201:
            return False, f"status {r.status_code}"
        b = r.json()
        checks = []
        if "expect_intent" in case:
            checks.append(b["intent"] == case["expect_intent"])
        if "expect_priority" in case:
            checks.append(b["priority"] == case["expect_priority"])
        if "expect_score_min" in case:
            checks.append(b["score"] >= case["expect_score_min"])
        if "expect_score_max" in case:
            checks.append(b["score"] <= case["expect_score_max"])
        if "expect_reply_contains" in case:
            checks.append(case["expect_reply_contains"] in b["draft_reply"])
        return all(checks), (f"intent={b['intent']} score={b['score']} "
                             f"priority={b['priority']}")
    if action in ("lead_raw", "order_raw"):
        path = "/api/v1/leads" if action == "lead_raw" else "/api/v1/orders"
        r = client.post(path, json=case["payload"])
        return r.status_code == case["expect_status"], f"status {r.status_code}"
    if action == "get_no_auth":
        r = client.get(case["path"])
        return r.status_code == case["expect_status"], f"status {r.status_code}"
    if action == "get_wrong_auth":
        r = client.get(case["path"], headers={"X-API-Key": "wrong"})
        return r.status_code == case["expect_status"], f"status {r.status_code}"
    if action == "order":
        r = client.post("/api/v1/orders", json={**ORDER, "items": case["items"]})
        if r.status_code != 201:
            return False, f"status {r.status_code}"
        b = r.json()
        ok = (b["subtotal"] == case["expect_subtotal"]
              and b["grand_total"] == case["expect_grand_total"]
              and b["status"] == case["expect_order_status"])
        return ok, (f"subtotal={b['subtotal']} fee={b['delivery_fee']} "
                    f"total={b['grand_total']} status={b['status']}")
    if action in ("approve", "reject"):
        oid = client.post("/api/v1/orders", json=ORDER).json()["id"]
        r = client.post(f"/api/v1/orders/{oid}/{action}", headers=ADMIN)
        ok = r.status_code == 200 and r.json()["status"] == case["expect_order_status"]
        return ok, f"status {r.status_code} order={r.json().get('status')}"
    if action == "double_decide":
        oid = client.post("/api/v1/orders", json=ORDER).json()["id"]
        client.post(f"/api/v1/orders/{oid}/approve", headers=ADMIN)
        r = client.post(f"/api/v1/orders/{oid}/reject", headers=ADMIN)
        return r.status_code == case["expect_status"], f"second decision status {r.status_code}"
    if action == "approve_missing":
        r = client.post("/api/v1/orders/999999/approve", headers=ADMIN)
        return r.status_code == case["expect_status"], f"status {r.status_code}"
    if action == "approve_no_auth":
        oid = client.post("/api/v1/orders", json=ORDER).json()["id"]
        r = client.post(f"/api/v1/orders/{oid}/approve")
        return r.status_code == case["expect_status"], f"status {r.status_code}"
    if action in ("followup_flow", "followup_missing", "followup_double_done"):
        past = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
        if action == "followup_missing":
            r = client.post("/api/v1/followups", headers=ADMIN, json={
                "lead_id": 999999, "due_at": past, "message": "eval"})
            return r.status_code == case["expect_status"], f"status {r.status_code}"
        lead_id = client.post("/api/v1/leads",
                              json={**LEAD, "message": "price please"}).json()["id"]
        fid = client.post("/api/v1/followups", headers=ADMIN, json={
            "lead_id": lead_id, "due_at": past, "channel": "phone",
            "message": "Eval follow-up"}).json()["id"]
        due = client.get("/api/v1/followups/due", headers=ADMIN).json()
        done = client.post(f"/api/v1/followups/{fid}/done", headers=ADMIN)
        if action == "followup_double_done":
            again = client.post(f"/api/v1/followups/{fid}/done", headers=ADMIN)
            return again.status_code == case["expect_status"], f"second done status {again.status_code}"
        ok = any(f["id"] == fid for f in due) and done.json()["status"] == "done"
        return ok, f"due_listed={any(f['id'] == fid for f in due)} done={done.json()['status']}"
    return False, f"unknown action {action}"


def main():
    cases = json.loads((Path(__file__).parent / "cases.json").read_text())
    cat = defaultdict(lambda: [0, 0])
    with TestClient(app) as client:
        for case in cases:
            passed, detail = run_case(client, case)
            cat[case["category"]][0] += passed
            cat[case["category"]][1] += 1
            print(f"[{'PASS' if passed else 'FAIL'}] {case['id']:28s} {detail}")
    total_pass = sum(v[0] for v in cat.values())
    total = sum(v[1] for v in cat.values())
    print(f"\nCases: {total}")
    for name, (passed, n) in cat.items():
        print(f"  {name:16s} {passed}/{n} = {passed / n:.1%}")
    print(f"Overall: {total_pass}/{total} = {total_pass / total:.1%}")


if __name__ == "__main__":
    main()
