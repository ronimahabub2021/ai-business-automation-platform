import re

from sqlalchemy.orm import Session

from .models import AutomationLog

BD_PHONE = re.compile(r"^(?:\+880|880|0)(1[3-9]\d{8})$")
DEMO_DELIVERY_FEE = 60.0  # demo/sample fee in BDT, not a real business rate

INTENT_KEYWORDS = {
    "pricing": ["price", "cost", "fee", "discount", "দাম", "কত টাকা", "খরচ", "ছাড়"],
    "order": ["order", "buy", "purchase", "delivery", "অর্ডার", "কিনতে", "ডেলিভারি"],
    "course": ["course", "training", "class", "admission", "কোর্স", "ট্রেনিং", "ভর্তি", "ক্লাস"],
    "support": ["problem", "help", "not working", "refund", "সমস্যা", "সাহায্য", "রিফান্ড"],
    "partnership": ["partner", "reseller", "agency", "পার্টনার", "এজেন্সি"],
}
INTENT_BASE_SCORE = {"order": 45, "pricing": 40, "course": 35, "partnership": 30, "support": 20, "general": 10}
URGENT_WORDS = ["urgent", "today", "asap", "জরুরি", "আজকেই", "এখনই"]


def normalize_bd_phone(raw: str) -> str | None:
    cleaned = re.sub(r"[\s\-()]", "", raw or "")
    m = BD_PHONE.match(cleaned)
    return f"+880{m.group(1)}" if m else None


def classify_lead(message: str, email: str | None) -> tuple[str, int, str]:
    text = (message or "").lower()
    intent, best = "general", 0
    for name, words in INTENT_KEYWORDS.items():
        hits = sum(1 for w in words if w in text)
        if hits > best:
            intent, best = name, hits
    score = INTENT_BASE_SCORE[intent] + min(best * 10, 20)
    if any(w in text for w in URGENT_WORDS):
        score += 15
    if re.search(r"\d{3,}", text):  # a budget/quantity figure was mentioned
        score += 10
    if len(text) >= 60:
        score += 5
    if email:
        score += 5
    score = max(0, min(100, score))
    priority = "high" if score >= 70 else "medium" if score >= 40 else "low"
    return intent, score, priority


def draft_reply(name: str, intent: str, message: str) -> str:
    bangla = bool(re.search(r"[\u0980-\u09FF]", message or ""))
    topics = {
        "pricing": ("the price details", "দামের বিস্তারিত"),
        "order": ("your order", "আপনার অর্ডার"),
        "course": ("the course", "কোর্সটি"),
        "support": ("your issue", "আপনার সমস্যাটি"),
        "partnership": ("partnership", "পার্টনারশিপ"),
        "general": ("your message", "আপনার মেসেজ"),
    }
    en, bn = topics.get(intent, topics["general"])
    if bangla:
        return (f"আসসালামু আলাইকুম {name}, {bn} সম্পর্কে মেসেজের জন্য ধন্যবাদ। "
                "আমাদের টিম শীঘ্রই বিস্তারিত জানিয়ে যোগাযোগ করবে। (খসড়া — পাঠানোর আগে যাচাই করুন)")
    return (f"Hello {name}, thank you for your message about {en}. "
            "Our team will contact you shortly with the details. (Draft — review before sending)")


def order_totals(items: list[dict]) -> tuple[float, float, float]:
    subtotal = round(sum(i["qty"] * i["unit_price"] for i in items), 2)
    fee = DEMO_DELIVERY_FEE if subtotal > 0 else 0.0
    return subtotal, fee, round(subtotal + fee, 2)


def write_log(db: Session, event: str, entity_type: str, entity_id: int | None, detail: str) -> None:
    db.add(AutomationLog(event=event, entity_type=entity_type, entity_id=entity_id, detail=detail))
