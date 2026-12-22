"""Step 2: generate the fictional Stadtwerk dataset (needs the price file from step 1).

    python scripts/build_dataset.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from shadow_billing.billing import Config  # noqa: E402
from shadow_billing.generate import build  # noqa: E402
from shadow_billing.pipeline import CONFIG_DIR, DATA_DIR, price_file  # noqa: E402
from shadow_billing.prices import load_prices  # noqa: E402

pf = price_file()
if not pf.exists():
    sys.exit(f"Price file {pf} not found. Run scripts/fetch_prices.py first.")
cfg = Config.load(CONFIG_DIR)
stats = build(load_prices(pf), cfg.regulated, cfg.tariffs, DATA_DIR)
print(f"{stats['customers']} customers, {stats['meter_rows']} meter rows, {stats['planted']} planted issues -> {DATA_DIR}")
