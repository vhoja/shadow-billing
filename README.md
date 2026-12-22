# Shadow billing prototype · Stadtwerk Musterstadt (fictional)

**Live demo:** https://shadow-billing-demo.streamlit.app · One-pager: `ONE_PAGER.md` · Decisions and errors: `DEVLOG.md`

Bills 350 residential customers for February 2025 from hourly meter data and real
day-ahead prices, compares every invoice line with the Stadtwerk's Excel, and gives
each deviation a root cause and a way to prevent it.

**What is real, what is simulated**

| Real | Simulated |
|---|---|
| Day-ahead prices DE-LU, hourly, Feb 2025 (Bundesnetzagentur / SMARD via Energy-Charts API, CC BY 4.0) | Customers, contracts, hourly consumption, grid fees, levies, the Stadtwerk Excel and its errors |

Wholesale day-ahead prices are not end-customer prices: the tariffs add a markup,
grid fees, levies, electricity tax and VAT.

## How it works

```
prices (real) ─┐
contracts ─────┼─> validate meter data ─> billing engine ─> reconcile vs Excel ─> root cause per deviation
meter data ────┘                                                ^
                                          Stadtwerk Excel ──────┘
```

| Folder / file | Role | Product or config? |
|---|---|---|
| `shadow_billing/billing.py` | Tariff families, regulated components, half-up rounding | Product |
| `shadow_billing/validate.py` | Duplicates, gaps, negative values, spikes | Product |
| `shadow_billing/reconcile.py` | Line-by-line comparison; tests hypotheses until one reproduces the Excel amount | Product |
| `config/tariff_families.json` | 5 families, their formula and parameters, default tariff | Product (families) |
| `config/regulated_components.json` | Grid areas, levies, tax, VAT, metering | Configuration |
| `data/customers.csv` | 350 contracts: family + parameters + price history | Configuration |
| `shadow_billing/generate.py` | Builds the fictional dataset and the Excel with planted errors | Test harness |
| `scripts/score_benchmark.py` | Compares findings with the hidden answer key | Test harness |

**Independent validation.** The Excel amounts are calculated by a separate, day-by-day
implementation in `generate.py`; the engine never imports it and never reads the
answer key. `tests/test_billing.py` checks the engine against hand-calculated invoices.

## Run it locally

```
python -m venv .venv
.venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt

python scripts/fetch_prices.py      # real day-ahead prices, Feb 2025
python scripts/build_dataset.py     # fictional customers, meter data, Stadtwerk Excel
python tests/test_billing.py        # hand-calculated checks
python scripts/score_benchmark.py   # found / missed / false alarms
streamlit run app.py
```

The data is already in `data/`, so `streamlit run app.py` works straight away; the scripts rebuild it from scratch. Fixed random seed, so the result is reproducible.

## Planted issues (31 of 350 customers)

Duplicate hours · missing hours · negative readings · outdated markup after the 1 Jan price
change · wrong tariff · price cap ignored · wrong grid area · base fee missing · 16 % VAT ·
wrong HT/NT window · overwritten Excel total · one manual edit that no rule explains.

The last one is deliberate: the tool must say "unexplained" instead of inventing a cause.
