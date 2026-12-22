"""Step 1: download real day-ahead prices (DE-LU) for the billing month.

Run on your own machine (needs internet):
    python scripts/fetch_prices.py
"""
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from shadow_billing.pipeline import PERIOD, price_file  # noqa: E402
from shadow_billing.prices import fetch_day_ahead, save_prices  # noqa: E402

year, month = map(int, PERIOD.split("-"))
df = fetch_day_ahead(year, month)
expected = df["ts_local"].dt.days_in_month.iloc[0] * 24
meta = {
    "source": "Energy-Charts API (Fraunhofer ISE), https://api.energy-charts.info/price",
    "data_owner": "Bundesnetzagentur | SMARD.de",
    "license": "CC BY 4.0",
    "bidding_zone": "DE-LU",
    "unit": df.attrs.get("unit", "EUR / MWh"),
    "period_local": PERIOD,
    "timezone": "Europe/Berlin",
    "hours": int(len(df)),
    "expected_hours": int(expected),
    "values_per_hour": sorted(df["n_values"].unique().tolist()),
    "fetched_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    "note": "Wholesale day-ahead prices, not end-customer prices.",
}
save_prices(df, price_file(), meta)
print(f"Saved {len(df)} hourly prices to {price_file()} (expected {expected}).")
print(f"Min {df['price_eur_mwh'].min():.2f} / mean {df['price_eur_mwh'].mean():.2f} / max {df['price_eur_mwh'].max():.2f} EUR/MWh")
if len(df) != expected:
    print("WARNING: hour count does not match the calendar month. Check the data before continuing.")
