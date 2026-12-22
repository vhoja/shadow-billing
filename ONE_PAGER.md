# From one Stadtwerk to the next ten: product, configuration, next build

> Draft for you to rewrite in your own words. Max one page. Fill the [ ] with your real-run numbers.

**What the prototype shows.** 350 households, 5 tariff families, real February 2025 day-ahead prices.
The engine bills every customer line by line and reproduces the Excel for [ ] of 350. For the other [ ] it
names a cause that, recomputed, explains the Excel amount, from duplicate meter hours to an outdated markup.
One manual edit stays "unexplained" on purpose: the tool does not invent causes.

## 1 · Product: build once, every Stadtwerk needs it
- **Tariff family library** (fixed, dynamic, capped, time-of-use, hybrid) with **versioned parameters** (valid-from dates). The 350 "individual formulas" turned out to be 5 structures with different numbers.
- **Meter data validation** before billing: duplicates, gaps, invalid values, with a substitution workflow. Nothing corrected silently.
- **Billing engine with an audit trail** per invoice line and commercial rounding.
- **Shadow billing / reconciliation with proven root causes.** Every migration off Excel starts here, so this is the onboarding product, and a sales argument: "we prove we bill right before you switch".
- **Regulated components as dated tables** (grid fees per area, levies, tax, VAT), maintained once for Germany, not per customer.
- **Price ingestion** ready for 15-min day-ahead products (live since Oct 2025).

## 2 · Configuration: per Stadtwerk, no code
- Contract parameters and their history, tariff assignment per customer
- Grid area per meter point, default tariff, tolerance thresholds
- Field mapping from their Excel or billing system (SAP IS-U, Schleupen, Wilken), invoice wording
- **Custom only after challenge:** truly one-off contract rules. Each one is a question: still needed?

## 3 · What I would build next, without being asked
1. **Monthly pre-release check.** Run shadow billing automatically before invoices go out, and block bills that fail. Turns a one-off migration test into a control the Stadtwerk keeps paying for.
2. **Flexibility insight from billing data.** Hourly consumption × hourly price already shows who pays above the market average and how much shifting EV or heat-pump load would save. In the prototype, smart-charging EV households on dynamic tariffs pay [ ] ct/kWh below the month average. This is the bridge from billing to Powernaut's core: steering assets.
3. **"Why is my bill this amount?"** The same audit trail, shown to the end customer in the portal. Fewer calls to the Stadtwerk's service desk.

**What it took:** [ ] hours, Python + Streamlit, built with Claude. Decisions, errors and validation in DEVLOG.md.
