from fastapi.testclient import TestClient

from sentra.graph import evaluate, flagged_accounts, score_accounts
from sentra.messages import MessageDetector, find_signals
from sentra.risk import History, PaymentRequest, RiskEngine
from sentra.simulate import simulate
from sentra.synth_messages import generate


def _detector() -> MessageDetector:
    rows = generate(n_per_template=6)
    return MessageDetector().fit([r[0] for r in rows], [r[1] for r in rows])


# ---- messages -------------------------------------------------------------

def test_signals_catch_classic_scams_in_three_scripts():
    assert {s.code for s in find_signals("ভাই, ভুল করে আপনার নাম্বারে টাকা চলে গেছে, ফেরত দিন")} >= {"SENT_BY_MISTAKE", "ASKS_RETURN"}
    assert "SENT_BY_MISTAKE" in {s.code for s in find_signals("bhai vul kore taka chole gese")}
    assert "ASKS_SECRET" in {s.code for s in find_signals("Share your PIN with our officer")}


def test_provider_warning_not_to_share_otp_is_not_flagged():
    for warning in (
        "Your OTP is 123456. Do not share this code with anyone.",
        "আপনার OTP কাউকে দেবেন না। কোম্পানি কখনো OTP চায় না।",
        "আপনার ওটিপি ৪৫৬৭৮৯। এই কোড কাউকে বলবেন না।",
        "Apnar OTP karo sathe share korben na",
    ):
        assert "ASKS_SECRET" not in {s.code for s in find_signals(warning)}, warning


def test_detector_separates_scam_from_normal():
    det = _detector()
    assert det.score("আপনার একাউন্ট ব্লক হবে, পিন নম্বর পাঠান 01711111111").is_scam
    assert not det.score("Payment Tk 450.00 to merchant successful. Balance Tk 2,300.").is_scam


def test_detector_works_without_trained_model():
    v = MessageDetector(None).score("Congratulations! You won Tk 50000. Pay processing fee to claim.")
    assert v.is_scam and v.signals


# ---- risk engine ----------------------------------------------------------

def test_known_recipient_normal_amount_is_allowed():
    h = History()
    for amt in (500, 700, 600, 800):
        h.record_payment("me", "mom", amt)
    d = RiskEngine(h).assess(PaymentRequest("me", "mom", 650))
    assert d.action == "allow"


def test_on_call_to_new_number_with_scam_message_is_held():
    h = History()
    for amt in (500, 700, 600, 800):
        h.record_payment("me", "mom", amt)
    d = RiskEngine(h, _detector()).assess(
        PaymentRequest("me", "01999999999", 15000, on_call=True,
                       prompt_message="ভাই ভুল করে আপনার নাম্বারে ১৫০০০ টাকা চলে গেছে, ফেরত দিন")
    )
    assert d.action == "hold"
    assert d.cooling_off_minutes > 0
    codes = [r.code for r in d.reasons]
    assert "ON_CALL" in codes and "SCAM_MESSAGE" in codes
    assert all(r.bn for r in d.reasons)  # every reason has a Bangla explanation


def test_reports_raise_risk_and_one_reporter_counts_once():
    h = History()
    for _ in range(5):
        h.report("same-person", "01888888888")
    assert h.report_count("01888888888") == 1
    for i in range(4):
        h.report(f"user{i}", "01888888888")
    d = RiskEngine(h).assess(PaymentRequest("me", "01888888888", 1000))
    assert d.action in {"warn", "hold"}
    assert d.reasons[0].code == "REPORTED"


# ---- mule detection -------------------------------------------------------

def test_mule_detection_recovers_planted_rings():
    net = simulate(n_users=800, seed=3)
    scores = score_accounts(net.transactions)
    result = evaluate(flagged_accounts(net.transactions, scores), net.mule_accounts)
    assert result["recall"] >= 0.9
    assert result["precision"] >= 0.7


# ---- API ------------------------------------------------------------------

def test_api_end_to_end():
    from sentra.api import app

    c = TestClient(app)
    assert c.get("/health").json()["status"] == "ok"
    r = c.post("/v1/messages/check", json={"text": "Apnar account block hoye jabe. OTP code ta amake bolen"})
    assert r.json()["is_scam"]
    r = c.post("/v1/payments/check", json={"sender": "a", "recipient": "b", "amount": 500, "on_call": True})
    assert r.json()["action"] in {"allow", "warn", "hold"}
    assert c.post("/v1/payments/check", json={"sender": "a", "recipient": "b", "amount": -5}).status_code == 422
    scan = c.post("/v1/demo/mule-scan").json()
    assert scan["rings"]
