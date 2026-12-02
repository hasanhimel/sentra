"""Payment risk engine: decides allow / warn / hold before money leaves.

Each risk factor adds to the risk independently (a noisy-OR), so the result
stays explainable: every decision comes with the reasons that caused it, in
English and Bangla, ready for the warning screen.

Decisions:
* allow - send normally;
* warn  - show a pause screen with the reasons, the user can still continue;
* hold  - delay the payment (cooling-off period) and offer to cancel.
"""

from __future__ import annotations

import math
import threading
from collections import defaultdict
from dataclasses import dataclass, field

WARN_AT = 0.35
HOLD_AT = 0.70
COOLING_OFF_MINUTES = 60


@dataclass
class PaymentRequest:
    sender: str
    recipient: str
    amount: float
    on_call: bool = False
    recipient_account_age_days: int | None = None
    prompt_message: str | None = None  # SMS or chat text that led to this payment, if shared


@dataclass
class Reason:
    code: str
    weight: float
    en: str
    bn: str


@dataclass
class Decision:
    action: str
    risk: float
    reasons: list[Reason] = field(default_factory=list)
    cooling_off_minutes: int = 0

    def as_dict(self) -> dict:
        return {
            "action": self.action,
            "risk": round(self.risk, 3),
            "cooling_off_minutes": self.cooling_off_minutes,
            "reasons": [{"code": r.code, "weight": round(r.weight, 3), "en": r.en, "bn": r.bn} for r in self.reasons],
        }


class History:
    """Per-sender payment history and scam reports (in memory, thread-safe)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._amounts: dict[str, list[float]] = defaultdict(list)
        self._paid: dict[str, set[str]] = defaultdict(set)
        self._reports: dict[str, set[str]] = defaultdict(set)
        self._mule_scores: dict[str, float] = {}

    def record_payment(self, sender: str, recipient: str, amount: float) -> None:
        with self._lock:
            self._amounts[sender].append(amount)
            self._paid[sender].add(recipient)

    def report(self, reporter: str, number: str) -> int:
        """One report per reporter per number, so one person can't flood a number."""
        with self._lock:
            self._reports[number].add(reporter)
            return len(self._reports[number])

    def set_mule_scores(self, scores: dict[str, float]) -> None:
        with self._lock:
            self._mule_scores = dict(scores)

    def amounts(self, sender: str) -> list[float]:
        with self._lock:
            return list(self._amounts[sender])

    def has_paid(self, sender: str, recipient: str) -> bool:
        with self._lock:
            return recipient in self._paid[sender]

    def report_count(self, number: str) -> int:
        with self._lock:
            return len(self._reports[number])

    def mule_score(self, account: str) -> float:
        with self._lock:
            return self._mule_scores.get(account, 0.0)


def _amount_unusualness(amount: float, past: list[float]) -> float:
    """0..1: how far above this sender's normal amounts the payment is (log scale)."""
    if len(past) < 3:
        return 0.0
    logs = [math.log1p(a) for a in past]
    mean = sum(logs) / len(logs)
    sd = math.sqrt(sum((x - mean) ** 2 for x in logs) / len(logs)) or 0.25
    z = (math.log1p(amount) - mean) / sd
    return max(0.0, min((z - 1.5) / 2.5, 1.0))


class RiskEngine:
    def __init__(self, history: History | None = None, message_detector=None):
        self.history = history or History()
        self.message_detector = message_detector

    def assess(self, req: PaymentRequest) -> Decision:
        reasons: list[Reason] = []
        h = self.history

        new_recipient = not h.has_paid(req.sender, req.recipient)
        if new_recipient:
            reasons.append(Reason("NEW_RECIPIENT", 0.15, "You have never sent money to this number", "এই নম্বরে আগে কখনো টাকা পাঠাননি"))

        if req.on_call:
            # Being on a call while paying a new number is the classic social-engineering setup.
            w = 0.45 if new_recipient else 0.2
            reasons.append(Reason("ON_CALL", w, "You are on a phone call right now", "আপনি এখন ফোন কলে আছেন"))

        unusual = _amount_unusualness(req.amount, h.amounts(req.sender))
        if unusual > 0:
            reasons.append(Reason("UNUSUAL_AMOUNT", 0.35 * unusual, "This amount is much higher than you usually send", "আপনি সাধারণত এত বেশি টাকা পাঠান না"))

        reports = h.report_count(req.recipient)
        if reports:
            w = min(0.3 + 0.12 * reports, 0.9)
            reasons.append(Reason("REPORTED", w, f"This number was reported as a scam {reports} time(s)", f"এই নম্বরটি {reports} বার প্রতারক হিসেবে রিপোর্ট করা হয়েছে"))

        if req.recipient_account_age_days is not None and req.recipient_account_age_days < 30:
            reasons.append(Reason("NEW_ACCOUNT", 0.2, "The receiving account was opened recently", "প্রাপকের একাউন্টটি সম্প্রতি খোলা হয়েছে"))

        mule = h.mule_score(req.recipient)
        if mule >= 0.4:
            reasons.append(Reason("MULE_PATTERN", 0.6 * mule, "This account receives money from many strangers and moves it out fast", "এই একাউন্ট অনেক অপরিচিত মানুষের কাছ থেকে টাকা নিয়ে দ্রুত সরিয়ে ফেলে"))

        if req.prompt_message and self.message_detector is not None:
            verdict = self.message_detector.score(req.prompt_message)
            if verdict.scam_probability >= 0.5:
                detail = verdict.signals[0] if verdict.signals else None
                reasons.append(
                    Reason(
                        "SCAM_MESSAGE",
                        0.6 * verdict.scam_probability,
                        "The message asking for this payment looks like a scam" + (f": {detail['reason_en'].lower()}" if detail else ""),
                        "যে মেসেজের কারণে টাকা পাঠাচ্ছেন সেটি প্রতারণার মতো" + (f": {detail['reason_bn']}" if detail else ""),
                    )
                )

        risk = 1.0
        for r in reasons:
            risk *= 1.0 - r.weight
        risk = 1.0 - risk
        reasons.sort(key=lambda r: r.weight, reverse=True)

        if risk >= HOLD_AT:
            return Decision("hold", risk, reasons, COOLING_OFF_MINUTES)
        if risk >= WARN_AT:
            return Decision("warn", risk, reasons)
        return Decision("allow", risk, reasons)

