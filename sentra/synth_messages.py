"""Synthetic scam and legitimate wallet messages in Bangla, English and Banglish.

This is seed data so the pipeline runs end to end. It is written from publicly
reported scam scripts, not from real customer messages. Train on a real labelled
dataset (see README, "Data") before trusting any accuracy number.
"""

from __future__ import annotations

import csv
import random
from pathlib import Path

SCAM_TEMPLATES = [
    # "Sent by mistake" reversal scam
    "ভাই, ভুল করে আপনার নাম্বারে {amt} টাকা চলে গেছে। দয়া করে {num} নাম্বারে ফেরত দিন।",
    "আপু আমি ভুলে আপনার একাউন্টে {amt} টাকা পাঠিয়ে ফেলেছি, প্লিজ টাকাটা {num} তে ফেরত পাঠান",
    "Bhai vul kore apnar number e {amt} taka chole gese, please {num} e ferot den",
    "Sorry brother, I sent {amt} Tk to your number by mistake. Kindly send it back to {num}.",
    # Fake "money received" SMS
    "Cash In Tk {amt}.00 from {num} successful. Balance Tk {bal}. TrxID {trx}. ভুল হলে ফেরত দিন {num2} নম্বরে",
    "You have received Tk {amt} from {num}. Ref: refund. Please return extra amount to {num2}.",
    # Account block / PIN / OTP phishing
    "আপনার একাউন্ট বন্ধ হয়ে যাবে। চালু রাখতে আপনার পিন নম্বর ও OTP এই নম্বরে পাঠান: {num}",
    "প্রিয় গ্রাহক, আপনার একাউন্ট আপডেট না করলে ২৪ ঘণ্টার মধ্যে ব্লক হবে। কোড বলুন {num}",
    "Dear customer your wallet will be blocked today. Share the verification code with our officer at {num}.",
    "Apnar account block hoye jabe. OTP code ta amake bolen, ami customer care theke bolchi {num}",
    "Your account KYC is pending. Send PIN to {num} to avoid suspension.",
    # Prize / lottery
    "অভিনন্দন! আপনি {amt} টাকার লটারি জিতেছেন। প্রসেসিং ফি {fee} টাকা পাঠান {num} নম্বরে।",
    "Congratulations! You won Tk {amt} in the Eid campaign. Pay Tk {fee} processing fee to {num} to claim.",
    "Ovinondon! Apni {amt} taka bonus jitechen. Claim korte {fee} taka send money koren {num} e",
    # Fake job / investment
    "ঘরে বসে দিনে {amt} টাকা আয় করুন। রেজিস্ট্রেশন ফি {fee} টাকা পাঠান {num} নম্বরে।",
    "Part-time job: earn Tk {amt} daily. Registration fee Tk {fee}, send to {num} now.",
    "Invest {fee} taka, 7 dine {amt} taka profit guaranteed! Send korun {num}",
    # Fake relative emergency
    "মা আমি বিপদে আছি, এই নাম্বারে তাড়াতাড়ি {amt} টাকা পাঠাও {num}, পরে সব বলবো",
    "Ami hospital e, emergency {amt} taka lagbe, ei number e pathao {num}. Kauke bolo na",
    "Dad my phone is broken, this is my new number. Send {amt} Tk urgently to {num}.",
    # Fake agent / officer
    "আমি এজেন্ট বলছি, আপনার ক্যাশ আউট ভুল হয়েছে। ঠিক করতে {amt} টাকা {num} এ পাঠান।",
    "Ami agent bolchi, apnar transaction atke gese. Thik korte {amt} taka pathan {num}",
]

LEGIT_TEMPLATES = [
    "Cash In Tk {amt}.00 from {num} successful. Fee Tk 0.00. Balance Tk {bal}. TrxID {trx}",
    "You have received Tk {amt}.00 from {num}. Fee Tk 0.00. Balance Tk {bal}. TrxID {trx}",
    "Payment Tk {amt}.00 to merchant successful. Balance Tk {bal}. TrxID {trx}",
    "Send Money Tk {amt}.00 to {num} successful. Fee Tk 5.00. Balance Tk {bal}. TrxID {trx}",
    "আপনার {amt} টাকার বিল পরিশোধ সফল হয়েছে। TrxID {trx}",
    "Your DPS installment of Tk {amt} has been received. Thank you.",
    "আপনার মোবাইল রিচার্জ {amt} টাকা সফল হয়েছে।",
    "Your OTP is {otp}. Do not share this code with anyone, including our staff.",
    "আপনার OTP {otp}। এই কোড কাউকে বলবেন না, কোম্পানির কর্মীকেও না।",
    "Bhai kal {amt} taka dibo, aaj ektu kom ase",
    "আম্মু, {amt} টাকা পাঠালাম, বাজার করে নিও।",
    "Ami {amt} taka pathalam, check kore janaio",
    "Sent you Tk {amt} for the dinner yesterday, thanks!",
    "আজকের মিটিং বিকাল ৪টায়, অফিসে চলে আসবেন।",
    "Tomar order ready, kal delivery hobe. Total {amt} taka.",
    "Your parcel will be delivered today. Please keep Tk {amt} cash ready.",
    "Salary of Tk {amt} has been credited to your account.",
    "ভাই, দোকানের বাকি {amt} টাকা আজকে দিয়ে দিলাম।",
    "Remittance of Tk {amt} received from abroad. Balance Tk {bal}. TrxID {trx}",
    "Reminder: your electricity bill of Tk {amt} is due on 15th.",
    "Ei mashe {amt} taka save korlam, valo lagtese",
    "Class kal 10 tay, notes gula pathiye dis",
]


def _fill(template: str, rng: random.Random) -> str:
    def number() -> str:
        return "01" + str(rng.choice([3, 4, 5, 6, 7, 8, 9])) + "".join(str(rng.randint(0, 9)) for _ in range(8))

    return template.format(
        amt=rng.choice([500, 1000, 1500, 2000, 2500, 3000, 5000, 7500, 10000, 15000, 25000]),
        fee=rng.choice([200, 300, 500, 1000, 1500]),
        bal=rng.randint(100, 90000),
        num=number(),
        num2=number(),
        trx="".join(rng.choice("ABCDEFGHJKLMNPQRSTUVWXYZ0123456789") for _ in range(10)),
        otp=rng.randint(100000, 999999),
    )


def generate(n_per_template: int = 12, seed: int = 7) -> list[tuple[str, int, int]]:
    """Return (text, label, template_id) rows; label 1 = scam, 0 = legitimate.

    template_id lets evaluation hold out whole templates, so the score measures
    generalisation to unseen wording instead of memorised templates.
    """
    rng = random.Random(seed)
    rows: list[tuple[str, int, int]] = []
    for i, tpl in enumerate(SCAM_TEMPLATES):
        rows += [(_fill(tpl, rng), 1, i) for _ in range(n_per_template)]
    offset = len(SCAM_TEMPLATES)
    for i, tpl in enumerate(LEGIT_TEMPLATES):
        rows += [(_fill(tpl, rng), 0, offset + i) for _ in range(n_per_template)]
    rng.shuffle(rows)
    return rows


def write_csv(path: Path, rows: list[tuple[str, int, int]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["text", "label", "template_id"])
        w.writerows(rows)
