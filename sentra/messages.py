"""Scam-message detection for Bangla, English and Banglish (Bangla in Latin script).

Two layers work together:

1. A statistical model on character n-grams. Characters, not words, because
   Banglish has no fixed spelling ("vul", "bhul", "vhul") and Bangla script
   tokenisers are weak; character n-grams handle both without a tokenizer.
2. Named scam signals (regex) that explain *why* a message looks like a scam,
   so the warning shown to the user is specific, not just a score.

The final probability blends both, so a strong signal such as "share your PIN"
can lift a message the model is unsure about.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import joblib
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline

DEFAULT_MODEL_PATH = Path(__file__).resolve().parent.parent / "models" / "message_model.joblib"


@dataclass(frozen=True)
class Signal:
    code: str
    weight: float
    pattern: re.Pattern[str]
    reason_en: str
    reason_bn: str


def _rx(*parts: str) -> re.Pattern[str]:
    return re.compile("|".join(parts), re.IGNORECASE)


SIGNALS: tuple[Signal, ...] = (
    Signal(
        "SENT_BY_MISTAKE", 0.55,
        _rx(r"ভুল\s*(করে|ে)", r"ভুলে", r"\b(vul|bhul|vhul)\s*(kore|e)\b", r"by mistake", r"wrongly sent"),
        "Claims money was sent to you by mistake",
        "ভুল করে টাকা পাঠানোর দাবি করছে",
    ),
    Signal(
        "ASKS_RETURN", 0.35,
        _rx(r"ফেরত", r"\bferot\b", r"send it back", r"return (the )?(extra )?(amount|money)"),
        "Asks you to send money back",
        "টাকা ফেরত পাঠাতে বলছে",
    ),
    Signal(
        "ASKS_SECRET", 0.75,
        _rx(r"পিন", r"\bpin\b", r"\botp\b", r"কোড\s*(বলুন|দিন|পাঠান)", r"verification code", r"code\s*(ta|bolen|amake)"),
        "Asks for your PIN or one-time code",
        "আপনার পিন বা OTP কোড চাইছে",
    ),
    Signal(
        "ACCOUNT_THREAT", 0.45,
        _rx(r"বন্ধ হয়ে যাবে", r"ব্লক", r"\bblock(ed)?\b", r"suspen(d|sion)", r"\bkyc\b"),
        "Threatens to block or close your account",
        "একাউন্ট বন্ধ বা ব্লক করার ভয় দেখাচ্ছে",
    ),
    Signal(
        "PRIZE_FEE", 0.55,
        _rx(r"লটারি", r"জিতেছেন", r"\bjitechen\b", r"\bwon\b", r"congratulations", r"অভিনন্দন", r"\bovinondon\b",
            r"processing fee", r"প্রসেসিং ফি", r"registration fee", r"রেজিস্ট্রেশন ফি"),
        "Promises a prize or job but asks for a fee first",
        "পুরস্কার বা চাকরির কথা বলে আগে টাকা চাইছে",
    ),
    Signal(
        "GUARANTEED_PROFIT", 0.5,
        _rx(r"profit guaranteed", r"guaranteed", r"ঘরে বসে", r"earn tk \d+ daily", r"দিনে \d+ টাকা আয়"),
        "Promises easy or guaranteed income",
        "সহজ বা নিশ্চিত আয়ের লোভ দেখাচ্ছে",
    ),
    Signal(
        "URGENCY_SECRECY", 0.35,
        _rx(r"তাড়াতাড়ি", r"\burgent(ly)?\b", r"emergency", r"বিপদে", r"kauke bolo na", r"কাউকে বলো না", r"new number"),
        "Creates panic or asks you to keep it secret",
        "তাড়াহুড়া বা গোপন রাখার চাপ দিচ্ছে",
    ),
    Signal(
        "IMPERSONATION", 0.4,
        _rx(r"এজেন্ট বলছি", r"agent bolchi", r"customer care theke", r"our officer", r"কাস্টমার কেয়ার"),
        "Pretends to be an agent or company staff",
        "এজেন্ট বা কোম্পানির কর্মী সেজে কথা বলছে",
    ),
)

# Phrases that mark genuine provider messages warning users *not* to share codes.
# Without this, "Do not share this OTP" would trip ASKS_SECRET.
_SAFE_SECRET_CONTEXT = _rx(
    r"do not share", r"don'?t share", r"never share", r"never ask",
    r"(বলবেন|দেবেন|দিবেন|শেয়ার করবেন) না", r"কখনো .{0,20}চায় না",
    r"(share|bolben|diben|deben) (korben |koiren )?na\b", r"kokhono .{0,20}chay na",
)


@dataclass
class MessageVerdict:
    scam_probability: float
    model_probability: float
    signals: list[dict] = field(default_factory=list)

    @property
    def is_scam(self) -> bool:
        return self.scam_probability >= 0.5


def find_signals(text: str) -> list[Signal]:
    found = [s for s in SIGNALS if s.pattern.search(text)]
    if _SAFE_SECRET_CONTEXT.search(text):
        found = [s for s in found if s.code != "ASKS_SECRET"]
    return found


def build_pipeline() -> Pipeline:
    return Pipeline(
        [
            ("tfidf", TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5), min_df=2, sublinear_tf=True)),
            ("clf", LogisticRegression(max_iter=2000, C=4.0, class_weight="balanced")),
        ]
    )


class MessageDetector:
    """Scores a message and explains the score."""

    def __init__(self, pipeline: Pipeline | None = None):
        self.pipeline = pipeline

    @classmethod
    def load(cls, path: Path = DEFAULT_MODEL_PATH) -> "MessageDetector":
        return cls(joblib.load(path) if path.exists() else None)

    def fit(self, texts: list[str], labels: list[int]) -> "MessageDetector":
        self.pipeline = build_pipeline().fit(texts, labels)
        return self

    def save(self, path: Path = DEFAULT_MODEL_PATH) -> None:
        if self.pipeline is None:
            raise RuntimeError("nothing to save: the detector has not been trained")
        path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(self.pipeline, path)

    def score(self, text: str) -> MessageVerdict:
        signals = find_signals(text)
        # Noisy-OR of the named signals: each one independently raises suspicion.
        signal_prob = 1.0
        for s in signals:
            signal_prob *= 1.0 - s.weight
        signal_prob = 1.0 - signal_prob

        if self.pipeline is not None:
            model_prob = float(self.pipeline.predict_proba([text])[0][1])
            combined = 0.6 * model_prob + 0.4 * signal_prob
            # A strong explicit signal should never be averaged away.
            combined = max(combined, signal_prob * 0.9)
        else:
            model_prob = signal_prob
            combined = signal_prob

        return MessageVerdict(
            scam_probability=round(min(max(combined, 0.0), 1.0), 4),
            model_probability=round(model_prob, 4),
            signals=[{"code": s.code, "reason_en": s.reason_en, "reason_bn": s.reason_bn} for s in signals],
        )
