"""HTTP API for Sentra.

Run:  uvicorn sentra.api:app --reload
Docs: http://127.0.0.1:8000/docs
"""

from __future__ import annotations

from fastapi import FastAPI
from pydantic import BaseModel, Field

from sentra import __version__
from sentra.graph import find_rings, score_accounts
from sentra.messages import MessageDetector
from sentra.risk import History, PaymentRequest, RiskEngine
from sentra.simulate import simulate

app = FastAPI(
    title="Sentra",
    version=__version__,
    description="Stops scam payments before the money leaves a mobile wallet.",
)

_history = History()
_detector = MessageDetector.load()
_engine = RiskEngine(_history, _detector)


class PaymentIn(BaseModel):
    sender: str = Field(min_length=1, max_length=32)
    recipient: str = Field(min_length=1, max_length=32)
    amount: float = Field(gt=0, le=10_000_000)
    on_call: bool = False
    recipient_account_age_days: int | None = Field(default=None, ge=0)
    prompt_message: str | None = Field(default=None, max_length=2000)


class MessageIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


class ReportIn(BaseModel):
    reporter: str = Field(min_length=1, max_length=32)
    number: str = Field(min_length=1, max_length=32)


class CompletedPaymentIn(BaseModel):
    sender: str = Field(min_length=1, max_length=32)
    recipient: str = Field(min_length=1, max_length=32)
    amount: float = Field(gt=0, le=10_000_000)


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "message_model_loaded": _detector.pipeline is not None}


@app.post("/v1/payments/check")
def check_payment(p: PaymentIn) -> dict:
    """Call before the payment is confirmed. Returns allow / warn / hold with reasons."""
    return _engine.assess(PaymentRequest(**p.model_dump())).as_dict()


@app.post("/v1/payments/completed")
def payment_completed(p: CompletedPaymentIn) -> dict:
    """Record a finished payment so future checks know this sender's normal behaviour."""
    _history.record_payment(p.sender, p.recipient, p.amount)
    return {"recorded": True}


@app.post("/v1/messages/check")
def check_message(m: MessageIn) -> dict:
    v = _detector.score(m.text)
    return {"scam_probability": v.scam_probability, "is_scam": v.is_scam, "signals": v.signals}


@app.post("/v1/reports")
def report_number(r: ReportIn) -> dict:
    return {"number": r.number, "reports": _history.report(r.reporter, r.number)}


@app.post("/v1/demo/mule-scan")
def demo_mule_scan(seed: int = 42) -> dict:
    """Run mule detection on a simulated network and load the scores into the risk engine."""
    net = simulate(seed=seed)
    scores = score_accounts(net.transactions)
    _history.set_mule_scores({a: r.score for a, r in scores.items()})
    top = sorted(scores.values(), key=lambda r: r.score, reverse=True)[:15]
    return {
        "transactions": len(net.transactions),
        "rings": find_rings(net.transactions, scores),
        "top_accounts": [r.as_dict() for r in top],
    }
