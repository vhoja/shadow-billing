"""End-to-end run: load inputs -> validate -> bill -> reconcile."""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from .billing import Config, bill_all
from .prices import load_prices
from .reconcile import reconcile
from .validate import validate

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"
DATA_DIR = ROOT / "data"
PERIOD = "2025-02"


def price_file(data_dir: Path = DATA_DIR, period: str = PERIOD) -> Path:
    return data_dir / f"prices_DE-LU_{period}.csv"


def run(data_dir: Path = DATA_DIR, config_dir: Path = CONFIG_DIR, period: str = PERIOD) -> dict:
    cfg = Config.load(config_dir)
    prices = load_prices(price_file(data_dir, period))
    contracts = pd.read_csv(data_dir / "customers.csv")
    meter_raw = pd.read_csv(data_dir / "meter_readings.csv.gz")
    excel = pd.read_excel(data_dir / f"Stadtwerk_Abrechnung_{period}.xlsx", sheet_name="Abrechnung")

    meter_clean, dq = validate(meter_raw, prices["hour_utc"])
    bills = bill_all(contracts, meter_clean, prices, cfg)
    result = reconcile(contracts, bills, excel, meter_clean, meter_raw, dq, prices, cfg)
    return {
        "cfg": cfg, "prices": prices, "contracts": contracts, "meter_raw": meter_raw,
        "meter_clean": meter_clean, "dq": dq, "bills": bills, "excel": excel, "result": result,
    }
