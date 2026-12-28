"""SQLite persistence and 8-query analytical SQL runner for CabWise."""

from __future__ import annotations

import os
import sqlite3
from typing import Any, Dict, List, Sequence

import models
import pune_network
import rta_fare


def build_sqlite_database(
    db_path: str,
    network: pune_network.PuneRoadNetwork,
    drivers: Sequence[models.DriverProfile],
    requests: Sequence[models.RideRequest],
    outcomes: Sequence[models.MatchOutcome],
    sweep_rows: Sequence[Dict[str, Any]],
    schema_path: str = "",
) -> None:
  """Creates and populates cabwise_pune.db (7 tables: Experiment 1 + Experiment 2)."""
  if os.path.exists(db_path):
    os.remove(db_path)

  schema_file = schema_path or os.path.join(
      os.path.dirname(os.path.abspath(__file__)), "schema.sql"
  )
  with open(schema_file, "r", encoding="utf-8") as f:
    schema_sql = f.read()

  conn = sqlite3.connect(db_path)
  try:
    conn.executescript(schema_sql)
    conn.executemany(
        "INSERT INTO localities VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (
                l.locality_id, l.name, l.zone, l.tier, l.lat, l.lon,
                l.return_demand_prob, l.demand_weight, l.data_source,
            )
            for l in network.localities.values()
        ],
    )
    conn.executemany(
        "INSERT INTO road_edges (source_id, target_id, corridor_name, road_distance_km, base_speed_kmph) VALUES (?, ?, ?, ?, ?)",
        [
            (e.source_id, e.target_id, e.corridor_name, e.road_distance_km, e.base_speed_kmph)
            for e in network.edges
        ],
    )
    conn.executemany(
        "INSERT INTO rta_fare_rules VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (
                t.vehicle_category, t.effective_label, t.base_fare_inr,
                t.base_distance_km, t.per_km_rate_inr, t.night_surcharge_pct,
                t.luggage_charge_inr, t.min_multiplier, t.max_multiplier,
                t.operating_cost_per_km_inr, t.data_source,
            )
            for t in rta_fare.PUNE_RTA_TARIFFS.values()
        ],
    )
    conn.executemany(
        "INSERT INTO drivers VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (
                d.driver_id, d.vehicle_category, d.current_locality_id,
                d.preferred_operating_locality_id, d.preferred_destination_zone,
                d.preferred_destination_locality_id, d.preference_mode,
                1 if d.open_to_any_destination else 0,
                d.end_of_shift_locality_id, d.max_pickup_km,
                d.shift_remaining_min, d.data_source,
            )
            for d in drivers
        ],
    )
    conn.executemany(
        "INSERT INTO ride_requests VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (
                r.request_id, r.batch_window_id, r.time_period,
                1 if r.is_night_hours else 0, r.pickup_locality_id,
                r.dropoff_locality_id, r.vehicle_category, r.luggage_items,
                r.max_wait_min, 1 if r.willing_upfront_variation else 0,
                r.data_source,
            )
            for r in requests
        ],
    )
    conn.executemany(
        """
        INSERT INTO match_results (
            algorithm, request_id, batch_window_id, time_period, vehicle_category,
            pickup_locality_id, dropoff_locality_id, dropoff_tier, matched,
            driver_id, driver_preference_mode, refusal_count, pickup_distance_km,
            pickup_wait_min, trip_distance_km, estimated_empty_return_km,
            preference_compatibility, match_score_100, rta_standard_fare_inr,
            quoted_fare_inr, actual_paid_fare_inr, informal_overcharge_inr,
            applied_multiplier, fare_compliant, used_upfront_variation,
            driver_net_earnings_per_km_inr, unmatched_reason
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (
                o.algorithm, o.request_id, o.batch_window_id, o.time_period,
                o.vehicle_category, o.pickup_locality_id, o.dropoff_locality_id,
                o.dropoff_tier, 1 if o.matched else 0, o.driver_id,
                o.driver_preference_mode, o.refusal_count, o.pickup_distance_km,
                o.pickup_wait_min, o.trip_distance_km, o.estimated_empty_return_km,
                o.preference_compatibility, o.composite_score,
                o.rta_standard_fare_inr, o.quoted_fare_inr, o.actual_paid_fare_inr,
                o.informal_overcharge_inr, o.applied_multiplier,
                1 if o.fare_compliant else 0, 1 if o.used_upfront_variation else 0,
                o.driver_net_earnings_per_km_inr, o.unmatched_reason,
            )
            for o in outcomes
        ],
    )
    conn.executemany(
        "INSERT INTO sensitivity_sweep VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (
                row["any_dest_share"], row["alpha"],
                row["pickup_weight_pct"], row["preference_weight_pct"],
                row["match_rate_pct"], row["peripheral_match_rate_pct"],
                row["avg_pickup_wait_min"], row["avg_empty_return_km"],
                row["avg_driver_match_pct"], row["driver_earnings_per_km"],
                row["rta_compliance_pct"],
            )
            for row in sweep_rows
        ],
    )
    conn.commit()
  finally:
    conn.close()


def run_named_sql_queries(
    db_path: str, queries_sql_path: str = ""
) -> Dict[str, List[Dict[str, Any]]]:
  """Runs all 8 analytical SQL queries in analytics_queries.sql."""
  sql_file = queries_sql_path or os.path.join(
      os.path.dirname(os.path.abspath(__file__)), "analytics_queries.sql"
  )
  with open(sql_file, "r", encoding="utf-8") as f:
    raw = f.read()

  query_names = [
      "q1_overall_comparison",
      "q2_area_type_tradeoffs",
      "q3_vehicle_earnings",
      "q4_time_period_performance",
      "q5_kothrud_hinjawadi_corridor",
      "q6_peripheral_suburbs",
      "q7_driver_preference_modes",
      "q8_sensitivity_sweep",
  ]
  statements = [s.strip() for s in raw.split(";") if s.strip()]
  results: Dict[str, List[Dict[str, Any]]] = {}

  conn = sqlite3.connect(db_path)
  conn.row_factory = sqlite3.Row
  try:
    for idx, stmt in enumerate(statements):
      name = query_names[idx] if idx < len(query_names) else f"q{idx + 1}"
      cur = conn.execute(stmt)
      results[name] = [dict(r) for r in cur.fetchall()]
  finally:
    conn.close()
  return results