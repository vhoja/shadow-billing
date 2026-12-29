"""Shadow billing dashboard. Run: streamlit run app.py"""
import json
import sys
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from shadow_billing.billing import LINE_KEYS, LINE_LABELS, hourly_detail  # noqa: E402
from shadow_billing.pipeline import DATA_DIR, PERIOD, price_file, run  # noqa: E402
from shadow_billing.reconcile import CLASS_INFO, EXCEL_TO_ENGINE, TOL_GROSS_EUR  # noqa: E402

st.set_page_config(page_title="Shadow billing · Stadtwerk Musterstadt", layout="wide")
ARCH = {"STANDARD": "Standard", "EV": "EV", "HEAT_PUMP": "Heat pump", "PV": "PV"}


@st.cache_resource(show_spinner="Validating, billing and reconciling…")
def load():
    return run()


if not price_file().exists() or not (DATA_DIR / "customers.csv").exists():
    st.error("Data not found. Run `python scripts/fetch_prices.py` and `python scripts/build_dataset.py` first.")
    st.stop()

out = load()
res, contracts, cfg = out["result"], out["contracts"], out["cfg"]
families = cfg.tariffs["families"]
meta_path = price_file().with_suffix(".meta.json")
meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
res = res.merge(contracts[["customer_id", "family", "archetype", "grid_area"]], on="customer_id")
dev = res[res["status"] == "DEVIATION"]

# ---------------------------------------------------------------- header
st.title("Shadow billing · Stadtwerk Musterstadt")
st.caption(f"Billing month {PERIOD} · engine bill vs the Stadtwerk's Excel, every customer, every line")
st.info(
    f"**Simulation.** Day-ahead prices are real ({meta.get('data_owner', 'SMARD')} via Energy-Charts, "
    f"{meta.get('license', 'CC BY 4.0')}, {meta.get('bidding_zone', 'DE-LU')}). Customers, consumption, tariffs, "
    "grid fees and levies are simulated. Wholesale prices are not end-customer prices: tariffs add markup, grid fees, levies and VAT.",
    icon="ℹ️",
)

# Bills with missing meter hours are not Excel errors: the engine cannot confirm them yet.
gaps = dev[dev["class"] == "DATA_GAP"]
billed = dev[dev["class"] != "DATA_GAP"]
over = billed.loc[billed["delta_eur"] > 0, "delta_eur"].sum()
under = billed.loc[billed["delta_eur"] < 0, "delta_eur"].sum()
k = st.columns(6)
k[0].metric("Customers", len(res))
k[1].metric("Match the Excel", int((res["status"] == "OK").sum()))
k[2].metric("Deviations", len(dev), f"{len(dev) / len(res):.0%} of customers", delta_color="off")
k[3].metric("Overbilled in Excel", f"€ {over:,.2f}")
k[4].metric("Underbilled in Excel", f"€ {abs(under):,.2f}")
k[5].metric("Not confirmed (meter gaps)", f"€ {gaps['delta_eur'].abs().sum():,.2f}", f"{len(gaps)} bills", delta_color="off")

tabs = st.tabs(["Overview", "Deviations", "Customer invoice", "Data quality", "Prices", "Flex insight", "Benchmark check"])

# ---------------------------------------------------------------- overview
with tabs[0]:
    summary = (dev.groupby(["class", "label"], as_index=False)
               .agg(customers=("customer_id", "size"), net_delta_eur=("delta_eur", "sum"),
                    abs_delta_eur=("delta_eur", lambda s: s.abs().sum()))
               .sort_values("abs_delta_eur", ascending=False))
    summary["prevention"] = summary["class"].map(lambda c: CLASS_INFO[c][1])
    left, right = st.columns([3, 2])
    with left:
        st.subheader("Where the Excel goes wrong")
        chart = alt.Chart(summary).mark_bar(color="#0b5d57").encode(
            x=alt.X("abs_delta_eur:Q", title="€ at stake (absolute)"),
            y=alt.Y("label:N", sort="-x", title=None, axis=alt.Axis(labelLimit=320)),
            tooltip=["label", "customers", alt.Tooltip("net_delta_eur:Q", format=",.2f")],
        ).properties(height=34 * max(len(summary), 1))
        st.altair_chart(chart, width="stretch")
    with right:
        st.subheader("Deviations by tariff family")
        fam = res.groupby("family").agg(customers=("customer_id", "size"),
                                        deviations=("status", lambda s: (s == "DEVIATION").sum())).reset_index()
        fam["label"] = fam["family"].map(lambda f: families[f]["label"])
        st.dataframe(fam[["label", "customers", "deviations"]], hide_index=True, width="stretch")
        st.caption("350 contracts, 5 tariff families: one formula per family, the rest is parameters.")
    st.subheader("Root causes and how to prevent them")
    st.dataframe(summary[["label", "customers", "net_delta_eur", "prevention"]], hide_index=True, width="stretch",
                 column_config={"net_delta_eur": st.column_config.NumberColumn("net Δ €", format="%.2f")})

# ---------------------------------------------------------------- deviations
with tabs[1]:
    f1, f2, f3, f4 = st.columns(4)
    cls_sel = f1.multiselect("Root cause", sorted(dev["label"].unique()))
    fam_sel = f2.multiselect("Tariff family", sorted(res["family"].unique()))
    dir_sel = f3.multiselect("Direction", sorted(d for d in dev["direction"].unique() if d))
    min_abs = f4.number_input("Min |Δ| €", 0.0, 1000.0, 0.0, 1.0)
    view = dev.copy()
    if cls_sel:
        view = view[view["label"].isin(cls_sel)]
    if fam_sel:
        view = view[view["family"].isin(fam_sel)]
    if dir_sel:
        view = view[view["direction"].isin(dir_sel)]
    view = view[view["delta_eur"].abs() >= min_abs].sort_values("delta_eur", key=abs, ascending=False)
    cols = ["customer_id", "label", "family", "engine_gross_eur", "excel_gross_eur", "delta_eur", "direction", "explanation"]
    st.dataframe(view[cols], hide_index=True, width="stretch", column_config={
        "engine_gross_eur": st.column_config.NumberColumn("Engine €", format="%.2f"),
        "excel_gross_eur": st.column_config.NumberColumn("Excel €", format="%.2f"),
        "delta_eur": st.column_config.NumberColumn("Δ € (Excel − engine)", format="%+.2f"),
    })
    st.download_button("Export CSV", view[cols + ["prevention"]].to_csv(index=False).encode("utf-8"),
                       f"deviations_{PERIOD}.csv", "text/csv")
    st.caption(f"Tolerance ±€{TOL_GROSS_EUR:.2f} per invoice (absorbs the Excel's day-by-day rounding).")

# ---------------------------------------------------------------- customer drill-down
with tabs[2]:
    ids = list(dev.sort_values("delta_eur", key=abs, ascending=False)["customer_id"]) + \
        sorted(set(res["customer_id"]) - set(dev["customer_id"]))
    cid = st.selectbox("Customer (deviations first)", ids,
                       format_func=lambda i: f"{i} · {res.set_index('customer_id').loc[i, 'label']}")
    r = res.set_index("customer_id").loc[cid]
    c = contracts.set_index("customer_id").loc[cid].to_dict()
    c["customer_id"] = cid
    fam_def = families[c["family"]]

    a, b = st.columns([2, 3])
    with a:
        st.subheader("Contract")
        st.markdown(f"**{fam_def['label']}** · {ARCH[c['archetype']]} · {c['grid_area']}")
        st.code(fam_def["formula"], language=None)
        params = {p: c[p] for p in fam_def["parameters"]}
        for hist in ("markup_ct_prev", "energy_ct_prev"):
            if pd.notna(c.get(hist)):
                params[f"{hist} (until 31 Dec)"] = c[hist]
        st.dataframe(pd.DataFrame(params.items(), columns=["parameter", "value"]), hide_index=True,
                     width="stretch")
        if r["status"] == "OK":
            st.success("Engine and Excel agree.")
        else:
            st.error(f"**{r['label']}** · Δ € {r['delta_eur']:+.2f} · {r['direction']}")
            st.markdown(f"**Why:** {r['explanation']}")
            st.markdown(f"**Prevent it:** {r['prevention']}")
    with b:
        st.subheader("Invoice, line by line")
        eng = out["bills"].set_index("customer_id").loc[cid]
        xl = out["excel"].set_index("Kundennummer").loc[cid]
        inv = pd.DataFrame({
            "line": [LINE_LABELS[k] for k in LINE_KEYS],
            "engine": [eng[k] for k in LINE_KEYS],
            "excel": [xl[x] for x, k in EXCEL_TO_ENGINE.items()],
        })
        inv["Δ"] = (inv["excel"] - inv["engine"]).round(2)
        st.dataframe(inv.style.format({"engine": "{:.2f}", "excel": "{:.2f}", "Δ": "{:+.2f}"})
                     .apply(lambda row: ["background-color: #fde8e4" if abs(row["Δ"]) > 0.2 else ""] * len(row), axis=1),
                     hide_index=True, width="stretch")
        dq_c = out["dq"][out["dq"]["customer_id"] == cid]
        if len(dq_c):
            st.warning("Meter data issues: " + " · ".join(dq_c["detail"]))

    st.subheader("Hour by hour: consumption and applied price")
    px = out["prices"][["hour_utc", "ts_local", "spot_ct_kwh"]]
    hours = out["meter_clean"][out["meter_clean"]["customer_id"] == cid].merge(px, on="hour_utc")
    det = hourly_detail(c, hours)
    det["time"] = det["ts_local"].dt.tz_localize(None)
    base = alt.Chart(det).encode(x=alt.X("time:T", title=None))
    kwh = base.mark_bar(color="#9fb7bd", opacity=0.8).encode(y=alt.Y("kwh:Q", title="kWh"))
    prices_long = det.melt(id_vars="time", value_vars=["spot_ct_kwh", "applied_ct_kwh"], var_name="series", value_name="ct")
    lines = alt.Chart(prices_long).mark_line(strokeWidth=1.4).encode(
        x="time:T", y=alt.Y("ct:Q", title="ct/kWh"),
        color=alt.Color("series:N", scale=alt.Scale(domain=["spot_ct_kwh", "applied_ct_kwh"], range=["#c56a00", "#0b5d57"]),
                        legend=alt.Legend(title=None, orient="top", labelExpr="datum.label == 'spot_ct_kwh' ? 'Day-ahead spot' : 'Applied energy price'")))
    st.altair_chart(alt.layer(kwh, lines).resolve_scale(y="independent").properties(height=280), width="stretch")
    st.download_button("Export hourly detail (CSV)", det.drop(columns=["time"]).to_csv(index=False).encode("utf-8"),
                       f"{cid}_hourly_{PERIOD}.csv", "text/csv")

# ---------------------------------------------------------------- data quality
with tabs[3]:
    st.subheader("Meter data checks before billing")
    st.caption("Duplicates are dropped, negatives set to 0, gaps block the bill. Every correction is listed, nothing is fixed silently.")
    st.dataframe(out["dq"], hide_index=True, width="stretch")
    st.metric("Customers with complete, clean data", f"{len(res) - out['dq']['customer_id'].nunique()} / {len(res)}")

# ---------------------------------------------------------------- prices
with tabs[4]:
    p = out["prices"].copy()
    p["time"] = p["ts_local"].dt.tz_localize(None)
    s = st.columns(4)
    s[0].metric("Hours", len(p))
    s[1].metric("Mean", f"{p['price_eur_mwh'].mean():.1f} €/MWh")
    s[2].metric("Min / max", f"{p['price_eur_mwh'].min():.0f} / {p['price_eur_mwh'].max():.0f}")
    s[3].metric("Negative hours", int((p["price_eur_mwh"] < 0).sum()))
    st.altair_chart(alt.Chart(p).mark_line(color="#c56a00", strokeWidth=1).encode(
        x=alt.X("time:T", title=None), y=alt.Y("price_eur_mwh:Q", title="EUR/MWh")).properties(height=260),
        width="stretch")
    st.json(meta or {"note": "No metadata file found."})

# ---------------------------------------------------------------- flex insight
with tabs[5]:
    st.subheader("Built unasked: who pays above the market, and why")
    st.caption("Volume-weighted day-ahead price per customer vs the month's average. Below average = consumption "
               "sits in cheap hours. Same data as billing, no extra input.")
    px = out["prices"][["hour_utc", "spot_ct_kwh"]]
    m = out["meter_clean"].merge(px, on="hour_utc")
    m["cost"] = m["kwh"] * m["spot_ct_kwh"]
    per = m.groupby("customer_id").agg(kwh=("kwh", "sum"), cost=("cost", "sum")).reset_index()
    per["weighted_spot_ct"] = per["cost"] / per["kwh"]
    avg = float(out["prices"]["spot_ct_kwh"].mean())
    per = per.merge(contracts[["customer_id", "archetype", "family"]], on="customer_id")
    per["tariff"] = per["family"].map(lambda f: "dynamic" if f in ("DYN", "DYN_CAP", "HYBRID") else "fixed / ToU")
    grp = (per.groupby(["archetype", "tariff"], as_index=False)
           .agg(customers=("customer_id", "size"), kwh=("kwh", "sum"), cost=("cost", "sum")))
    grp["weighted_spot_ct"] = grp["cost"] / grp["kwh"]
    grp["vs_average_ct"] = grp["weighted_spot_ct"] - avg
    grp["segment"] = grp["archetype"].map(ARCH) + " · " + grp["tariff"]
    st.metric("Month average day-ahead price", f"{avg:.2f} ct/kWh")
    st.altair_chart(alt.Chart(grp).mark_bar().encode(
        x=alt.X("vs_average_ct:Q", title="ct/kWh vs month average (negative = cheaper hours)"),
        y=alt.Y("segment:N", sort="x", title=None, axis=alt.Axis(labelLimit=320)),
        color=alt.condition("datum.vs_average_ct < 0", alt.value("#0b5d57"), alt.value("#c56a00")),
        tooltip=["segment", "customers", alt.Tooltip("weighted_spot_ct:Q", format=".2f")],
    ).properties(height=34 * len(grp)), width="stretch")
    st.dataframe(grp[["segment", "customers", "weighted_spot_ct", "vs_average_ct"]].round(2), hide_index=True, width="stretch")
    st.caption("Simulated behaviour: EV owners on dynamic tariffs charge in the cheapest night hours; others plug in on arrival. "
               "Next step for a Stadtwerk: show each customer what shifting would save, and steer the assets that can shift.")

# ---------------------------------------------------------------- benchmark
with tabs[6]:
    st.subheader("Does the tool find what was planted?")
    st.caption("Test harness only. The answer key is written by the data generator and never read by the engine. "
               "The Excel amounts come from a separate, day-by-day implementation, so the engine cannot just confirm itself.")
    key_path = DATA_DIR / "_answer_key.csv"
    if key_path.exists():
        sys.path.insert(0, str(ROOT / "scripts"))
        from score_benchmark import score  # noqa: E402
        stats, mism = score(out["result"], pd.read_csv(key_path))
        m = st.columns(5)
        m[0].metric("Planted", stats["planted"])
        m[1].metric("Found", stats["found"])
        m[2].metric("Correct root cause", stats["correct_class"])
        m[3].metric("Missed", stats["missed"])
        m[4].metric("False alarms", stats["false_alarms"])
        if len(mism):
            st.dataframe(mism, hide_index=True, width="stretch")
        else:
            st.success("Every planted issue found with the right root cause, no false alarms.")
    else:
        st.write("No answer key present.")
