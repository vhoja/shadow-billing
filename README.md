# Shadow billing prototype · Stadtwerk Musterstadt (fictional)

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

## Run it on Windows (PowerShell)

Put the project in its own folder, **not inside another git repository**
(e.g. `C:\Users\<you>\shadow-billing`).

```powershell
cd C:\Users\<you>\shadow-billing
python -m venv .venv
.\.venv\Scripts\Activate.ps1          # if blocked: Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
pip install -r requirements.txt

python scripts\fetch_prices.py        # 1. real prices -> data\prices_DE-LU_2025-02.csv (672 hours expected)
python scripts\build_dataset.py       # 2. customers, meter data, Stadtwerk Excel, answer key
python tests\test_billing.py          # 3. hand-calculated checks
python scripts\score_benchmark.py     # 4. found / missed / false alarms
streamlit run app.py                  # 5. dashboard at http://localhost:8501
```

The dataset is reproducible (fixed random seed). Rerunning step 2 gives the same customers.

## Put it online (Streamlit Community Cloud, free)

Streamlit needs a running Python server, so it does not run on Vercel. Use Streamlit Community Cloud:

1. Commit everything **including `data/`** (the app reads the generated files):
   ```powershell
   git init
   git add .
   git commit -m "Shadow billing prototype"
   git branch -M main
   git remote add origin https://github.com/<you>/shadow-billing.git
   git push -u origin main
   ```
2. Go to https://share.streamlit.io, sign in with GitHub, click **Create app**.
3. Choose the repo, branch `main`, main file `app.py`, pick an app URL, click **Deploy**.
4. Result: `https://<name>.streamlit.app`. For a private repo, invite the reviewers by email under the app's sharing settings.

Optional: point a subdomain at it with a redirect on Vercel; Community Cloud itself does not serve custom domains.

## Planted issues (31 of 350 customers)

Duplicate hours · missing hours · negative readings · outdated markup after the 1 Jan price
change · wrong tariff · price cap ignored · wrong grid area · base fee missing · 16 % VAT ·
wrong HT/NT window · overwritten Excel total · one manual edit that no rule explains.

The last one is deliberate: the tool must say "unexplained" instead of inventing a cause.
