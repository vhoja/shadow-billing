# Development log

## Tools
- **Claude** for code generation, test cases and review. All code runs locally with Python, pandas and Streamlit.
- **Energy-Charts API** for real day-ahead prices.
- **GitHub** repository
- **notepad** edits and markdown files

## Decisions

| Decision | Why |
|---|---|
| February 2025 | Before the switch to 15-min day-ahead products (1 Oct 2025), so prices are natively hourly. The code still averages quarter-hours if a later month is chosen. No DST switch in February; the validator checks expected hours per month anyway. |
| 5 tariff families × parameters, not 350 formulas | "Every customer has their own formula" is in practice a few structures with different numbers. Structure = product, numbers = configuration. |
| Separate Excel calculation in the generator, day-by-day | Otherwise the reconciliation only confirms its own logic. The Excel's daily rounding also creates realistic cent differences, which set the tolerance (±€0.25). |
| Hidden answer key, scored separately | Lets me measure the tool: found, right cause, missed, false alarms. |
| A cause is only assigned when re-billing with that cause reproduces the Excel amount | Every root cause is proven, not guessed. |
| Price parameters checked against the contract history, not fitted freely | See error 1 below. |
| Commercial half-up rounding | Python's default rounding is not how invoices round. |
| Validation before billing: drop duplicates, set negatives to 0, block bills with gaps | Nothing is corrected silently; every correction is listed per customer. |
| Streamlit on Community Cloud | Real running app with a link; Vercel cannot host a Streamlit server. |

## Errors and how they were found

1. **A manual +€7.50 edit was "explained" as an outdated price.** The first version fitted the markup that would reproduce the Excel, and a free parameter can explain any amount. Found by the benchmark score (30/31 correct). Fix: only test parameter values that existed in the contract history (the price change of 1 Jan 2025). Now the manual edit is reported as UNEXPLAINED with the value it would need, and the score is 31/31.
2. **Price-cap errors were too small to see.** On some customers the cap never binds, so "cap ignored" changes nothing. Fix: plant that error only where the cap actually binds.
3. **The price API was not reachable from the AI's sandbox.** The fetch script therefore runs on my laptop; the AI tested against a synthetic stand-in price series that is not shipped.
4. **The zip unpacked into a nested folder** (`shadow-billing\shadow-billing`), so `requirements.txt` was not found. Fix: work from the inner folder; the virtual environment stays outside the repo.

## Validation
- Hand-calculated invoices in `tests/test_billing.py` (dynamic, capped, time-of-use, rounding, data checks).
- Real prices: 672 of 672 hours, Feb 2025 DE-LU, 37.10–298.91 EUR/MWh, mean 128.52, no negative hours.
- Benchmark on real prices: 31 planted / 31 found / 31 correct cause / 0 missed / 0 false alarms.
- Hand-calculated tests: 5 of 5 passed on my laptop.
