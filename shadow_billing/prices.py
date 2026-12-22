"""Day-ahead price ingestion.

Source: Energy-Charts API (Fraunhofer ISE), which serves Bundesnetzagentur | SMARD.de
data under CC BY 4.0. Prices are wholesale day-ahead prices for the DE-LU bidding
zone in EUR/MWh. They are NOT end-customer prices: the tariff formulas add a
supplier markup, grid fees, levies, tax and VAT on top.
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

API_URL = "https://api.energy-charts.info/price"
TZ = "Europe/Berlin"


def fetch_day_ahead(year: int, month: int, bzn: str = "DE-LU") -> pd.DataFrame:
    """Download one calendar month (local time) of day-ahead prices, return hourly."""
    import requests  # only needed when fetching

    start = pd.Timestamp(year=year, month=month, day=1, tz=TZ)
    end = start + pd.offsets.MonthBegin(1)
    # The API takes dates; ask one day either side, then cut to the local month.
    params = {
        "bzn": bzn,
        "start": (start - pd.Timedelta(days=1)).strftime("%Y-%m-%d"),
        "end": (end + pd.Timedelta(days=1)).strftime("%Y-%m-%d"),
    }
    resp = requests.get(API_URL, params=params, timeout=60)
    resp.raise_for_status()
    payload = resp.json()
    raw = pd.DataFrame({"unix_seconds": payload["unix_seconds"], "price_eur_mwh": payload["price"]})
    raw["ts_utc"] = pd.to_datetime(raw["unix_seconds"], unit="s", utc=True)
    raw["ts_local"] = raw["ts_utc"].dt.tz_convert(TZ)
    raw = raw[(raw["ts_local"] >= start) & (raw["ts_local"] < end)].copy()
    hourly = to_hourly(raw)
    hourly.attrs["unit"] = payload.get("unit", "EUR / MWh")
    hourly.attrs["license_info"] = payload.get("license_info", "")
    return hourly


def to_hourly(raw: pd.DataFrame) -> pd.DataFrame:
    """Average to hourly resolution.

    Day-ahead moved from 60-min to 15-min products on 1 Oct 2025. For months
    before that the data is already hourly and this is a no-op; for later months
    the four quarter-hour prices of each hour are averaged (a simplification: a
    real dynamic tariff on 15-min meter data would bill per quarter-hour).
    """
    df = raw.copy()
    df["hour_utc"] = df["ts_utc"].dt.floor("h")
    out = df.groupby("hour_utc", as_index=False).agg(
        price_eur_mwh=("price_eur_mwh", "mean"), n_values=("price_eur_mwh", "size")
    )
    out["ts_local"] = out["hour_utc"].dt.tz_convert(TZ)
    return out[["hour_utc", "ts_local", "price_eur_mwh", "n_values"]]


def save_prices(df: pd.DataFrame, path: Path, meta: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False)
    path.with_suffix(".meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")


def load_prices(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path)
    df["hour_utc"] = pd.to_datetime(df["hour_utc"], utc=True)
    df["ts_local"] = df["hour_utc"].dt.tz_convert(TZ)
    df["spot_ct_kwh"] = df["price_eur_mwh"] / 10.0  # EUR/MWh -> ct/kWh
    return df.sort_values("hour_utc").reset_index(drop=True)
