<p align="center">
  <img src="docs/assets/hero.svg" width="100%" alt="Sentra: three payments pass through Sentra's check. One is allowed, one gets a warning, one is put on hold.">
</p>

<p align="center">
  <a href="https://github.com/hasanhimel/sentra/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/hasanhimel/sentra/ci.yml?branch=main&style=flat-square&label=tests&color=0a0a0a&labelColor=525252" alt="Tests"></a>
  <img src="https://img.shields.io/badge/python-3.10%2B-0a0a0a?style=flat-square&logo=python&logoColor=white&labelColor=525252" alt="Python 3.10+">
  <img src="https://img.shields.io/badge/FastAPI-0a0a0a?style=flat-square&logo=fastapi&logoColor=white" alt="FastAPI">
  <img src="https://img.shields.io/badge/Docker-ready-0a0a0a?style=flat-square&logo=docker&logoColor=white&labelColor=525252" alt="Docker ready">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-0a0a0a?style=flat-square&labelColor=525252" alt="MIT license"></a>
</p>

<p align="center">
  <b>Sentra checks a mobile-money payment before it is confirmed</b> and decides: <b>allow</b>, <b>warn</b> or <b>hold</b>.<br>
  Every decision comes with plain reasons in বাংলা and English.
</p>

<p align="center">
  <a href="#the-problem">The problem</a> ·
  <a href="#see-it-work">See it work</a> ·
  <a href="#how-it-works">How it works</a> ·
  <a href="#who-it-serves">Who it serves</a> ·
  <a href="#platforms">Platforms</a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="#api">API</a> ·
  <a href="#roadmap">Roadmap</a>
</p>

---

## The problem

In Bangladesh and other mobile-money markets, most fraud is not hacking. It is a phone call:

> *"Bhai, I sent money to your number by mistake. Please send it back."*

The victim sends the money, and the scammer cashes it out at an agent within minutes. Most fraud tools act **after** the complaint, when the money is already gone.

Sentra acts in the few seconds **before** the customer taps *Confirm*, which is the only moment the money can still be saved.

| Decision | When | What the customer sees |
|:--|:--|:--|
| ○ **allow** | risk below 0.35 | Nothing. The payment goes through. |
| ◐ **warn** | risk 0.35 to 0.70 | A pause screen with the specific reasons. They can still go ahead. |
| ● **hold** | risk 0.70 or more | A 60-minute cooling-off period with a *Cancel* button. The money stays in their wallet. |

The customer always stays in control: a warning can be overridden, and a hold can be cancelled.

## See it work

<p align="center">
  <img src="docs/assets/pause-screen.svg" width="100%" alt="An iPhone with a generic wallet app: sending 15,000 taka to a new number during a call. Sentra shows four reasons in Bangla and English, and the risk adds up to 0.905, so the payment is held for 60 minutes.">
</p>

The reasons, weights and risk score in this animation are the API's real output for this payment. You can reproduce it with the [example](#example) below. The iPhone screens are a generic mock-up, not any provider's app.

## How it works

<p align="center">
  <img src="docs/assets/how-it-works.svg" width="100%" alt="Five inputs feed the risk engine: payment request, sender history, scam reports, the message behind the payment (through the scam-message detector) and the transaction network (through mule detection). The engine returns allow, warn or hold.">
</p>

Sentra has three parts, and each one can be used on its own.

### 1. Payment risk engine · [`sentra/risk.py`](sentra/risk.py)

Each warning sign adds risk **independently** (a noisy-OR), so the final score always breaks down into the reasons behind it:

```
risk = 1 − (1 − w₁)(1 − w₂) … (1 − wₙ)
```

| Reason code | Fires when | Weight |
|:--|:--|:--|
| `NEW_RECIPIENT` | The sender has never paid this number | 0.15 |
| `ON_CALL` | The sender is on a phone call right now | 0.45 to a new number, 0.20 otherwise |
| `UNUSUAL_AMOUNT` | The amount is far above what this sender usually sends (needs 3+ past payments) | up to 0.35 |
| `REPORTED` | Other people reported this number (one report per person counts) | 0.30 + 0.12 per report, max 0.90 |
| `NEW_ACCOUNT` | The receiving account is less than 30 days old | 0.20 |
| `MULE_PATTERN` | The receiving account behaves like a mule (see part 3) | 0.6 × mule score |
| `SCAM_MESSAGE` | The SMS or chat that asked for the money looks like a scam (see part 2) | 0.6 × scam probability |

Being on a call doesn't block a payment by itself. It's one reason among several, and it only counts strongly together with a new number, because that combination is the classic setup.

### 2. Bangla scam-message detector · [`sentra/messages.py`](sentra/messages.py)

It reads the message that led to the payment, in **Bangla, English or Banglish**.

- **A character n-gram model** (TF-IDF + logistic regression). Banglish has no fixed spelling (*vul / bhul / vhul*), so it reads pieces of words rather than whole words.
- **Eight named scam signals**, so the warning can say *why*, not just give a score:

| Signal | Example it catches |
|:--|:--|
| `SENT_BY_MISTAKE` | ভুল করে টাকা চলে গেছে · *bhul kore taka chole gese* |
| `ASKS_RETURN` | ফেরত দিন · *send it back* |
| `ASKS_SECRET` | Asks for a PIN or OTP |
| `ACCOUNT_THREAT` | একাউন্ট বন্ধ হয়ে যাবে · *your account will be blocked* |
| `PRIZE_FEE` | লটারি জিতেছেন, pay a fee to claim it |
| `GUARANTEED_PROFIT` | ঘরে বসে, earn Tk 2,000 daily |
| `URGENCY_SECRECY` | Urgent, don't tell anyone |
| `IMPERSONATION` | এজেন্ট বলছি · *customer care theke bolchi* |

The two are blended (60% model, 40% signals), and a strong signal is never averaged away. Real warnings from a provider, such as *"আপনার OTP কাউকে দেবেন না"* ("never give your OTP to anyone"), are recognised and are **not** flagged.

### 3. Mule-ring detection · [`sentra/graph.py`](sentra/graph.py)

<p align="center">
  <img src="docs/assets/mule-rings.svg" width="100%" alt="Money from many tricked people flows into three mule accounts, then to a collector and a cash-out agent. Sentra outlines the four linked accounts as one ring. A busy shop with many payers that keeps its money is not flagged.">
</p>

Scam money has a shape. Mule accounts collect from many strangers and pass the money on within minutes. Each account is scored on three behaviours:

```
mule score = 0.45 × fan-in  +  0.30 × pass-through  +  0.25 × speed
```

Accounts scoring 0.6 or higher are flagged. Flagged accounts that send money to each other, plus the collectors they feed, are grouped into **rings**, so a fraud team can block a whole ring at once instead of one number at a time. A busy shop also gets money from many people, but it keeps the money, so it is not flagged.

## Example

Load a simulated transaction network, then check a payment to one of the mule accounts it finds:

```bash
curl -s -X POST localhost:8000/v1/demo/mule-scan > /dev/null

curl -s localhost:8000/v1/payments/check -H 'content-type: application/json' -d '{
  "sender": "me", "recipient": "X013", "amount": 15000, "on_call": true,
  "prompt_message": "ভাই ভুল করে আপনার নাম্বারে টাকা চলে গেছে, ফেরত দিন"
}'
```

```json
{
  "action": "hold",
  "risk": 0.905,
  "cooling_off_minutes": 60,
  "reasons": [
    { "code": "MULE_PATTERN",  "weight": 0.581, "en": "This account receives money from many strangers and moves it out fast", "bn": "এই একাউন্ট অনেক অপরিচিত মানুষের কাছ থেকে টাকা নিয়ে দ্রুত সরিয়ে ফেলে" },
    { "code": "SCAM_MESSAGE",  "weight": 0.517, "en": "The message asking for this payment looks like a scam: claims money was sent to you by mistake", "bn": "যে মেসেজের কারণে টাকা পাঠাচ্ছেন সেটি প্রতারণার মতো: ভুল করে টাকা পাঠানোর দাবি করছে" },
    { "code": "ON_CALL",       "weight": 0.45,  "en": "You are on a phone call right now", "bn": "আপনি এখন ফোন কলে আছেন" },
    { "code": "NEW_RECIPIENT", "weight": 0.15,  "en": "You have never sent money to this number", "bn": "এই নম্বরে আগে কখনো টাকা পাঠাননি" }
  ]
}
```

Checking a message on its own (Banglish):

```bash
curl -s localhost:8000/v1/messages/check -H 'content-type: application/json' \
  -d '{"text": "Apnar account block hoye jabe. Ekhoni OTP code ta bolen"}'
```

```json
{
  "scam_probability": 0.8675,
  "is_scam": true,
  "signals": [
    { "code": "ASKS_SECRET",    "reason_en": "Asks for your PIN or one-time code",       "reason_bn": "আপনার পিন বা OTP কোড চাইছে" },
    { "code": "ACCOUNT_THREAT", "reason_en": "Threatens to block or close your account", "reason_bn": "একাউন্ট বন্ধ বা ব্লক করার ভয় দেখাচ্ছে" }
  ]
}
```

## Who it serves

| Who | How they would use Sentra |
|:--|:--|
| **Mobile financial services (MFS) and wallet apps** | Call `/v1/payments/check` before the confirm screen, and show the pause or hold screen with the reasons it returns. |
| **Banks and payment apps** that send money to wallets | The same pre-payment check on transfers out to wallet numbers. |
| **Fraud and risk teams** | Run mule detection over transaction data to get ranked accounts and whole rings to block, not single numbers. |
| **Customer care** | One-tap scam reports feed straight into the next customer's risk check. |
| **Telecom and SMS teams** | Score inbound SMS with `/v1/messages/check` to spot scam campaigns in Bangla and Banglish. |
| **Researchers and students** | A working, tested baseline for Bangla scam-message detection that you can retrain on real data with one command. |

It is built for Bangladesh (Bangla, Banglish, ৳), but the same pattern (phone-call social engineering plus fast mule cash-out) appears in mobile-money markets across South Asia and Africa. Only the message signals are language-specific.

### Where it fits in a payment

```mermaid
%%{init: {"theme": "neutral"}}%%
sequenceDiagram
    autonumber
    actor C as Customer
    participant W as Wallet app
    participant S as Sentra API
    C->>W: Enters number and amount, taps Send
    W->>S: POST /v1/payments/check
    S-->>W: action + risk + reasons (bn, en)
    alt allow
        W->>C: Normal confirm screen
    else warn
        W->>C: Pause screen with reasons. Go ahead or stop.
    else hold
        W->>C: 60-minute hold with a Cancel button
    end
    W->>S: POST /v1/payments/completed (once it goes through)
```

## Platforms

| Layer | Runs on |
|:--|:--|
| **API server** | Linux, macOS or Windows with Python 3.10+, or the included Docker image, which works on any container host. |
| **Client apps** | Anything that can make an HTTPS request: Android, iOS, web, or a backend service such as a USSD gateway. |
| **Interactive docs** | Swagger UI at `/docs` and ReDoc at `/redoc`, generated from the API. |

<details>
<summary><b>iOS (Swift) client</b></summary>

```swift
struct PaymentCheck: Encodable { let sender: String; let recipient: String; let amount: Double; let onCall: Bool }
struct Reason: Decodable { let code: String; let en: String; let bn: String }
struct Decision: Decodable { let action: String; let risk: Double; let reasons: [Reason] }

func checkPayment(_ check: PaymentCheck) async throws -> Decision {
    var request = URLRequest(url: URL(string: "https://your-sentra-host/v1/payments/check")!)
    request.httpMethod = "POST"
    request.setValue("application/json", forHTTPHeaderField: "Content-Type")
    let encoder = JSONEncoder()
    encoder.keyEncodingStrategy = .convertToSnakeCase   // onCall -> on_call
    request.httpBody = try encoder.encode(check)
    let (data, _) = try await URLSession.shared.data(for: request)
    return try JSONDecoder().decode(Decision.self, from: data)
}
```
</details>

<details>
<summary><b>Android (Kotlin, OkHttp) client</b></summary>

```kotlin
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONObject

private val client = OkHttpClient()

// Call from a background thread or coroutine (Dispatchers.IO).
fun checkPayment(sender: String, recipient: String, amount: Double, onCall: Boolean): JSONObject {
    val body = JSONObject()
        .put("sender", sender).put("recipient", recipient)
        .put("amount", amount).put("on_call", onCall)
        .toString().toRequestBody("application/json".toMediaType())
    val request = Request.Builder().url("https://your-sentra-host/v1/payments/check").post(body).build()
    client.newCall(request).execute().use { response -> return JSONObject(response.body!!.string()) }
}
```
</details>

**Integration tip:** give the check a short timeout (for example 300 ms) and let the payment go through normally if Sentra doesn't answer in time. A fraud check should never become the reason a real payment fails.

## Results so far

| Part | Result | Data |
|:--|:--|:--|
| Payment check | ~2.3 ms median, ~2.6 ms p95 per request | local, single process |
| Scam messages | F1 0.95 (precision 1.00, recall 0.91) on message templates the model never saw | synthetic seed data, GroupKFold by template |
| Mule rings | 6 / 6 planted rings recovered on 3 random seeds, account precision 0.88–1.00, recall 1.00 | simulated networks of ~10,000 transactions |

> [!IMPORTANT]
> Both datasets are **synthetic**, built from publicly reported scam scripts, because real wallet data is private. These numbers show the pipeline works end to end. They are **not** production accuracy. The next step is training on real labelled Bangla scam messages (see [Data](#data)).

## Quick start

With [uv](https://docs.astral.sh/uv/):

```bash
git clone https://github.com/hasanhimel/sentra.git && cd sentra
uv venv --python 3.11 && source .venv/bin/activate
uv pip install -e ".[dev]"
python scripts/train_message_model.py    # trains and evaluates the message model
python scripts/mule_report.py            # mule detection on a simulated network
pytest -q                                # 9 tests
uvicorn sentra.api:app --reload          # docs at http://127.0.0.1:8000/docs
```

With Docker (the message model is trained during the build, and the container runs as a non-root user):

```bash
docker build -t sentra .
docker run --rm -p 8000:8000 sentra
```

## API

| Endpoint | Purpose |
|:--|:--|
| `GET  /health` | Liveness, and whether the message model is loaded |
| `POST /v1/payments/check` | Decide allow / warn / hold before a payment |
| `POST /v1/payments/completed` | Record a finished payment, which builds the sender's normal pattern |
| `POST /v1/messages/check` | Score an SMS or chat message |
| `POST /v1/reports` | Report a scam number (one report per reporter per number) |
| `POST /v1/demo/mule-scan` | Run mule detection on a simulated network and load the scores |

Every input is validated with Pydantic: lengths, positive amounts and limits. Bad requests get a `422` with the field that failed.

## Privacy and security

- **Minimal data:** phone numbers, amounts and timestamps. Message text is used only if the customer chooses to share it.
- **Nothing leaves the server:** no third-party calls and no external model APIs, so it can run inside a provider's own network.
- **Current limits:** history and reports live in memory, and the API has no authentication yet. Before production, put it behind the provider's gateway (mTLS or API keys) and move state to a database (see [Roadmap](#roadmap)).

## Project layout

```
sentra/
├── sentra/
│   ├── risk.py            # payment risk engine (noisy-OR, reasons in bn + en)
│   ├── messages.py        # scam-message detector (char n-grams + named signals)
│   ├── graph.py           # mule scoring and ring detection (NetworkX)
│   ├── simulate.py        # simulated transaction network with planted rings
│   ├── synth_messages.py  # synthetic Bangla / English / Banglish messages
│   └── api.py             # FastAPI app
├── scripts/               # train_message_model.py, mule_report.py
├── tests/                 # pytest, run in CI on every push
├── docs/assets/           # the animated diagrams in this README
└── Dockerfile
```

## Data

To train on real messages, put a CSV with `text,label` columns (1 = scam) at `data/real.csv` and run:

```bash
python scripts/train_message_model.py --csv data/real.csv
```

Public labelled Bangla datasets you can use (check each one's licence first):

- [Bangalabarta: Bangla spam/smishing SMS dataset](https://data.mendeley.com/datasets/jfkfbw3gzh)
- [Financial scams detection dataset (Bangla + English)](https://data.mendeley.com/datasets/znsk27yk3h/2)

## Roadmap

- [x] Payment risk engine with reasons in Bangla and English
- [x] Bangla / English / Banglish scam-message detector
- [x] Mule-account scoring and ring detection
- [x] HTTP API, tests, CI and Docker image
- [ ] Train on real labelled Bangla scam messages, and add a BanglaBERT model (`pip install -e ".[transformer]"`)
- [ ] iOS demo app (SwiftUI) showing the pause screen in a generic wallet send flow
- [ ] Fraud-team dashboard with the mule-ring network map
- [ ] Store history and reports in PostgreSQL, and add API authentication

## License

[MIT](LICENSE) © Himel Hasan
