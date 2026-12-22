"""Step 3: independent check of the reconciliation against the hidden answer key.

The engine never reads data/_answer_key.csv. This script compares what the tool
found with what was planted: found, correctly classified, missed, false alarms.

    python scripts/score_benchmark.py
"""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from shadow_billing.pipeline import DATA_DIR, run  # noqa: E402


def score(result: pd.DataFrame, key: pd.DataFrame) -> tuple[dict, pd.DataFrame]:
    merged = result[["customer_id", "class"]].merge(key, on="customer_id", how="left")
    merged["expected_class"] = merged["expected_class"].fillna("OK")
    planted = merged[merged["expected_class"] != "OK"]
    flagged = merged[merged["class"] != "OK"]
    stats = {
        "customers": len(merged),
        "planted": len(planted),
        "flagged": len(flagged),
        "found": int((planted["class"] != "OK").sum()),
        "correct_class": int((planted["class"] == planted["expected_class"]).sum()),
        "missed": int((planted["class"] == "OK").sum()),
        "false_alarms": int(((merged["expected_class"] == "OK") & (merged["class"] != "OK")).sum()),
    }
    mismatches = merged[merged["class"] != merged["expected_class"]]
    return stats, mismatches


if __name__ == "__main__":
    out = run()
    stats, mism = score(out["result"], pd.read_csv(DATA_DIR / "_answer_key.csv"))
    for k, v in stats.items():
        print(f"{k:>14}: {v}")
    if len(mism):
        print("\nMismatches:")
        print(mism.to_string(index=False))
