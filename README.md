# Sentra

**Stops scam payments before the money leaves a mobile wallet.**

In Bangladesh and other mobile-money markets, the most common fraud is not hacking. It's a phone call: *"Bhai, I sent money to your number by mistake, please send it back."* The victim sends the money, and the scammer cashes it out within minutes. Most systems react only after the complaint, when the money is already gone.

Sentra checks a payment **before** it is confirmed and decides one of three things:

| Decision | What the user sees |
|---|---|
| `allow` | Nothing: the payment goes through |
| `warn` | A pause screen with the specific reasons, in Bangla and English |
| `hold` | A 60-minute cooling-off period with the option to cancel |

## Features

- **Pause before you pay:** a payment risk engine that weighs each risk factor and explains every decision.
- **Bangla scam-message detector:** reads the SMS or chat that led to the payment, in Bangla, English or Banglish.
- **Recipient risk score:** whether the number is new, recently opened, unusual for this sender, or has been reported.
- **On-a-call alert:** sending money to a new number while on a call is the classic scam setup.
- **One-tap scam reports:** each person's report counts once, so one user can't flood a number with reports.
- **Mule-account map:** finds accounts that collect money from many strangers and move it out fast, and groups them into rings so a fraud team can block a whole ring at once.

## Example

```bash
curl -s localhost:8000/v1/payments/check -H 'content-type: application/json' -d '{
  "sender": "me", "recipient": "01999999999", "amount": 15000, "on_call": true,
  "prompt_message": "ভাই ভুল করে আপনার নাম্বারে টাকা চলে গেছে, ফেরত দিন"
}'
```

```json
{
  "action": "hold",
  "risk": 0.899,
  "cooling_off_minutes": 60,
  "reasons": [
    { "code": "MULE_PATTERN", "en": "This account receives money from many strangers and moves it out fast", "bn": "এই একাউন্ট অনেক অপরিচিত মানুষের কাছ থেকে টাকা নিয়ে দ্রুত সরিয়ে ফেলে" },
    { "code": "SCAM_MESSAGE", "en": "The message asking for this payment looks like a scam: claims money was sent to you by mistake", "bn": "যে মেসেজের কারণে টাকা পাঠাচ্ছেন সেটি প্রতারণার মতো: ভুল করে টাকা পাঠানোর দাবি করছে" },
    { "code": "ON_CALL", "en": "You are on a phone call right now", "bn": "আপনি এখন ফোন কলে আছেন" },
    { "code": "NEW_RECIPIENT", "en": "You have never sent money to this number", "bn": "এই নম্বরে আগে কখনো টাকা পাঠাননি" }
  ]
}
```

## How it works

```
 payment request ──► Risk engine ──► allow / warn / hold + reasons (EN/BN)
                        ▲   ▲   ▲
     sender history ────┘   │   └──── scam-message detector (char n-grams + named signals)
     scam reports ──────────┘
     mule scores ◄──── transaction network (fan-in, pass-through, speed → rings)
```

- **Risk engine** (`sentra/risk.py`): each factor raises risk independently (noisy-OR), so every decision can be explained factor by factor. Warn at 0.35, hold at 0.70.
- **Message detector** (`sentra/messages.py`): character n-gram model, because Banglish has no fixed spelling (*vul / bhul / vhul*), plus named scam signals that give the specific reason. A provider's own "do not share your OTP" message is not flagged.
- **Mule detection** (`sentra/graph.py`): scores accounts on fan-in from strangers, pass-through and hold time, then links flagged accounts and the collectors they feed into rings.

## Results so far (simulated data, read the caveat)

| Part | Result | Data |
|---|---|---|
| Payment check | ~2.3 ms median, ~2.6 ms p95 per request | local, single process |
| Scam messages | F1 0.95 (precision 1.00, recall 0.91), testing on message templates the model never saw | synthetic seed data |
| Mule rings | 6/6 planted rings recovered on 3 random seeds, account precision 0.88–1.00, recall 1.00 | simulated network of ~10,000 transactions |

**Caveat:** both datasets are synthetic, built from publicly reported scam scripts, because real wallet data is private. These numbers show the pipeline works end to end. They are not production accuracy. The next step is training on real labelled Bangla scam messages (see Data).

## Run it

```bash
uv venv --python 3.11 && source .venv/bin/activate
uv pip install -e ".[dev]"
python scripts/train_message_model.py   # trains and evaluates the message model
python scripts/mule_report.py           # mule detection on a simulated network
pytest -q
uvicorn sentra.api:app --reload          # API docs at http://127.0.0.1:8000/docs
```

## API

| Endpoint | Purpose |
|---|---|
| `POST /v1/payments/check` | Decide allow / warn / hold before a payment |
| `POST /v1/payments/completed` | Record a finished payment (builds the sender's normal pattern) |
| `POST /v1/messages/check` | Score an SMS or chat message |
| `POST /v1/reports` | Report a scam number |
| `POST /v1/demo/mule-scan` | Run mule detection on a simulated network and load the scores |

## Data

To train on real messages, put a CSV with `text,label` columns (1 = scam) at `data/real.csv` and run:

```bash
python scripts/train_message_model.py --csv data/real.csv
```

Public labelled Bangla datasets you can use (check each one's licence first):
- [Bangalabarta: Bangla spam/smishing SMS dataset](https://data.mendeley.com/datasets/jfkfbw3gzh)
- [Financial scams detection dataset (Bangla + English)](https://data.mendeley.com/datasets/znsk27yk3h/2)

## Roadmap

- [ ] Train on real labelled Bangla scam messages; add a BanglaBERT model (`pip install -e ".[transformer]"`)
- [ ] iOS demo app (SwiftUI) showing the pause screen in a generic wallet send flow
- [ ] Fraud-team dashboard with the mule-ring network map
- [ ] Persist history and reports (PostgreSQL) instead of memory

## License

MIT
