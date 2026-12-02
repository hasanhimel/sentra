"""Train and evaluate the scam-message model.

Usage:
    python scripts/train_message_model.py                       # synthetic seed data
    python scripts/train_message_model.py --csv data/real.csv   # your own labelled CSV (text,label)

Evaluation holds out whole message templates (GroupKFold), so the score shows
how well the model handles wording it has never seen. A random split would
leak near-identical messages into the test set and overstate accuracy.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

from sklearn.metrics import f1_score, precision_score, recall_score
from sklearn.model_selection import GroupKFold, StratifiedKFold

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sentra.messages import MessageDetector  # noqa: E402
from sentra.synth_messages import generate, write_csv  # noqa: E402


def load_csv(path: Path) -> tuple[list[str], list[int], list[int] | None]:
    with path.open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    texts = [r["text"] for r in rows]
    labels = [int(r["label"]) for r in rows]
    groups = [int(r["template_id"]) for r in rows] if rows and "template_id" in rows[0] else None
    return texts, labels, groups


def evaluate(texts: list[str], labels: list[int], groups: list[int] | None) -> dict:
    preds_all, labels_all, model_only = [], [], []
    splitter = GroupKFold(n_splits=5) if groups else StratifiedKFold(n_splits=5, shuffle=True, random_state=0)
    split = splitter.split(texts, labels, groups) if groups else splitter.split(texts, labels)
    for train_idx, test_idx in split:
        det = MessageDetector().fit([texts[i] for i in train_idx], [labels[i] for i in train_idx])
        for i in test_idx:
            v = det.score(texts[i])
            preds_all.append(int(v.is_scam))
            model_only.append(int(v.model_probability >= 0.5))
            labels_all.append(labels[i])
    return {
        "split": "held-out templates (GroupKFold)" if groups else "stratified 5-fold",
        "n": len(labels_all),
        "combined": {
            "precision": round(precision_score(labels_all, preds_all), 3),
            "recall": round(recall_score(labels_all, preds_all), 3),
            "f1": round(f1_score(labels_all, preds_all), 3),
        },
        "model_only_f1": round(f1_score(labels_all, model_only), 3),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", type=Path, help="labelled CSV with text,label[,template_id]")
    args = ap.parse_args()

    if args.csv:
        texts, labels, groups = load_csv(args.csv)
        source = str(args.csv)
    else:
        path = ROOT / "data" / "messages_synthetic.csv"
        write_csv(path, generate())
        texts, labels, groups = load_csv(path)
        source = "synthetic seed data"

    report = {"source": source, **evaluate(texts, labels, groups)}
    print(json.dumps(report, indent=2, ensure_ascii=False))

    MessageDetector().fit(texts, labels).save()
    (ROOT / "models").mkdir(exist_ok=True)
    (ROOT / "models" / "message_report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False))
    print("saved models/message_model.joblib")


if __name__ == "__main__":
    main()
