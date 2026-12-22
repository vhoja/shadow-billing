"""Meter data validation, run before billing.

Checks per customer against the expected hours of the billing month:
duplicates, missing hours, negative values and implausible spikes.
Returns cleaned data (what the engine bills) and an issue list.
Nothing is billed silently: every correction is listed.
"""
from __future__ import annotations

import pandas as pd

MAX_KWH_PER_HOUR = 15.0  # above this a household reading is implausible


def validate(meter_raw: pd.DataFrame, expected_hours: pd.Series) -> tuple[pd.DataFrame, pd.DataFrame]:
    issues = []
    expected = set(expected_hours)
    n_expected = len(expected)

    df = meter_raw.copy()
    df["hour_utc"] = pd.to_datetime(df["ts_utc"], utc=True)

    # 1. Readings outside the billing month
    outside = ~df["hour_utc"].isin(expected)
    for cid, n in df[outside].groupby("customer_id").size().items():
        issues.append((cid, "OUT_OF_PERIOD", int(n), f"{n} readings outside the billing month were ignored", "warning"))
    df = df[~outside]

    # 2. Duplicate hours: keep the first reading
    dup = df.duplicated(["customer_id", "hour_utc"], keep="first")
    for cid, n in df[dup].groupby("customer_id").size().items():
        issues.append((cid, "DUPLICATE_READINGS", int(n), f"{n} hours delivered twice; second copy dropped", "error"))
    df = df[~dup]

    # 3. Negative readings: invalid for an import meter, set to 0
    neg = df["kwh"] < 0
    for cid, g in df[neg].groupby("customer_id"):
        issues.append((cid, "NEGATIVE_READING", len(g), f"{len(g)} negative values (min {g['kwh'].min():.2f} kWh) set to 0", "error"))
    df.loc[neg, "kwh"] = 0.0

    # 4. Spikes
    spike = df["kwh"] > MAX_KWH_PER_HOUR
    for cid, g in df[spike].groupby("customer_id"):
        issues.append((cid, "SPIKE", len(g), f"{len(g)} hours above {MAX_KWH_PER_HOUR} kWh (max {g['kwh'].max():.1f})", "warning"))

    # 5. Missing hours
    counts = df.groupby("customer_id").size()
    for cid in meter_raw["customer_id"].unique():
        n = int(counts.get(cid, 0))
        if n < n_expected:
            missing = n_expected - n
            issues.append((cid, "MISSING_HOURS", missing, f"{missing} of {n_expected} hours missing; bill needs a substitute value before release", "error"))

    issue_df = pd.DataFrame(issues, columns=["customer_id", "check", "count", "detail", "severity"])
    clean = df[["customer_id", "hour_utc", "kwh"]].reset_index(drop=True)
    return clean, issue_df
