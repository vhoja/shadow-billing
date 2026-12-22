"""Hand-calculated checks, independent of the generator.

Run:  python tests/test_billing.py     (or: python -m pytest tests)
"""
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from shadow_billing.billing import Config, bill_customer, money  # noqa: E402
from shadow_billing.validate import validate  # noqa: E402

CFG = Config.load(ROOT / "config")
# Monday 3 Feb 2025, local time 05:00, 06:00, 22:00
TS = pd.Series(pd.to_datetime(["2025-02-03 05:00", "2025-02-03 06:00", "2025-02-03 22:00"]).tz_localize("Europe/Berlin"))
HOURS = pd.DataFrame({"kwh": [1.0, 2.0, 0.5], "spot_ct_kwh": [10.0, 30.0, -2.0], "ts_local": TS})
BASE = {"customer_id": "T1", "grid_area": "NETZ_NORD", "base_fee_eur": 9.90}

# Shared by hand: 3.5 kWh -> grid 3.5*9.10/100 + 5.50 = 5.8185 -> 5.82
#                 concession 3.5*1.99/100 = 0.06965 -> 0.07
#                 levies+tax 3.5*(2.05+0.277+0.816+1.558)/100 = 0.164535 -> 0.16
#                 base fee 9.90, metering 2.50   => fixed part 18.45


def test_dynamic():
    # energy: 1*(10+2) + 2*(30+2) + 0.5*(-2+2) = 76 ct = 0.76
    b = bill_customer({**BASE, "family": "DYN", "markup_ct": 2.0}, HOURS, CFG)
    assert b["energy_eur"] == 0.76 and b["grid_eur"] == 5.82
    assert b["net_eur"] == 19.21 and b["vat_eur"] == 3.65 and b["gross_eur"] == 22.86, b


def test_cap():
    # energy: 1*12 + 2*min(32, 20) + 0.5*0 = 52 ct -> net 18.97, VAT 3.6043 -> 3.60
    b = bill_customer({**BASE, "family": "DYN_CAP", "markup_ct": 2.0, "cap_ct": 20.0}, HOURS, CFG)
    assert b["energy_eur"] == 0.52 and b["gross_eur"] == 22.57, b


def test_time_of_use():
    # 05h NT, 06h HT, 22h NT (window 6-22): 1*14 + 2*22 + 0.5*14 = 65 ct
    b = bill_customer({**BASE, "family": "TOU", "ht_ct": 22.0, "nt_ct": 14.0, "ht_start": 6, "ht_end": 22}, HOURS, CFG)
    assert b["energy_eur"] == 0.65, b


def test_half_up_rounding():
    assert money(0.125) == 0.13 and money(2.675) == 2.68 and money(-0.125) == -0.13


def test_validation():
    hours = pd.Series(pd.date_range("2025-02-01", periods=4, freq="h", tz="UTC"))
    raw = pd.DataFrame({
        "customer_id": ["A"] * 4,
        "ts_utc": [hours[0], hours[1], hours[1], hours[3]],   # hour 1 twice, hour 2 missing
        "kwh": [0.5, 0.4, 0.4, -3.0],                          # one negative
    })
    raw["ts_utc"] = raw["ts_utc"].dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    clean, issues = validate(raw, hours)
    assert set(issues["check"]) == {"DUPLICATE_READINGS", "MISSING_HOURS", "NEGATIVE_READING"}
    assert len(clean) == 3 and clean["kwh"].min() == 0


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print(f"ok  {name}")
    print("All checks passed.")
