"""Billing engine: hourly consumption x hourly price -> invoice lines per customer.

Product logic lives here (tariff families, regulated components, rounding).
Everything customer-specific comes in as configuration (contract parameters,
grid area). The engine never reads the Stadtwerk Excel.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import numpy as np
import pandas as pd

LINE_KEYS = [
    "kwh", "energy_eur", "base_fee_eur", "metering_eur", "grid_eur",
    "concession_eur", "levies_tax_eur", "net_eur", "vat_eur", "gross_eur",
]

LINE_LABELS = {
    "kwh": "Consumption (kWh)",
    "energy_eur": "Energy (supplier)",
    "base_fee_eur": "Base fee (supplier)",
    "metering_eur": "Metering",
    "grid_eur": "Grid fees",
    "concession_eur": "Concession fee",
    "levies_tax_eur": "Levies + electricity tax",
    "net_eur": "Net total",
    "vat_eur": "VAT",
    "gross_eur": "Gross total",
}


def money(x: float) -> float:
    """Commercial rounding to cents (half-up), as on a real invoice."""
    return float(Decimal(repr(float(x))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


@dataclass
class Config:
    regulated: dict
    tariffs: dict

    @classmethod
    def load(cls, config_dir: Path) -> "Config":
        reg = json.loads((config_dir / "regulated_components.json").read_text(encoding="utf-8"))
        tar = json.loads((config_dir / "tariff_families.json").read_text(encoding="utf-8"))
        return cls(regulated=reg, tariffs=tar)

    @property
    def levies_ct(self) -> float:
        return float(sum(self.regulated["levies_and_tax_ct_per_kwh"].values()))


def energy_price_ct(contract: dict, spot_ct: np.ndarray, ts_local: pd.Series) -> np.ndarray:
    """Supplier energy price per hour in ct/kWh for one contract."""
    fam = contract["family"]
    if fam == "FIX":
        return np.full(len(spot_ct), float(contract["energy_ct"]))
    if fam == "DYN":
        return spot_ct + float(contract["markup_ct"])
    if fam == "DYN_CAP":
        return np.minimum(spot_ct + float(contract["markup_ct"]), float(contract["cap_ct"]))
    if fam == "TOU":
        hour = ts_local.dt.hour.to_numpy()
        weekday = ts_local.dt.weekday.to_numpy() < 5
        ht = weekday & (hour >= int(contract["ht_start"])) & (hour < int(contract["ht_end"]))
        return np.where(ht, float(contract["ht_ct"]), float(contract["nt_ct"]))
    if fam == "HYBRID":
        s = float(contract["fixed_share"])
        return s * float(contract["energy_ct"]) + (1 - s) * (spot_ct + float(contract["markup_ct"]))
    raise ValueError(f"Unknown tariff family: {fam}")


def bill_customer(contract: dict, hours: pd.DataFrame, cfg: Config, overrides: dict | None = None) -> dict:
    """Bill one customer.

    hours: one row per metered hour with columns kwh, spot_ct_kwh, ts_local.
    overrides: optional changes to the contract or settings, used by the
    reconciliation to test hypotheses ("what if the cap was ignored?").
    """
    c = dict(contract)
    settings = {"vat_rate": cfg.regulated["vat_rate"], "grid_area": c["grid_area"]}
    if overrides:
        for k, v in overrides.items():
            (settings if k in settings else c)[k] = v

    kwh = hours["kwh"].to_numpy(dtype=float)
    price = energy_price_ct(c, hours["spot_ct_kwh"].to_numpy(dtype=float), hours["ts_local"])
    area = cfg.regulated["grid_areas"][settings["grid_area"]]
    total_kwh = float(kwh.sum())

    lines = {
        "kwh": round(total_kwh, 3),
        "energy_eur": money(float((kwh * price).sum()) / 100),
        "base_fee_eur": money(c["base_fee_eur"]),
        "metering_eur": money(cfg.regulated["metering_eur_per_month"]),
        "grid_eur": money(total_kwh * area["grid_energy_ct_per_kwh"] / 100 + area["grid_base_eur_per_month"]),
        "concession_eur": money(total_kwh * area["concession_ct_per_kwh"] / 100),
        "levies_tax_eur": money(total_kwh * cfg.levies_ct / 100),
    }
    net = money(sum(v for k, v in lines.items() if k.endswith("_eur")))
    vat = money(net * settings["vat_rate"])
    lines.update({"net_eur": net, "vat_eur": vat, "gross_eur": money(net + vat)})
    return lines


def hourly_detail(contract: dict, hours: pd.DataFrame) -> pd.DataFrame:
    """Per-hour view for the drill-down: consumption, spot, applied price, cost."""
    out = hours[["ts_local", "kwh", "spot_ct_kwh"]].copy()
    out["applied_ct_kwh"] = energy_price_ct(contract, out["spot_ct_kwh"].to_numpy(dtype=float), out["ts_local"])
    out["energy_cost_eur"] = out["kwh"] * out["applied_ct_kwh"] / 100
    return out


def bill_all(contracts: pd.DataFrame, meter: pd.DataFrame, prices: pd.DataFrame, cfg: Config) -> pd.DataFrame:
    """Bill every customer from validated meter data."""
    joined = meter.merge(prices[["hour_utc", "ts_local", "spot_ct_kwh"]], on="hour_utc", how="left")
    groups = dict(tuple(joined.groupby("customer_id")))
    rows = []
    for contract in contracts.to_dict("records"):
        hours = groups.get(contract["customer_id"])
        if hours is None:
            hours = joined.iloc[0:0]
        rows.append({"customer_id": contract["customer_id"], **bill_customer(contract, hours, cfg)})
    return pd.DataFrame(rows)
