"""Interactive 4-Tab CabWise Streamlit Demo App (uses all modules + separate cabwise_pune.db)."""

from __future__ import annotations

import os
import sqlite3
import pandas as pd
import streamlit as st

import charts
import database
import matching
import models
import pune_network
import rta_fare
import simulator

DB_PATH = "cabwise_pune.db"
CHARTS_DIR = "charts"


def _show_df(df):
  """Version-safe full-width dataframe helper (Streamlit 1.50+ & legacy)."""
  try:
    st.dataframe(df, width="stretch", hide_index=True)
  except TypeError:
    st.dataframe(df, use_container_width=True, hide_index=True)


def _show_img(path: str, caption: str):
  """Version-safe full-width image helper (Streamlit 1.50+ & legacy)."""
  try:
    st.image(path, caption=caption, width="stretch")
  except TypeError:
    st.image(path, caption=caption, use_container_width=True)


@st.cache_resource
def load_network_and_pool():
  network = pune_network.PuneRoadNetwork()
  drivers = simulator.generate_simulated_drivers(network, num_drivers=300, any_dest_share=0.25, seed=42)
  requests = simulator.generate_simulated_requests(network, num_requests=1200, batch_size=12, seed=101)
  return network, drivers, requests


def ensure_database_and_charts(network, drivers, requests):
  """Ensures separate cabwise_pune.db (3 algorithms + 18-run sweep) and 4 charts exist."""
  if not os.path.exists(DB_PATH):
    res_base = matching.run_baseline_nearest(network, drivers, requests)
    res_onl = matching.run_cabwise_online(network, drivers, requests, alpha=0.65)
    res_bat = matching.run_cabwise_batch_optimal(network, drivers, requests, alpha=0.65)
    sweep_rows = matching.run_sensitivity_sweep(network, requests)
    database.build_sqlite_database(
        DB_PATH,
        network,
        drivers,
        requests,
        res_base + res_onl + res_bat,
        sweep_rows,
        schema_path="schema.sql",
    )
  sql_results = database.run_named_sql_queries(DB_PATH, queries_sql_path="analytics_queries.sql")
  expected_charts = [
      os.path.join(CHARTS_DIR, "fig1_kpi_comparison.png"),
      os.path.join(CHARTS_DIR, "fig2_pune_map.png"),
      os.path.join(CHARTS_DIR, "fig3_area_and_vehicle_impact.png"),
      os.path.join(CHARTS_DIR, "fig4_pareto_sensitivity.png"),
  ]
  if not all(os.path.exists(p) for p in expected_charts):
    charts.generate_all_charts(CHARTS_DIR, network, sql_results)
  return sql_results, expected_charts


def load_sql_query_texts():
  with open("analytics_queries.sql", "r", encoding="utf-8") as f:
    raw = f.read()
  stmts = [s.strip() + ";" for s in raw.split(";") if s.strip()]
  labels = [
      ("q1_overall_comparison", "Query 1: Overall 3-Algorithm Comparison (Baseline vs. Online vs. Hungarian Batch)"),
      ("q2_area_type_tradeoffs", "Query 2: Area-Type Trade-Offs (Core vs. IT vs. Residential vs. Peripheral)"),
      ("q3_vehicle_earnings", "Query 3: Driver Net Earnings & RTA Compliance by Vehicle Type"),
      ("q4_time_period_performance", "Query 4: Performance Across 5 Pune Traffic Periods"),
      ("q5_kothrud_hinjawadi_corridor", "Query 5: Kothrud -> Hinjawadi Corridor Benchmark"),
      ("q6_peripheral_suburbs", "Query 6: Individual Outer Suburbs (Chakan, Undri, Wagholi, Katraj, Kondhwa)"),
      ("q7_driver_preference_modes", "Query 7: Driver Impact by Preference Mode"),
      ("q8_sensitivity_sweep", "Query 8: 18-Run Pareto Sensitivity Sweep (10% / 25% / 45% Flexible x 6 Alphas)"),
  ]
  return [
      (key, label, stmts[i] if i < len(stmts) else "")
      for i, (key, label) in enumerate(labels)
  ]


def main() -> None:
  st.set_page_config(page_title="CabWise Pune Demo", layout="wide")
  st.title("CabWise: Driver-Preference-Aware Ride Matching & Fair Fares for Pune")
  st.caption(
      "Grounded in 24 real Pune & PCMC areas, 56 arterial roads, and verified 2026/2027 Pune RTA fares "
      "with clearly labeled simulated test rides (SIMULATED_OPERATIONAL_SCENARIO)."
  )

  network, drivers, requests = load_network_and_pool()
  sql_results, chart_paths = ensure_database_and_charts(network, drivers, requests)
  loc_map = {f"{l.name} ({l.locality_id})": l.locality_id for l in network.localities.values()}
  loc_labels = list(loc_map.keys())

  tab1, tab2, tab3, tab4 = st.tabs([
      "1. Try a Ride Match",
      "2. 1,200-Ride Results & Charts",
      "3. SQLite DB & 8 SQL Queries",
      "4. Pune RTA Fare Calculator",
  ])

  # ---------------- TAB 1: LIVE RIDE MATCHER ----------------
  with tab1:
    st.subheader("Interactive Ride Matcher: Baseline (Nearest) vs. CabWise (100-Point Score)")
    c1, c2, c3 = st.columns(3)
    with c1:
      pickup_lbl = st.selectbox("Pickup area", loc_labels, index=0)   # Default: Kothrud (KOT)
      dropoff_lbl = st.selectbox("Dropoff area", loc_labels, index=8)  # Default: Hinjawadi (HJD)
    with c2:
      vehicle = st.selectbox("Vehicle type", ["Auto", "Hatchback", "Sedan", "SUV"], index=1)
      period = st.selectbox(
          "Time of day", ["Peak_Morning", "Midday", "Peak_Evening", "Late_Evening", "Night"], index=0
      )
    with c3:
      pref_pts = st.slider("Driver preference weight α (×100 pts)", 0, 95, 65, 5)
      alpha_val = pref_pts / 100.0
      pickup_pts = 100 - pref_pts
      allow_fee = st.checkbox("Allow legally capped upfront return fee if needed", value=True)
      st.caption(
          f"Current α = **{alpha_val:.2f}** → **{pickup_pts} pts Fast Pickup** + "
          f"**{pref_pts} pts Driver Goal (55%) & Low Deadhead (45%)**"
      )

    p_id, d_id = loc_map[pickup_lbl], loc_map[dropoff_lbl]
    if p_id == d_id:
      st.warning("Please select two different Pune areas.")
    else:
      trip_km = network.road_distance_km(p_id, d_id)
      req = models.RideRequest(
          request_id="LIVE-DEMO-01",
          batch_window_id=1,
          time_period=period,
          is_night_hours=(period == "Night"),
          pickup_locality_id=p_id,
          dropoff_locality_id=d_id,
          vehicle_category=vehicle,
          luggage_items=0,
          max_wait_min=16.0,
          willing_upfront_variation=allow_fee,
      )
      old_out = matching.run_baseline_nearest(network, drivers, [req])[0]
      cw_out = matching.run_cabwise_online(network, drivers, [req], alpha=alpha_val)[0]

      st.markdown(
          f"#### Route: {pickup_lbl} → {dropoff_lbl} | Road distance: **{trip_km:.2f} km** | Vehicle: **{vehicle}**"
      )
      left, right = st.columns(2)
      with left:
        st.markdown("### Baseline (Nearest Driver, α = 0.00)")
        st.metric("Assigned Driver", old_out.driver_id or "No match")
        st.metric("Driver Preference Mode", old_out.driver_preference_mode or "—")
        st.metric("Pickup Wait", f"{old_out.pickup_wait_min:.2f} min" if old_out.matched else "Unmatched")
        st.metric("Expected Empty Return", f"{old_out.estimated_empty_return_km:.2f} km")
        st.metric("Driver Preference Match", f"{old_out.preference_compatibility * 100:.1f}%")
        st.metric(
            "Total Paid Fare",
            f"₹{old_out.actual_paid_fare_inr:.2f} (Extra cash: ₹{old_out.informal_overcharge_inr:.0f})",
        )
        st.metric("Driver Net Earnings / Total km", f"₹{old_out.driver_net_earnings_per_km_inr:.2f}/km")
      with right:
        st.markdown(f"### CabWise (100-Point Smart Match, α = {alpha_val:.2f})")
        st.metric("Assigned Driver", cw_out.driver_id or "No match")
        st.metric("Driver Preference Mode", cw_out.driver_preference_mode or "—")
        st.metric("Pickup Wait", f"{cw_out.pickup_wait_min:.2f} min" if cw_out.matched else "Unmatched")
        st.metric(
            "Expected Empty Return",
            f"{cw_out.estimated_empty_return_km:.2f} km",
            delta=f"{cw_out.estimated_empty_return_km - old_out.estimated_empty_return_km:+.2f} km"
            if (cw_out.matched and old_out.matched)
            else None,
            delta_color="inverse",
        )
        st.metric(
            "Driver Preference Match",
            f"{cw_out.preference_compatibility * 100:.1f}%",
            delta=f"{(cw_out.preference_compatibility - old_out.preference_compatibility) * 100:+.1f} pp"
            if (cw_out.matched and old_out.matched)
            else None,
        )
        st.metric("Upfront RTA Fare", f"₹{cw_out.quoted_fare_inr:.2f} ({cw_out.applied_multiplier:.2f}x RTA)")
        st.metric(
            "CabWise 100-Point Score / Net Pay",
            f"{cw_out.composite_score:.1f}/100 | ₹{cw_out.driver_net_earnings_per_km_inr:.2f}/km",
        )

    st.divider()
    st.markdown("#### Reference Story: Kothrud → Hinjawadi (2 Drivers in Kothrud, α = 0.65)")
    story = matching.run_kothrud_hinjawadi_example(network)
    story_df = pd.DataFrame([
        {"Approach": "Baseline Nearest (Driver 1 — Local Kothrud)", **story["old_way_driver"]},
        {"Approach": "CabWise Aligned (Driver 2 — Heading to Hinjawadi)", **story["cabwise_driver"]},
    ])
    _show_df(story_df)

  # ---------------- TAB 2: 1,200-RIDE RESULTS & 4 CHARTS ----------------
  with tab2:
    st.subheader("Verified 1,200-Ride Simulation Results (3 Algorithms Queried from cabwise_pune.db)")
    q1_df = pd.DataFrame(sql_results["q1_overall_comparison"])
    by_algo = {row["algorithm"]: row for row in sql_results["q1_overall_comparison"]}
    old_r = by_algo["Baseline_Nearest"]
    cw_r = by_algo["CabWise_Batch_Optimal"]

    k1, k2, k3, k4, k5 = st.columns(5)
    k1.metric(
        "Empty Return (Batch)",
        f"{cw_r['avg_empty_return_km']:.2f} km",
        f"{cw_r['avg_empty_return_km'] - old_r['avg_empty_return_km']:+.2f} km",
        delta_color="inverse",
    )
    k2.metric(
        "Pickup Wait (Batch)",
        f"{cw_r['avg_wait_min']:.2f} min",
        f"{cw_r['avg_wait_min'] - old_r['avg_wait_min']:+.2f} min",
        delta_color="inverse",
    )
    k3.metric(
        "Driver Match (Batch)",
        f"{cw_r['driver_match_pct']:.1f}%",
        f"{cw_r['driver_match_pct'] - old_r['driver_match_pct']:+.1f} pp",
    )
    k4.metric(
        "Driver Net Pay (Batch)",
        f"₹{cw_r['driver_earnings_per_km']:.2f}/km",
        f"+₹{cw_r['driver_earnings_per_km'] - old_r['driver_earnings_per_km']:.2f}",
    )
    k5.metric(
        "RTA Compliance",
        f"{cw_r['rta_compliance_pct']:.1f}%",
        f"{cw_r['rta_compliance_pct'] - old_r['rta_compliance_pct']:+.1f} pp",
    )

    _show_df(q1_df)

    st.markdown("#### Evaluation Charts")
    ch1, ch2 = st.columns(2)
    with ch1:
      _show_img(chart_paths[0], "Figure 1: Baseline vs. CabWise Online vs. Hungarian Batch across 4 Core KPIs")
    with ch2:
      _show_img(chart_paths[1], "Figure 2: 24 Real Pune & PCMC Areas Map (56 Roads)")
    _show_img(chart_paths[2], "Figure 3: Empty Return by Area Type & Net Driver Earnings by Vehicle")
    _show_img(chart_paths[3], "Figure 4: 18-Run Sensitivity Sweep — Pareto Knee (α = 0.45–0.65) & Peripheral Match")

  # ---------------- TAB 3: SEPARATE SQLITE DB & 8 SQL QUERIES ----------------
  with tab3:
    st.subheader("Separate SQLite Database Explorer (cabwise_pune.db)")
    conn = sqlite3.connect(DB_PATH)
    try:
      tables = [
          "localities", "road_edges", "rta_fare_rules", "drivers",
          "ride_requests", "match_results", "sensitivity_sweep",
      ]
      counts = [
          {"SQLite Table": t, "Row Count": conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]}
          for t in tables
      ]
    finally:
      conn.close()
    st.caption(f"Database file: `{os.path.abspath(DB_PATH)}` ({os.path.getsize(DB_PATH):,} bytes)")
    _show_df(pd.DataFrame(counts))

    st.divider()
    query_items = load_sql_query_texts()
    selected_label = st.selectbox("Choose one of the 8 analytical SQL queries:", [x[1] for x in query_items])
    sel_key, _, sel_sql = next(x for x in query_items if x[1] == selected_label)
    st.code(sel_sql, language="sql")
    _show_df(pd.DataFrame(sql_results[sel_key]))

  # ---------------- TAB 4: OFFICIAL PUNE RTA FARE CALCULATOR ----------------
  with tab4:
    st.subheader("Official 2026/2027 Pune RTA Fare & Legal Guardrail Calculator")
    fc1, fc2 = st.columns(2)
    with fc1:
      cat = st.selectbox("Vehicle category", ["Auto", "Hatchback", "Sedan", "SUV"], index=1, key="calc_cat")
      dist = st.number_input("Trip road distance (km)", min_value=1.0, max_value=60.0, value=15.95, step=0.5)
      night = st.checkbox("Night hours (12:00 AM – 5:00 AM)", value=False)
    with fc2:
      bags = st.number_input("Large luggage items (Auto ₹3/bag)", min_value=0, max_value=5, value=0)
      req_mult = st.slider("Requested upfront return multiplier (test legal clamp!)", 0.50, 2.00, 1.00, 0.05)

    reason = (
        "Standard Pune RTA tariff (preference-aligned match)"
        if abs(req_mult - 1.0) < 1e-6
        else "Upfront legal return fee (clamped to Maharashtra Aggregator Rules)"
    )
    est = rta_fare.compute_rta_fare(
        cat, dist, night, int(bags), requested_multiplier=req_mult, variation_reason=reason
    )
    tariff = rta_fare.PUNE_RTA_TARIFFS[cat]

    m1, m2, m3 = st.columns(3)
    m1.metric("Standard 1.00x Pune RTA Fare", f"₹{est.rta_standard_fare_inr:.2f}")
    m2.metric("Final Upfront Quoted Fare", f"₹{est.total_quoted_fare_inr:.2f}", f"{est.applied_multiplier:.2f}x applied")
    m3.metric("RTA Compliance Status", "COMPLIANT ✅" if est.is_rta_compliant else "NON-COMPLIANT ❌")

    if abs(req_mult - est.applied_multiplier) > 1e-3:
      st.info(
          f"Requested {req_mult:.2f}x was automatically clamped to **{est.applied_multiplier:.2f}x** "
          f"to stay within Pune RTA legal bounds ({tariff.min_multiplier:.2f}x – {tariff.max_multiplier:.2f}x)."
      )

    breakdown_df = pd.DataFrame([
        {"Fare Component": "Tariff Schedule", "Value": tariff.effective_label},
        {"Fare Component": f"Base Fare (first {tariff.base_distance_km:.1f} km)", "Value": f"₹{est.base_fare_inr:.2f}"},
        {"Fare Component": f"Distance Charge (₹{tariff.per_km_rate_inr:.0f}/km after base)", "Value": f"₹{est.distance_fare_inr:.2f}"},
        {"Fare Component": "Night Surcharge (12 AM–5 AM)", "Value": f"₹{est.night_surcharge_inr:.2f}"},
        {"Fare Component": "Luggage Charge", "Value": f"₹{est.luggage_charge_inr:.2f}"},
        {"Fare Component": "Standard 1.00x RTA Total", "Value": f"₹{est.rta_standard_fare_inr:.2f}"},
        {"Fare Component": "Upfront Legal Variation", "Value": f"₹{est.return_variation_inr:+.2f} ({est.applied_multiplier:.2f}x)"},
        {"Fare Component": "Total Quoted Upfront Fare", "Value": f"₹{est.total_quoted_fare_inr:.2f}"},
    ])
    _show_df(breakdown_df)


if __name__ == "__main__":
  main()