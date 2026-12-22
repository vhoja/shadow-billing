"""Synthetic benchmark data for the fictional 'Stadtwerk Musterstadt'.

Creates:
  customers.csv               contract master (from the Stadtwerk's CRM)
  meter_readings.csv.gz       hourly meter data as delivered, with data-quality issues
  Stadtwerk_Abrechnung_*.xlsx the Stadtwerk's own Excel billing, with planted errors
  _answer_key.csv             which customers have which planted issue (never read by the engine)

The Excel amounts are calculated HERE with a separate, deliberately different
implementation (day-by-day sums, as a spreadsheet would do it). The engine in
billing.py never imports this module, so the reconciliation cannot simply
confirm its own assumptions.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from .prices import TZ

SEED = 42
N_CUSTOMERS = 350

BASE_WEEKDAY = [0.5, 0.4, 0.35, 0.35, 0.35, 0.45, 0.8, 1.2, 1.1, 0.9, 0.85, 0.9,
                1.0, 0.95, 0.9, 0.95, 1.1, 1.5, 1.8, 1.7, 1.5, 1.2, 0.9, 0.7]
BASE_WEEKEND = [0.6, 0.45, 0.4, 0.35, 0.35, 0.35, 0.45, 0.7, 1.1, 1.3, 1.3, 1.3,
                1.4, 1.2, 1.0, 1.0, 1.1, 1.4, 1.7, 1.7, 1.5, 1.2, 1.0, 0.8]
DYNAMIC_FAMILIES = {"DYN", "DYN_CAP", "HYBRID"}
PRICE_ADJUSTMENT_MARKUP_CT = 0.40  # markups raised on 1 Jan 2025
PRICE_ADJUSTMENT_FIX_CT = 1.20     # fixed prices raised on 1 Jan 2025


# --------------------------------------------------------------------------- customers
def make_customers(rng: np.random.Generator) -> pd.DataFrame:
    rows = []
    for i in range(N_CUSTOMERS):
        arch = rng.choice(["STANDARD", "EV", "HEAT_PUMP", "PV"], p=[0.55, 0.15, 0.15, 0.15])
        if arch in ("EV", "HEAT_PUMP"):
            fam = rng.choice(["FIX", "DYN", "DYN_CAP", "TOU", "HYBRID"], p=[0.20, 0.35, 0.20, 0.15, 0.10])
        else:
            fam = rng.choice(["FIX", "DYN", "DYN_CAP", "TOU", "HYBRID"], p=[0.50, 0.18, 0.10, 0.12, 0.10])
        c = {
            "customer_id": f"SW-{10001 + i}",
            "meter_id": f"DE00{rng.integers(10**9, 10**10)}",
            "archetype": arch,
            "grid_area": "NETZ_NORD" if rng.random() < 0.6 else "NETZ_SUED",
            "family": fam,
            "base_fee_eur": float(rng.choice([6.90, 7.90, 8.90, 9.90, 10.90, 12.90])),
            "energy_ct": np.nan, "markup_ct": np.nan, "cap_ct": np.nan,
            "ht_ct": np.nan, "nt_ct": np.nan, "ht_start": np.nan, "ht_end": np.nan, "fixed_share": np.nan,
            "energy_ct_prev": np.nan, "markup_ct_prev": np.nan,
        }
        if fam == "FIX":
            c["energy_ct"] = round(rng.uniform(16.5, 21.0), 2)
        elif fam == "DYN":
            c["markup_ct"] = round(rng.uniform(1.5, 3.2), 2)
        elif fam == "DYN_CAP":
            c["markup_ct"] = round(rng.uniform(1.8, 3.0), 2)
            c["cap_ct"] = float(rng.choice([18.0, 20.0, 22.0, 24.0]))
        elif fam == "TOU":
            c["ht_ct"] = round(rng.uniform(20.0, 23.0), 2)
            c["nt_ct"] = round(rng.uniform(13.5, 16.5), 2)
            c["ht_start"], c["ht_end"] = 6, 22
        elif fam == "HYBRID":
            c["fixed_share"] = float(rng.choice([0.5, 0.7]))
            c["energy_ct"] = round(rng.uniform(17.0, 20.0), 2)
            c["markup_ct"] = round(rng.uniform(1.5, 2.5), 2)
        # Price adjustment on 1 Jan 2025: the value valid in December is kept as history.
        if not np.isnan(c["markup_ct"]):
            c["markup_ct_prev"] = round(c["markup_ct"] - PRICE_ADJUSTMENT_MARKUP_CT, 2)
        if fam == "FIX":
            c["energy_ct_prev"] = round(c["energy_ct"] - PRICE_ADJUSTMENT_FIX_CT, 2)
        rows.append(c)
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------- consumption
def make_consumption(customers: pd.DataFrame, prices: pd.DataFrame, rng: np.random.Generator) -> pd.DataFrame:
    ts = prices["ts_local"]
    hours = ts.dt.hour.to_numpy()
    weekend = ts.dt.weekday.to_numpy() >= 5
    day = ts.dt.day.to_numpy()
    n_days = int(day.max())
    shape = np.where(weekend, np.array(BASE_WEEKEND)[hours], np.array(BASE_WEEKDAY)[hours])
    spot = prices["spot_ct_kwh"].to_numpy()

    # Daily mean temperature (synthetic), with a cold spell mid-month
    temp = 3 + 3 * np.sin(np.arange(n_days) / 4) - np.where((np.arange(n_days) >= 10) & (np.arange(n_days) <= 19), 6, 0)
    temp = temp + rng.normal(0, 1.5, n_days)

    out = []
    for c in customers.to_dict("records"):
        target = rng.uniform(1800, 4500) / 11.0  # February base household kWh
        load = shape * rng.lognormal(0, 0.25, len(shape))
        load = load / load.sum() * target

        if c["archetype"] == "EV":
            ev = np.zeros(len(load))
            smart = c["family"] in DYNAMIC_FAMILIES
            for d in range(1, n_days + 1):
                if rng.random() < 0.5:
                    kwh = rng.uniform(7, 14)
                    if smart:  # dynamic customers charge in the cheapest night hours
                        idx = np.where((day == d) & ((hours >= 0) & (hours < 7)))[0]
                        idx = idx[np.argsort(spot[idx])][:3]
                    else:      # plug in on arrival
                        start = np.where((day == d) & (hours == int(rng.integers(17, 20))))[0]
                        idx = np.arange(start[0], min(start[0] + 3, len(load))) if len(start) else np.array([], int)
                    if len(idx):
                        ev[idx] += kwh / len(idx)
            load = load + ev

        if c["archetype"] == "HEAT_PUMP":
            hp_day = np.clip(16 - temp, 0, None) * rng.uniform(1.4, 2.2)
            hp_shape = np.where((hours < 9) | (hours >= 17), 1.3, 0.7)
            hp = hp_day[day - 1] / 24 * hp_shape * rng.lognormal(0, 0.15, len(load))
            load = load + hp

        if c["archetype"] == "PV":
            kwp = rng.uniform(4, 10)
            sun = np.clip(np.sin((hours - 8) / 8 * np.pi), 0, None) * ((hours >= 8) & (hours <= 16))
            cloud = rng.uniform(0.1, 1.0, n_days)[day - 1]
            load = np.clip(load - kwp * 0.25 * sun * cloud, 0.02, None)

        out.append(pd.DataFrame({
            "customer_id": c["customer_id"],
            "ts_utc": prices["hour_utc"].dt.strftime("%Y-%m-%dT%H:%M:%SZ").to_numpy(),
            "kwh": np.round(load, 3),
        }))
    return pd.concat(out, ignore_index=True)


# --------------------------------------------------------------------------- legacy Excel calc
def _legacy_energy_rate(c: dict, spot: float, ts_local: pd.Timestamp, ht_window=None) -> float:
    fam = c["family"]
    if fam == "FIX":
        return c["energy_ct"]
    if fam == "DYN":
        return spot + c["markup_ct"]
    if fam == "DYN_CAP":
        v = spot + c["markup_ct"]
        return v if c.get("_cap_off") else min(v, c["cap_ct"])
    if fam == "TOU":
        start, end = ht_window or (c["ht_start"], c["ht_end"])
        is_ht = ts_local.weekday() < 5 and start <= ts_local.hour < end
        return c["ht_ct"] if is_ht else c["nt_ct"]
    if fam == "HYBRID":
        return c["fixed_share"] * c["energy_ct"] + (1 - c["fixed_share"]) * (spot + c["markup_ct"])
    raise ValueError(fam)


def legacy_invoice(c: dict, rows: pd.DataFrame, reg: dict, vat_rate: float, grid_area: str, ht_window=None) -> dict:
    """How the Stadtwerk's Excel computes a bill: one sum per day, then a monthly total."""
    area = reg["grid_areas"][grid_area]
    levies = sum(reg["levies_and_tax_ct_per_kwh"].values())
    energy_days = []
    kwh_total = 0.0
    for _, day_rows in rows.groupby(rows["ts_local"].dt.date):
        cost_ct = 0.0
        for r in day_rows.itertuples():
            cost_ct += r.kwh * _legacy_energy_rate(c, r.spot_ct_kwh, r.ts_local, ht_window)
            kwh_total += r.kwh
        energy_days.append(round(cost_ct / 100, 2))  # the spreadsheet rounds each day
    inv = {
        "Verbrauch_kWh": round(kwh_total, 3),
        "Energie_EUR": round(sum(energy_days), 2),
        "Grundpreis_EUR": round(c["base_fee_eur"], 2),
        "Messstellenbetrieb_EUR": round(reg["metering_eur_per_month"], 2),
        "Netzentgelt_EUR": round(kwh_total * area["grid_energy_ct_per_kwh"] / 100 + area["grid_base_eur_per_month"], 2),
        "Konzessionsabgabe_EUR": round(kwh_total * area["concession_ct_per_kwh"] / 100, 2),
        "Steuern_Umlagen_EUR": round(kwh_total * levies / 100, 2),
    }
    net = round(sum(v for k, v in inv.items() if k.endswith("_EUR")), 2)
    vat = round(net * vat_rate, 2)
    inv.update({"Netto_EUR": net, "MwSt_EUR": vat, "Brutto_EUR": round(net + vat, 2)})
    return inv


# --------------------------------------------------------------------------- planting
PLAN = [
    # (planted issue, expected class, how many, eligible families or None)
    ("duplicate_readings", "DUPLICATE_READINGS", 3, None),
    ("meter_gap", "DATA_GAP", 4, None),
    ("negative_reading", "INVALID_READING", 2, None),
    ("old_markup", "OUTDATED_PRICE_PARAMETER", 5, {"DYN", "DYN_CAP", "HYBRID"}),
    ("wrong_tariff", "WRONG_TARIFF", 3, {"DYN", "DYN_CAP"}),
    ("cap_ignored", "CAP_NOT_APPLIED", 3, {"DYN_CAP"}),
    ("wrong_grid_area", "WRONG_GRID_AREA", 3, None),
    ("base_fee_missing", "BASE_FEE_MISSING", 2, None),
    ("vat_16", "VAT_RATE_ERROR", 2, None),
    ("tou_window", "TOU_WINDOW_ERROR", 2, {"TOU"}),
    ("gross_overwritten", "EXCEL_ARITHMETIC", 1, None),
    ("manual_energy_edit", "UNEXPLAINED", 1, None),
]


def build(prices: pd.DataFrame, reg: dict, tariffs: dict, out_dir: Path) -> dict:
    rng = np.random.default_rng(SEED)
    customers = make_customers(rng)
    true_meter = make_consumption(customers, prices, rng)

    # assign planted issues to distinct customers
    available = list(customers["customer_id"])
    rng.shuffle(available)
    fam_of = dict(zip(customers["customer_id"], customers["family"]))
    assignment = {}
    # cap_ignored only makes sense where the cap actually binds: pick the customers with most energy above it
    px = prices.assign(ts_utc=prices["hour_utc"].dt.strftime("%Y-%m-%dT%H:%M:%SZ")).set_index("ts_utc")["spot_ct_kwh"]
    capped = customers[customers["family"] == "DYN_CAP"]
    above = {}
    for c in capped.to_dict("records"):
        m = true_meter[true_meter["customer_id"] == c["customer_id"]]
        excess = (m["ts_utc"].map(px) + c["markup_ct"] - c["cap_ct"]).clip(lower=0)
        above[c["customer_id"]] = float((excess * m["kwh"]).sum())
    n_cap = next(n for issue, _, n, _ in PLAN if issue == "cap_ignored")
    for cid in sorted(above, key=above.get, reverse=True)[:n_cap]:
        assignment[cid] = ("cap_ignored", "CAP_NOT_APPLIED")
    for issue, cls, n, fams in PLAN:
        if issue == "cap_ignored":
            continue
        picked = [cid for cid in available if (fams is None or fam_of[cid] in fams) and cid not in assignment][:n]
        for cid in picked:
            assignment[cid] = (issue, cls)

    # meter data as delivered to the engine (with data-quality issues)
    meter_raw = true_meter.copy()
    extra = []
    for cid, (issue, _) in assignment.items():
        idx = meter_raw.index[meter_raw["customer_id"] == cid]
        if issue == "duplicate_readings":
            extra.append(meter_raw.loc[rng.choice(idx, size=int(rng.integers(8, 20)), replace=False)])
        elif issue == "meter_gap":
            start = int(rng.integers(0, len(idx) - 40))
            meter_raw = meter_raw.drop(idx[start:start + int(rng.integers(12, 36))])
        elif issue == "negative_reading":
            pos = rng.choice(idx, size=2, replace=False)
            meter_raw.loc[pos, "kwh"] = -meter_raw.loc[pos, "kwh"] * 25
    if extra:
        meter_raw = pd.concat([meter_raw] + extra).sort_values(["customer_id", "ts_utc"], kind="stable")

    # Stadtwerk Excel
    spot = prices.set_index(prices["hour_utc"].dt.strftime("%Y-%m-%dT%H:%M:%SZ"))
    vat = reg["vat_rate"]
    default = tariffs["default_tariff"]
    excel_rows, key_rows = [], []
    true_groups = dict(tuple(true_meter.groupby("customer_id")))
    raw_groups = dict(tuple(meter_raw.groupby("customer_id")))
    for c in customers.to_dict("records"):
        cid = c["customer_id"]
        issue, cls = assignment.get(cid, (None, "OK"))
        # Excel normally bills the Stadtwerk's own complete readings; for duplicates and
        # negatives it imported the same faulty export the engine receives.
        src = raw_groups[cid] if issue in ("duplicate_readings", "negative_reading") else true_groups[cid]
        rows = src.join(spot[["spot_ct_kwh", "ts_local"]], on="ts_utc")
        cc, grid, rate, window = dict(c), c["grid_area"], vat, None
        if issue == "old_markup":
            cc["markup_ct"] = c["markup_ct_prev"]  # Excel still on the December price
        elif issue == "wrong_tariff":
            cc.update({"family": "FIX", "energy_ct": default["energy_ct"], "base_fee_eur": default["base_fee_eur"]})
        elif issue == "cap_ignored":
            cc["_cap_off"] = True
        elif issue == "wrong_grid_area":
            grid = "NETZ_SUED" if grid == "NETZ_NORD" else "NETZ_NORD"
        elif issue == "base_fee_missing":
            cc["base_fee_eur"] = 0.0
        elif issue == "vat_16":
            rate = 0.16
        elif issue == "tou_window":
            window = (7, 21)
        inv = legacy_invoice(cc, rows, reg, rate, grid, window)
        if issue == "gross_overwritten":
            inv["Brutto_EUR"] = round(inv["Brutto_EUR"] + 12.34, 2)
        elif issue == "manual_energy_edit":
            inv["Energie_EUR"] = round(inv["Energie_EUR"] + 7.50, 2)
            inv["Netto_EUR"] = round(inv["Netto_EUR"] + 7.50, 2)
            inv["MwSt_EUR"] = round(inv["Netto_EUR"] * vat, 2)
            inv["Brutto_EUR"] = round(inv["Netto_EUR"] + inv["MwSt_EUR"], 2)
        excel_rows.append({"Kundennummer": cid, "Tarif": cc["family"], **inv})
        if issue:
            key_rows.append({"customer_id": cid, "planted_issue": issue, "expected_class": cls})

    out_dir.mkdir(parents=True, exist_ok=True)
    customers.to_csv(out_dir / "customers.csv", index=False)
    meter_raw.to_csv(out_dir / "meter_readings.csv.gz", index=False, compression="gzip")
    excel = pd.DataFrame(excel_rows)
    period = prices["ts_local"].iloc[0].strftime("%Y-%m")
    with pd.ExcelWriter(out_dir / f"Stadtwerk_Abrechnung_{period}.xlsx", engine="openpyxl") as xw:
        excel.to_excel(xw, sheet_name="Abrechnung", index=False)
    pd.DataFrame(key_rows).to_csv(out_dir / "_answer_key.csv", index=False)
    return {"customers": len(customers), "planted": len(key_rows), "meter_rows": len(meter_raw)}
