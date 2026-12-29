# From one Stadtwerk to the next ten: product, configuration, next build

**Volker Hoja** · Prepared for Powernaut · 22 December 2026

| 319 / 350 | 31 / 31 | €130 / €94 | 1.7 ct/kWh |
|---|---|---|---|
| invoices match the Stadtwerk's Excel, within rounding | planted errors found, right cause, no false alarms | over- and underbilled by the Excel in one month; 4 more bills (€53) wait for missing meter data | price gap between EV owners who shift and who don't |

**What the prototype shows.** 350 households, 5 tariff families, real February 2025 day-ahead prices (DE-LU). The engine bills every customer from raw meter data and compares each invoice line with the Excel. For 26 of the 31 deviations it names a cause that reproduces the Excel amount within rounding, from duplicate meter hours to an outdated markup. Four are meter data gaps: those bills can't be confirmed until the missing hours are filled. The last one, a manual edit, stays **"unexplained" on purpose**: the tool does not invent causes.

## 1 · Product: build once, sell to every Stadtwerk
- **Tariff family library** with versioned parameters (valid-from dates). The 350 "individual formulas" are 5 structures with different numbers.
- **Meter data validation** before billing: duplicates, gaps, invalid values. Nothing corrected silently.
- **Billing engine with an audit trail** per invoice line, commercial rounding.
- **Shadow billing with proven root causes.** Every migration off Excel starts here: the onboarding product, and the sales line "we prove we bill right before you switch".
- **Regulated components as dated tables**: grid fees, levies, tax, VAT, maintained once per country.
- **Price ingestion** ready for 15-minute day-ahead products (live since Oct 2025).

## 2 · Configuration: no code
- Contract parameters and their history, tariff per customer
- Grid area per meter point, default tariff, tolerance
- Field mapping from their Excel or billing system (SAP IS-U, Schleupen, Wilken), invoice wording

**Custom only after challenge.** Truly one-off contract rules. Each one is a question first: is it still needed?

## 3 · What I would build next, without being asked
1. **Monthly pre-release check** *(recurring control).* Run shadow billing automatically before invoices go out and block bills that fail. A one-off migration test becomes a control the Stadtwerk keeps paying for.
2. **Flexibility insight from billing data** *(bridge to Powernaut's core).* EV households on dynamic tariffs, charging at night, use power in hours **0.32 ct/kWh below** the month's average day-ahead price; on fixed tariffs, plugging in on arrival, **1.42 ct above** (simulated behaviour). Billing data plus knowing who has an EV shows which assets to steer.
3. **"Why is my bill this amount?"** *(end customer).* The same audit trail, shown to the end customer in the portal. Fewer calls to the Stadtwerk's service desk.

---

**What it took:** 6 h building + 4–6 h preparation upfront · Python and Streamlit, built with Claude · decisions and errors in [DEVLOG.md](DEVLOG.md)

**Skills used:** problem framing · energy market and tariff knowledge · product vs configuration split · data validation and test design · Python and pandas · Streamlit · Git, GitHub and deployment · AI-assisted development

**Live:** [shadow-billing-demo.streamlit.app](https://shadow-billing-demo.streamlit.app) · **Code:** [github.com/vhoja/shadow-billing](https://github.com/vhoja/shadow-billing)
