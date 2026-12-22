"""Reconciliation: engine bill vs Stadtwerk Excel, with a root cause per deviation.

For every customer outside tolerance the engine re-bills under alternative
assumptions ("what if the Excel ignored the cap?") and keeps the hypothesis that
reproduces the Excel amount. A deviation is only labelled with a cause when that
cause, recomputed, explains the Excel figure; otherwise it is UNEXPLAINED and
goes to a person.
"""
from __future__ import annotations

import pandas as pd

from .billing import Config, bill_customer

TOL_LINE_EUR = 0.20   # per invoice line
TOL_GROSS_EUR = 0.25  # per invoice; covers the Excel's day-by-day rounding

EXCEL_TO_ENGINE = {
    "Verbrauch_kWh": "kwh", "Energie_EUR": "energy_eur", "Grundpreis_EUR": "base_fee_eur",
    "Messstellenbetrieb_EUR": "metering_eur", "Netzentgelt_EUR": "grid_eur",
    "Konzessionsabgabe_EUR": "concession_eur", "Steuern_Umlagen_EUR": "levies_tax_eur",
    "Netto_EUR": "net_eur", "MwSt_EUR": "vat_eur", "Brutto_EUR": "gross_eur",
}

CLASS_INFO = {
    "OK": ("Matches", "No action."),
    "DUPLICATE_READINGS": ("Meter data: duplicate hours",
                           "Deduplicate meter imports on (meter, timestamp) before any billing run."),
    "DATA_GAP": ("Meter data: missing hours",
                 "Block release until gaps are filled with a documented substitute value; alert the metering operator."),
    "INVALID_READING": ("Meter data: invalid (negative) values",
                        "Plausibility check on import; reject negative import values and request a correction."),
    "VOLUME_MISMATCH": ("Billed volume differs from meter data",
                        "Bill only from validated meter data; never from manually typed totals."),
    "OUTDATED_PRICE_PARAMETER": ("Outdated price parameter",
                                 "Keep contract parameters in one versioned source with valid-from dates; the bill reads them, nobody copies them."),
    "WRONG_TARIFF": ("Billed on the wrong tariff",
                     "Tariff assignment comes from the contract master, not from the spreadsheet row."),
    "CAP_NOT_APPLIED": ("Price cap not applied",
                        "Cap is part of the tariff family logic, tested once for every customer on that family."),
    "WRONG_GRID_AREA": ("Wrong grid area",
                        "Derive the grid area from the meter point (MaLo), not from a manual field."),
    "BASE_FEE_MISSING": ("Base fee missing",
                         "Fixed monthly items generated from the contract; a bill without them fails validation."),
    "VAT_RATE_ERROR": ("Wrong VAT rate",
                       "VAT rate as dated configuration, not a cell in an old template."),
    "TOU_WINDOW_ERROR": ("Wrong HT/NT time window",
                         "HT/NT windows are tariff parameters with valid-from dates, shared by all customers on the tariff."),
    "EXCEL_ARITHMETIC": ("Excel row does not add up",
                         "Totals are always derived from lines; overwritten totals are impossible in a system."),
    "MISSING_IN_EXCEL": ("Customer not billed in Excel", "Every active contract produces a bill or an explicit exception."),
    "UNEXPLAINED": ("Unexplained, needs review",
                    "Manual review; if a manual correction was intended, it must be a documented line item."),
}


def _close(a: float, b: float, tol: float) -> bool:
    return abs(a - b) <= tol


def _excel_lines(row: pd.Series) -> dict:
    return {eng: float(row[xl]) for xl, eng in EXCEL_TO_ENGINE.items()}


def classify(contract: dict, eng: dict, xl: dict, hours_clean: pd.DataFrame, hours_raw: pd.DataFrame,
             dq_checks: set, cfg: Config) -> tuple[str, str]:
    """Return (class, explanation)."""
    # 0. Is the Excel row internally consistent?
    line_sum = round(sum(v for k, v in xl.items() if k.endswith("_eur") and k not in ("net_eur", "vat_eur", "gross_eur")), 2)
    if not _close(line_sum, xl["net_eur"], 0.011) or not _close(xl["net_eur"] + xl["vat_eur"], xl["gross_eur"], 0.011):
        diff = round(xl["gross_eur"] - (xl["net_eur"] + xl["vat_eur"]), 2)
        return "EXCEL_ARITHMETIC", f"Excel gross is not net + VAT (off by {diff:+.2f} EUR): the total was overwritten."

    if _close(xl["gross_eur"], eng["gross_eur"], TOL_GROSS_EUR) and "MISSING_HOURS" not in dq_checks:
        return "OK", "Within tolerance."

    def matches(overrides=None, hours=hours_clean) -> tuple[bool, dict]:
        alt = bill_customer(contract, hours, cfg, overrides)
        return _close(alt["gross_eur"], xl["gross_eur"], TOL_GROSS_EUR), alt

    # 1. Volume
    if abs(xl["kwh"] - eng["kwh"]) > 0.5:
        raw_kwh = float(hours_raw["kwh"].sum())
        if "DUPLICATE_READINGS" in dq_checks and _close(raw_kwh, xl["kwh"], 0.5):
            return "DUPLICATE_READINGS", (f"Excel billed {xl['kwh']:.1f} kWh = the raw export including duplicate hours; "
                                          f"deduplicated meter data gives {eng['kwh']:.1f} kWh.")
        if "NEGATIVE_READING" in dq_checks and _close(raw_kwh, xl["kwh"], 0.5):
            return "INVALID_READING", (f"Excel billed {xl['kwh']:.1f} kWh including negative meter values; "
                                       f"with invalid values set to 0 it is {eng['kwh']:.1f} kWh.")
        if "MISSING_HOURS" in dq_checks and xl["kwh"] > eng["kwh"]:
            return "DATA_GAP", (f"Meter data has gaps: {eng['kwh']:.1f} kWh metered vs {xl['kwh']:.1f} kWh in Excel. "
                                "The engine cannot confirm the Excel volume until the gap is substituted.")
        return "VOLUME_MISMATCH", f"Excel volume {xl['kwh']:.1f} kWh vs meter data {eng['kwh']:.1f} kWh."
    if "MISSING_HOURS" in dq_checks:
        return "DATA_GAP", "Meter data incomplete; bill cannot be released yet."

    # 2. VAT only
    if _close(xl["net_eur"], eng["net_eur"], TOL_GROSS_EUR) and not _close(xl["vat_eur"], eng["vat_eur"], TOL_LINE_EUR):
        rate = xl["vat_eur"] / xl["net_eur"] if xl["net_eur"] else 0
        return "VAT_RATE_ERROR", f"Net matches, but Excel applied {rate:.0%} VAT instead of {cfg.regulated['vat_rate']:.0%}."

    # 3. Wrong tariff (Excel used the Stadtwerk's default fixed tariff)
    d = cfg.tariffs["default_tariff"]
    if contract["family"] != "FIX" or contract.get("energy_ct") != d["energy_ct"]:
        ok, _ = matches({"family": "FIX", "energy_ct": d["energy_ct"], "base_fee_eur": d["base_fee_eur"]})
        if ok:
            return "WRONG_TARIFF", (f"Contract is {contract['family']}, but Excel reproduces, within rounding, on the default "
                                    f"fixed tariff ({d['energy_ct']} ct/kWh, base fee {d['base_fee_eur']} EUR).")

    # 4. Base fee missing
    if xl["base_fee_eur"] == 0 and eng["base_fee_eur"] > 0:
        return "BASE_FEE_MISSING", f"Base fee of {eng['base_fee_eur']:.2f} EUR missing in Excel."

    # 5. Grid area
    if not _close(xl["grid_eur"], eng["grid_eur"], TOL_LINE_EUR) or not _close(xl["concession_eur"], eng["concession_eur"], TOL_LINE_EUR):
        for area in cfg.regulated["grid_areas"]:
            if area != contract["grid_area"]:
                ok, _ = matches({"grid_area": area})
                if ok:
                    return "WRONG_GRID_AREA", f"Contract grid area {contract['grid_area']}, Excel used {area}."

    # 6. Energy line
    if not _close(xl["energy_eur"], eng["energy_eur"], TOL_LINE_EUR):
        fam = contract["family"]
        if fam == "DYN_CAP":
            ok, _ = matches({"cap_ct": 1e9})
            if ok:
                return "CAP_NOT_APPLIED", f"Excel reproduces without the {contract['cap_ct']:.0f} ct/kWh cap."
        if fam == "TOU":
            for win in [(7, 21), (6, 21), (7, 22), (5, 22), (6, 23), (8, 20)]:
                ok, _ = matches({"ht_start": win[0], "ht_end": win[1]})
                if ok:
                    return "TOU_WINDOW_ERROR", (f"Excel used HT {win[0]:02d}-{win[1]:02d} h; contract says "
                                                f"{int(contract['ht_start']):02d}-{int(contract['ht_end']):02d} h.")
        # Outdated parameter: only values that really existed in the contract history count.
        for param in ("markup_ct", "energy_ct"):
            prev = contract.get(f"{param}_prev")
            if prev is not None and not pd.isna(prev):
                ok, _ = matches({param: float(prev)})
                if ok:
                    return "OUTDATED_PRICE_PARAMETER", (f"Excel reproduces with the previous {param} of {float(prev):.2f} ct/kWh "
                                                        f"(valid until 31 Dec); current contract value is {float(contract[param]):.2f}.")
        # No history match: report what value WOULD explain it, but do not claim a cause.
        param = "markup_ct" if fam in ("DYN", "DYN_CAP", "HYBRID") else ("energy_ct" if fam == "FIX" else None)
        if param:
            p0 = float(contract[param])
            e0 = bill_customer(contract, hours_clean, cfg)["energy_eur"]
            e1 = bill_customer(contract, hours_clean, cfg, {param: p0 + 1})["energy_eur"]
            if e1 != e0:
                implied = p0 + (xl["energy_eur"] - e0) / (e1 - e0)
                return "UNEXPLAINED", (f"Energy line differs by {xl['energy_eur'] - eng['energy_eur']:+.2f} EUR. It would match "
                                       f"{param} = {implied:.2f} ct/kWh, but that value is not in the contract history: "
                                       "likely a manual edit. Needs review.")

    return "UNEXPLAINED", (f"Excel {xl['gross_eur']:.2f} vs engine {eng['gross_eur']:.2f} EUR; "
                           "no tested hypothesis reproduces the Excel amount.")


def reconcile(contracts: pd.DataFrame, engine_bills: pd.DataFrame, excel: pd.DataFrame,
              meter_clean: pd.DataFrame, meter_raw: pd.DataFrame, dq_issues: pd.DataFrame,
              prices: pd.DataFrame, cfg: Config) -> pd.DataFrame:
    px = prices[["hour_utc", "ts_local", "spot_ct_kwh"]]
    clean = dict(tuple(meter_clean.merge(px, on="hour_utc", how="left").groupby("customer_id")))
    raw = meter_raw.copy()
    raw["hour_utc"] = pd.to_datetime(raw["ts_utc"], utc=True)
    raw = dict(tuple(raw.groupby("customer_id")))
    dq = dq_issues.groupby("customer_id")["check"].apply(set).to_dict()
    xl_by_id = excel.set_index("Kundennummer")
    eng_by_id = engine_bills.set_index("customer_id")

    rows = []
    for c in contracts.to_dict("records"):
        cid = c["customer_id"]
        eng = eng_by_id.loc[cid].to_dict()
        if cid not in xl_by_id.index:
            rows.append({"customer_id": cid, "class": "MISSING_IN_EXCEL", "explanation": "No Excel row.",
                         "engine_gross_eur": eng["gross_eur"], "excel_gross_eur": None, "delta_eur": None})
            continue
        xl = _excel_lines(xl_by_id.loc[cid])
        cls, why = classify(c, eng, xl, clean[cid], raw[cid], dq.get(cid, set()), cfg)
        rows.append({
            "customer_id": cid, "class": cls, "explanation": why,
            "engine_gross_eur": eng["gross_eur"], "excel_gross_eur": xl["gross_eur"],
            "delta_eur": round(xl["gross_eur"] - eng["gross_eur"], 2),
        })
    out = pd.DataFrame(rows)
    out["status"] = out["class"].map(lambda k: "OK" if k == "OK" else "DEVIATION")
    out["label"] = out["class"].map(lambda k: CLASS_INFO[k][0])
    out["prevention"] = out["class"].map(lambda k: CLASS_INFO[k][1])
    out["direction"] = out["delta_eur"].map(
        lambda d: "" if d is None or pd.isna(d) or abs(d) <= TOL_GROSS_EUR
        else ("Customer overbilled" if d > 0 else "Underbilled (revenue leak)"))
    return out
