"""CabWise ride matching engine: 3 algorithms, 100-pt utility score, Hungarian batching & Pareto sweep.

Compares three matching approaches on the exact same 1,200 simulated Pune rides:
1. Baseline_Nearest:      Always picks the closest available driver (alpha = 0.0; ignores preferences).
2. CabWise_Online:        Scores nearby drivers with U(d, r) at default alpha = 0.65 and matches
                          each ride immediately one-by-one (greedy).
3. CabWise_Batch_Optimal: Collects requests in each 2-minute window (~12 rides vs. 120 active drivers)
                          and solves global 1-to-1 assignment via SciPy's Hungarian algorithm
                          (`scipy.optimize.linear_sum_assignment`) with peripheral priority weights.

Utility formula (default alpha = 0.65 -> 35 pts Pickup + 35.75 pts Compatibility + 29.25 pts Deadhead):
    U(d, r) = (1 - alpha) * S_pickup + alpha * (0.55 * Compatibility + 0.45 * S_deadhead)
"""

from __future__ import annotations

from collections import defaultdict
import math
import random
from typing import Any, Dict, List, Optional, Sequence, Tuple

try:
  from scipy.optimize import linear_sum_assignment as _scipy_lsa
except ImportError:
  _scipy_lsa = None

import models
import pune_network
import rta_fare
import simulator


DEFAULT_ALPHA = 0.65
PERIPHERAL_PRIORITY_BONUS_PTS = 6.0
STANDARD_RTA_BONUS_PTS = 4.0
INFEASIBLE_COST = 1_000_000.0


def _hungarian_solve(cost_matrix: List[List[float]]) -> Tuple[List[int], List[int]]:
  """Solves rectangular linear sum assignment via SciPy (with exact pure-Python fallback)."""
  if _scipy_lsa is not None:
    row_ind, col_ind = _scipy_lsa(cost_matrix)
    return [int(r) for r in row_ind], [int(c) for c in col_ind]

  # Exact Kuhn-Munkres / Jonker-Volgenant shortest-augmenting-path solver (n <= m)
  n = len(cost_matrix)
  if n == 0:
    return [], []
  m = len(cost_matrix[0])
  transposed = False
  mat = cost_matrix
  if n > m:
    mat = [[cost_matrix[r][c] for r in range(n)] for c in range(m)]
    n, m = m, n
    transposed = True

  u = [0.0] * (n + 1)
  v = [0.0] * (m + 1)
  p = [0] * (m + 1)
  way = [0] * (m + 1)

  for i in range(1, n + 1):
    p[0] = i
    j0 = 0
    minv = [float("inf")] * (m + 1)
    used = [False] * (m + 1)
    while True:
      used[j0] = True
      i0 = p[j0]
      delta = float("inf")
      j1 = 0
      row_i0 = mat[i0 - 1]
      for j in range(1, m + 1):
        if not used[j]:
          cur = row_i0[j - 1] - u[i0] - v[j]
          if cur < minv[j]:
            minv[j] = cur
            way[j] = j0
          if minv[j] < delta:
            delta = minv[j]
            j1 = j
      for j in range(m + 1):
        if used[j]:
          u[p[j]] += delta
          v[j] -= delta
        else:
          minv[j] -= delta
      j0 = j1
      if p[j0] == 0:
        break
    while True:
      j1 = way[j0]
      p[j0] = p[j1]
      j0 = j1
      if j0 == 0:
        break

  assignment = [-1] * n
  for j in range(1, m + 1):
    if p[j] > 0:
      assignment[p[j] - 1] = j - 1

  if transposed:
    return [assignment[c] for c in range(n)], list(range(n))
  return list(range(n)), assignment


def compute_driver_match_pct(
    network: pune_network.PuneRoadNetwork,
    driver: models.DriverProfile,
    request: models.RideRequest,
) -> float:
  """Returns how well a trip fits a driver's preference on a 0.0 to 1.0 scale."""
  pickup_id = request.pickup_locality_id
  dropoff_id = request.dropoff_locality_id
  dropoff = network.localities[dropoff_id]
  trip_km = network.road_distance_km(pickup_id, dropoff_id)

  # 1. Flexible driver (open to any destination)
  if driver.open_to_any_destination or driver.preference_mode == "ANY_DESTINATION":
    return round(min(0.96, 0.72 + 0.25 * dropoff.return_demand_prob), 3)

  # 2. End-of-shift driver heading home
  if driver.preference_mode == "END_OF_SHIFT_RETURN" and driver.end_of_shift_locality_id:
    home_id = driver.end_of_shift_locality_id
    if dropoff_id == home_id:
      return 1.0
    dist_before = network.road_distance_km(pickup_id, home_id)
    dist_after = network.road_distance_km(dropoff_id, home_id)
    progress = max(-1.0, min(1.0, (dist_before - dist_after) / max(trip_km, 1.5)))
    if dist_after <= 3.5:
      return 0.90
    return round(max(0.08, min(0.92, 0.50 + 0.38 * progress)), 3)

  # 3. Direction-bound driver (e.g., wants trips toward Hinjawadi)
  if driver.preference_mode == "DIRECTION_BOUND" and driver.preferred_destination_locality_id:
    target_id = driver.preferred_destination_locality_id
    if dropoff_id == target_id:
      return 1.0
    if driver.preferred_destination_zone and dropoff.zone == driver.preferred_destination_zone:
      return 0.88
    dist_to_target = network.road_distance_km(dropoff_id, target_id)
    trip_bearing = network.bearing_deg(pickup_id, dropoff_id)
    target_bearing = network.bearing_deg(pickup_id, target_id)
    dir_align = pune_network.angular_alignment(trip_bearing, target_bearing)
    proximity_bonus = 0.25 * math.exp(-dist_to_target / 6.0)
    return round(max(0.08, min(0.92, 0.10 + 0.65 * dir_align + proximity_bonus)), 3)

  # 4. Locality-bound driver (prefers staying near their home operating area)
  base_id = driver.preferred_operating_locality_id
  if dropoff_id == base_id:
    return 1.0
  dist_from_base = network.road_distance_km(dropoff_id, base_id)
  stay_close = math.exp(-dist_from_base / 7.5)
  same_zone = 0.12 if dropoff.zone == network.localities[base_id].zone else 0.0
  easy_return = 0.08 if dropoff.return_demand_prob >= 0.85 else 0.0
  return round(max(0.08, min(0.95, stay_close + same_zone + easy_return)), 3)


def compute_match_score_100(
    pickup_eta_min: float,
    driver_match_ratio: float,
    empty_return_km: float,
    alpha: Optional[float] = None,
    pickup_weight_pts: Optional[int] = None,
    preference_weight_pts: Optional[int] = None,
) -> float:
  """Computes CabWise 100-point Match Score via U(d, r).

  U(d, r) = (1 - alpha) * S_pickup + alpha * (0.55 * Compatibility + 0.45 * S_deadhead)
  At default alpha = 0.65: 35.0 pts Pickup + 35.75 pts Compatibility + 29.25 pts Deadhead.
  Accepts either `alpha` (0.0-1.0) or legacy `preference_weight_pts` (0-100).
  """
  if alpha is None:
    if preference_weight_pts is not None:
      alpha = max(0.0, min(1.0, float(preference_weight_pts) / 100.0))
    elif pickup_weight_pts is not None:
      alpha = max(0.0, min(1.0, 1.0 - float(pickup_weight_pts) / 100.0))
    else:
      alpha = DEFAULT_ALPHA

  s_pickup = max(0.0, 1.0 - (pickup_eta_min / 18.0))
  s_deadhead = max(0.0, 1.0 - (empty_return_km / 18.0))
  utility = (1.0 - alpha) * s_pickup + alpha * (
      0.55 * driver_match_ratio + 0.45 * s_deadhead
  )
  return round(100.0 * utility, 1)


def _resolve_alpha(
    alpha: Optional[float],
    pickup_weight_pts: Optional[int],
    preference_weight_pts: Optional[int],
) -> float:
  if alpha is not None:
    return max(0.0, min(1.0, float(alpha)))
  if preference_weight_pts is not None:
    return max(0.0, min(1.0, float(preference_weight_pts) / 100.0))
  if pickup_weight_pts is not None:
    return max(0.0, min(1.0, 1.0 - float(pickup_weight_pts) / 100.0))
  return DEFAULT_ALPHA


def _intra_area_pickup_offset(driver_id: str, request_id: str) -> float:
  """Small within-locality pickup distance in km (keeps Kothrud example clear)."""
  if driver_id in ("DRV-0001", "DRV-0003"):
    return 0.45
  if driver_id in ("DRV-0002", "DRV-0004"):
    return 1.15
  rng = random.Random(f"{driver_id}:{request_id}")
  return round(rng.uniform(0.35, 1.45), 2)


def _old_way_refusal_chance(
    driver_match: float,
    empty_return_km: float,
    trip_km: float,
    pickup_km: float,
    driver_max_pickup_km: float,
) -> float:
  """Chance a driver cancels when assigned a ride that ignores their preference."""
  if pickup_km > driver_max_pickup_km + 1.5:
    return 0.72
  if driver_match >= 0.68 and empty_return_km <= 3.0:
    return 0.04
  mismatch = max(0.0, 0.75 - driver_match)
  deadhead_ratio = min(1.5, empty_return_km / max(trip_km, 2.0))
  return min(0.78, max(0.04, 0.08 + 0.62 * mismatch + 0.24 * deadhead_ratio))


def _cabwise_refusal_chance(
    driver_match: float,
    used_upfront_fee: bool,
    applied_multiplier: float,
) -> float:
  """Low cancellation chance when trip fits driver preference or pays upfront."""
  if driver_match >= 0.65:
    return 0.025
  if used_upfront_fee and applied_multiplier >= 1.10:
    return 0.06
  return 0.16


def _unmatched_result(
    algorithm: str,
    network: pune_network.PuneRoadNetwork,
    req: models.RideRequest,
    refusals: int,
    reason: str,
) -> models.MatchOutcome:
  trip_km = network.road_distance_km(req.pickup_locality_id, req.dropoff_locality_id)
  std_fare = rta_fare.compute_rta_fare(
      req.vehicle_category, trip_km, req.is_night_hours, req.luggage_items
  )
  return models.MatchOutcome(
      algorithm=algorithm,
      request_id=req.request_id,
      batch_window_id=req.batch_window_id,
      time_period=req.time_period,
      vehicle_category=req.vehicle_category,
      pickup_locality_id=req.pickup_locality_id,
      dropoff_locality_id=req.dropoff_locality_id,
      dropoff_tier=network.localities[req.dropoff_locality_id].tier,
      matched=False,
      driver_id=None,
      driver_preference_mode=None,
      refusal_count=refusals,
      pickup_distance_km=0.0,
      pickup_wait_min=0.0,
      trip_distance_km=trip_km,
      estimated_empty_return_km=0.0,
      preference_compatibility=0.0,
      composite_score=0.0,
      rta_standard_fare_inr=std_fare.rta_standard_fare_inr,
      quoted_fare_inr=std_fare.total_quoted_fare_inr,
      actual_paid_fare_inr=0.0,
      informal_overcharge_inr=0.0,
      applied_multiplier=1.0,
      fare_compliant=True,
      used_upfront_variation=False,
      driver_net_earnings_per_km_inr=0.0,
      unmatched_reason=reason,
  )


def _evaluate_candidate(
    network: pune_network.PuneRoadNetwork,
    drv: models.DriverProfile,
    req: models.RideRequest,
    trip_km: float,
    alpha: float,
) -> Optional[Dict[str, Any]]:
  """Checks hard filters and scores one eligible (driver, request) pair."""
  if drv.vehicle_category != req.vehicle_category:
    return None
  off = _intra_area_pickup_offset(drv.driver_id, req.request_id)
  p_km = network.pickup_distance_km(drv.current_locality_id, req.pickup_locality_id, off)
  match_pct = compute_driver_match_pct(network, drv, req)
  max_allowed = min(8.0, drv.max_pickup_km + (2.0 if match_pct >= 0.65 else 0.5))
  if p_km > max_allowed:
    return None

  eta = network.pickup_eta_min(
      drv.current_locality_id, req.pickup_locality_id, req.time_period, off
  )
  if eta > req.max_wait_min + 3.0:
    return None

  empty_km = network.expected_empty_return_km(req.dropoff_locality_id, drv)
  needs_upfront_fee = match_pct < 0.65 and empty_km > 2.5
  if needs_upfront_fee:
    if not req.willing_upfront_variation and match_pct < 0.45:
      return None
    mult = (
        rta_fare.compute_permissible_return_multiplier(
            req.vehicle_category, empty_km, trip_km, match_pct
        )
        if req.willing_upfront_variation
        else 1.0
    )
    reason = (
        "Upfront legal return fee (no matching driver nearby)"
        if mult > 1.0
        else "Standard Pune RTA fare"
    )
  else:
    mult = 1.0
    reason = "Standard Pune RTA fare (driver preference matched)"

  fare = rta_fare.compute_rta_fare(
      req.vehicle_category,
      trip_km,
      req.is_night_hours,
      req.luggage_items,
      requested_multiplier=mult,
      variation_reason=reason,
  )
  score_100 = compute_match_score_100(eta, match_pct, empty_km, alpha=alpha)
  return {
      "driver": drv,
      "p_km": p_km,
      "eta": eta,
      "empty_km": empty_km,
      "match_pct": match_pct,
      "score_100": score_100,
      "fare": fare,
      "used_fee": mult > 1.0,
  }


def _build_matched_outcome(
    algorithm: str,
    network: pune_network.PuneRoadNetwork,
    req: models.RideRequest,
    trip_km: float,
    picked: Dict[str, Any],
    refusals: int,
    extra_batch_wait_min: float = 0.0,
) -> models.MatchOutcome:
  drv: models.DriverProfile = picked["driver"]
  fare_est: models.FareEstimate = picked["fare"]
  total_wait = round(picked["eta"] + extra_batch_wait_min + refusals * 2.4, 2)
  earn_km = rta_fare.compute_driver_earnings_per_km(
      req.vehicle_category,
      fare_est.total_quoted_fare_inr,
      picked["p_km"],
      trip_km,
      picked["empty_km"],
  )
  return models.MatchOutcome(
      algorithm=algorithm,
      request_id=req.request_id,
      batch_window_id=req.batch_window_id,
      time_period=req.time_period,
      vehicle_category=req.vehicle_category,
      pickup_locality_id=req.pickup_locality_id,
      dropoff_locality_id=req.dropoff_locality_id,
      dropoff_tier=network.localities[req.dropoff_locality_id].tier,
      matched=True,
      driver_id=drv.driver_id,
      driver_preference_mode=drv.preference_mode,
      refusal_count=refusals,
      pickup_distance_km=picked["p_km"],
      pickup_wait_min=total_wait,
      trip_distance_km=trip_km,
      estimated_empty_return_km=picked["empty_km"],
      preference_compatibility=picked["match_pct"],
      composite_score=picked["score_100"],
      rta_standard_fare_inr=fare_est.rta_standard_fare_inr,
      quoted_fare_inr=fare_est.total_quoted_fare_inr,
      actual_paid_fare_inr=fare_est.total_quoted_fare_inr,
      informal_overcharge_inr=0.0,
      applied_multiplier=fare_est.applied_multiplier,
      fare_compliant=fare_est.is_rta_compliant,
      used_upfront_variation=picked["used_fee"],
      driver_net_earnings_per_km_inr=earn_km,
  )


def run_baseline_nearest(
    network: pune_network.PuneRoadNetwork,
    drivers: List[models.DriverProfile],
    requests: List[models.RideRequest],
    max_search_km: float = 8.0,
    seed: int = 2026,
) -> List[models.MatchOutcome]:
  """Algorithm 1 — Baseline_Nearest: Always picks closest driver (alpha = 0.0)."""
  by_batch: Dict[int, List[models.RideRequest]] = defaultdict(list)
  for req in requests:
    by_batch[req.batch_window_id].append(req)

  outcomes: List[models.MatchOutcome] = []
  for batch_id in sorted(by_batch.keys()):
    pool = simulator.driver_pool_by_batch(drivers, batch_id)
    busy_ids = set()

    for req in by_batch[batch_id]:
      rng = random.Random(f"old:{seed}:{req.request_id}")
      trip_km = network.road_distance_km(req.pickup_locality_id, req.dropoff_locality_id)
      std_fare = rta_fare.compute_rta_fare(
          req.vehicle_category, trip_km, req.is_night_hours, req.luggage_items
      )

      nearby: List[Tuple[float, float, models.DriverProfile]] = []
      for drv in pool:
        if drv.driver_id in busy_ids or drv.vehicle_category != req.vehicle_category:
          continue
        off = _intra_area_pickup_offset(drv.driver_id, req.request_id)
        p_km = network.pickup_distance_km(drv.current_locality_id, req.pickup_locality_id, off)
        if p_km <= max_search_km:
          eta = network.pickup_eta_min(
              drv.current_locality_id, req.pickup_locality_id, req.time_period, off
          )
          nearby.append((p_km, eta, drv))

      nearby.sort(key=lambda x: (x[0], x[1], x[2].driver_id))
      if not nearby:
        outcomes.append(_unmatched_result("Baseline_Nearest", network, req, 0, "No nearby driver"))
        continue

      refusals = 0
      chosen = None
      for p_km, eta, drv in nearby[:3]:
        match_pct = compute_driver_match_pct(network, drv, req)
        empty_km = network.expected_empty_return_km(req.dropoff_locality_id, drv)
        if rng.random() < _old_way_refusal_chance(match_pct, empty_km, trip_km, p_km, drv.max_pickup_km):
          refusals += 1
          continue
        chosen = (p_km, eta, drv, match_pct, empty_km)
        break

      if chosen is None:
        outcomes.append(
            _unmatched_result("Baseline_Nearest", network, req, refusals, "Drivers cancelled")
        )
        continue

      p_km, eta, drv, match_pct, empty_km = chosen
      busy_ids.add(drv.driver_id)
      total_wait = round(eta + refusals * 3.2, 2)

      # Simulate informal off-app extra cash demands on bad mismatches
      extra_cash = 0.0
      if match_pct < 0.55 and empty_km >= 4.0 and rng.random() < 0.58:
        extra_cash = round(min(160.0, max(30.0, empty_km * 11.5)), 0)

      paid_fare = round(std_fare.total_quoted_fare_inr + extra_cash, 2)
      score_100 = compute_match_score_100(total_wait, match_pct, empty_km, alpha=DEFAULT_ALPHA)
      earn_km = rta_fare.compute_driver_earnings_per_km(
          req.vehicle_category, paid_fare, p_km, trip_km, empty_km
      )
      outcomes.append(
          models.MatchOutcome(
              algorithm="Baseline_Nearest",
              request_id=req.request_id,
              batch_window_id=req.batch_window_id,
              time_period=req.time_period,
              vehicle_category=req.vehicle_category,
              pickup_locality_id=req.pickup_locality_id,
              dropoff_locality_id=req.dropoff_locality_id,
              dropoff_tier=network.localities[req.dropoff_locality_id].tier,
              matched=True,
              driver_id=drv.driver_id,
              driver_preference_mode=drv.preference_mode,
              refusal_count=refusals,
              pickup_distance_km=p_km,
              pickup_wait_min=total_wait,
              trip_distance_km=trip_km,
              estimated_empty_return_km=empty_km,
              preference_compatibility=match_pct,
              composite_score=score_100,
              rta_standard_fare_inr=std_fare.rta_standard_fare_inr,
              quoted_fare_inr=std_fare.total_quoted_fare_inr,
              actual_paid_fare_inr=paid_fare,
              informal_overcharge_inr=extra_cash,
              applied_multiplier=1.0,
              fare_compliant=(extra_cash == 0.0),
              used_upfront_variation=False,
              driver_net_earnings_per_km_inr=earn_km,
          )
      )
  return outcomes


def run_cabwise_online(
    network: pune_network.PuneRoadNetwork,
    drivers: List[models.DriverProfile],
    requests: List[models.RideRequest],
    alpha: Optional[float] = None,
    pickup_weight_pts: Optional[int] = None,
    preference_weight_pts: Optional[int] = None,
    seed: int = 2026,
) -> List[models.MatchOutcome]:
  """Algorithm 2 — CabWise_Online: Greedy one-by-one dispatch using 100-pt score U(d, r)."""
  eff_alpha = _resolve_alpha(alpha, pickup_weight_pts, preference_weight_pts)
  by_batch: Dict[int, List[models.RideRequest]] = defaultdict(list)
  for req in requests:
    by_batch[req.batch_window_id].append(req)

  outcomes: List[models.MatchOutcome] = []
  for batch_id in sorted(by_batch.keys()):
    pool = simulator.driver_pool_by_batch(drivers, batch_id)
    busy_ids = set()

    for req in by_batch[batch_id]:
      rng = random.Random(f"cabwise:{seed}:{req.request_id}")
      trip_km = network.road_distance_km(req.pickup_locality_id, req.dropoff_locality_id)
      candidates: List[Dict[str, Any]] = []

      for drv in pool:
        if drv.driver_id in busy_ids:
          continue
        cand = _evaluate_candidate(network, drv, req, trip_km, eff_alpha)
        if cand is not None:
          candidates.append(cand)

      if not candidates:
        outcomes.append(
            _unmatched_result("CabWise_Online", network, req, 0, "No compatible driver in range")
        )
        continue

      # Prefer standard 1.00x RTA matches first, then highest 100-point score
      candidates.sort(
          key=lambda c: (0 if c["used_fee"] else 1, c["score_100"], -c["eta"]),
          reverse=True,
      )

      refusals = 0
      picked = None
      for cand in candidates[:3]:
        fare_est: models.FareEstimate = cand["fare"]
        if rng.random() < _cabwise_refusal_chance(
            cand["match_pct"], cand["used_fee"], fare_est.applied_multiplier
        ):
          refusals += 1
          continue
        picked = cand
        break

      if picked is None:
        outcomes.append(
            _unmatched_result("CabWise_Online", network, req, refusals, "Eligible drivers declined")
        )
        continue

      busy_ids.add(picked["driver"].driver_id)
      outcomes.append(
          _build_matched_outcome("CabWise_Online", network, req, trip_km, picked, refusals)
      )
  return outcomes


def run_cabwise_batch_optimal(
    network: pune_network.PuneRoadNetwork,
    drivers: List[models.DriverProfile],
    requests: List[models.RideRequest],
    alpha: Optional[float] = None,
    pickup_weight_pts: Optional[int] = None,
    preference_weight_pts: Optional[int] = None,
    batch_window_wait_min: float = 0.65,
    seed: int = 2026,
) -> List[models.MatchOutcome]:
  """Algorithm 3 — CabWise_Batch_Optimal: 2-min batch Hungarian global optimizer.

  Collects all ride requests in each 2-minute window (~12 rides vs. 120 active
  drivers), builds a global score matrix incorporating peripheral priority
  weights, and solves optimal 1-to-1 matching via SciPy's `linear_sum_assignment`.
  """
  eff_alpha = _resolve_alpha(alpha, pickup_weight_pts, preference_weight_pts)
  by_batch: Dict[int, List[models.RideRequest]] = defaultdict(list)
  for req in requests:
    by_batch[req.batch_window_id].append(req)

  outcomes: List[models.MatchOutcome] = []
  for batch_id in sorted(by_batch.keys()):
    batch_reqs = by_batch[batch_id]
    pool = simulator.driver_pool_by_batch(drivers, batch_id)
    n_reqs = len(batch_reqs)
    n_drvs = len(pool)

    # Evaluate every eligible (req, drv) pair in this 2-minute window
    cand_map: Dict[Tuple[int, int], Dict[str, Any]] = {}
    trip_kms = [
        network.road_distance_km(r.pickup_locality_id, r.dropoff_locality_id)
        for r in batch_reqs
    ]
    # Cost matrix has n_drvs real columns + n_reqs dummy "unmatched" columns (cost 0.0)
    cost_matrix: List[List[float]] = [
        [INFEASIBLE_COST] * n_drvs + [0.0] * n_reqs for _ in range(n_reqs)
    ]

    for i, req in enumerate(batch_reqs):
      is_peripheral = network.localities[req.dropoff_locality_id].tier == "Peripheral"
      for j, drv in enumerate(pool):
        cand = _evaluate_candidate(network, drv, req, trip_kms[i], eff_alpha)
        if cand is not None:
          cand_map[(i, j)] = cand
          bonus = (
              (STANDARD_RTA_BONUS_PTS if not cand["used_fee"] else 0.0)
              + (PERIPHERAL_PRIORITY_BONUS_PTS if is_peripheral else 0.0)
          )
          # Minimize negative effective score => maximize global batch utility
          cost_matrix[i][j] = -(cand["score_100"] + bonus)

    row_ind, col_ind = _hungarian_solve(cost_matrix)
    assigned_col = {r: c for r, c in zip(row_ind, col_ind)}
    used_driver_ids = {
        pool[c].driver_id for r, c in assigned_col.items() if c < n_drvs and (r, c) in cand_map
    }

    for i, req in enumerate(batch_reqs):
      rng = random.Random(f"batch:{seed}:{req.request_id}")
      # Realistic accumulation delay within a 2-minute batch window (avg ~batch_window_wait_min)
      win_wait = round(rng.uniform(0.15, batch_window_wait_min * 1.85), 2) if n_reqs > 1 else 0.0
      col = assigned_col.get(i, n_drvs)
      if col >= n_drvs or (i, col) not in cand_map:
        outcomes.append(
            _unmatched_result(
                "CabWise_Batch_Optimal", network, req, 0, "No compatible driver in 2-min batch"
            )
        )
        continue

      primary = cand_map[(i, col)]
      refusals = 0
      picked = None

      # Check primary Hungarian assignment acceptance; re-dispatch within batch if refused
      fare_est: models.FareEstimate = primary["fare"]
      if rng.random() < _cabwise_refusal_chance(
          primary["match_pct"], primary["used_fee"], fare_est.applied_multiplier
      ):
        refusals += 1
        used_driver_ids.discard(primary["driver"].driver_id)
        # Re-dispatch to next best unassigned eligible driver in the same batch
        fallbacks = [
            cand_map[(i, j)]
            for j in range(n_drvs)
            if j != col and (i, j) in cand_map and pool[j].driver_id not in used_driver_ids
        ]
        fallbacks.sort(
            key=lambda c: (0 if c["used_fee"] else 1, c["score_100"], -c["eta"]),
            reverse=True,
        )
        for fb in fallbacks[:2]:
          fb_fare: models.FareEstimate = fb["fare"]
          if rng.random() < _cabwise_refusal_chance(
              fb["match_pct"], fb["used_fee"], fb_fare.applied_multiplier
          ):
            refusals += 1
            continue
          picked = fb
          used_driver_ids.add(fb["driver"].driver_id)
          break
      else:
        picked = primary

      if picked is None:
        outcomes.append(
            _unmatched_result(
                "CabWise_Batch_Optimal", network, req, refusals, "Eligible drivers declined"
            )
        )
        continue

      outcomes.append(
          _build_matched_outcome(
              "CabWise_Batch_Optimal",
              network,
              req,
              trip_kms[i],
              picked,
              refusals,
              extra_batch_wait_min=win_wait,
          )
      )
  return outcomes


# Backward-compatible aliases so existing Streamlit / notebook helpers never break
run_old_way_nearest = run_baseline_nearest
run_cabwise_smart = run_cabwise_online


def summarize_kpis(outcomes: Sequence[models.MatchOutcome]) -> Dict[str, float]:
  """Computes core CabWise KPIs plus refusal & peripheral match rate."""
  total = len(outcomes)
  matched = [o for o in outcomes if o.matched]
  n_m = len(matched)
  outer = [o for o in outcomes if o.dropoff_tier == "Peripheral"]
  outer_m = [o for o in outer if o.matched]
  if total == 0 or n_m == 0:
    return {
        "match_rate_pct": 0.0,
        "avg_empty_return_km": 0.0,
        "avg_pickup_wait_min": 0.0,
        "avg_driver_match_pct": 0.0,
        "driver_earnings_per_km": 0.0,
        "rta_compliance_pct": 0.0,
        "peripheral_match_rate_pct": 0.0,
        "avg_refusals": 0.0,
    }
  return {
      "match_rate_pct": round(100.0 * n_m / total, 1),
      "avg_empty_return_km": round(sum(o.estimated_empty_return_km for o in matched) / n_m, 2),
      "avg_pickup_wait_min": round(sum(o.pickup_wait_min for o in matched) / n_m, 2),
      "avg_driver_match_pct": round(100.0 * sum(o.preference_compatibility for o in matched) / n_m, 1),
      "driver_earnings_per_km": round(sum(o.driver_net_earnings_per_km_inr for o in matched) / n_m, 2),
      "rta_compliance_pct": round(100.0 * sum(1 for o in matched if o.fare_compliant) / n_m, 1),
      "peripheral_match_rate_pct": round(100.0 * len(outer_m) / max(1, len(outer)), 1),
      "avg_refusals": round(sum(o.refusal_count for o in outcomes) / total, 3),
  }


def run_sensitivity_sweep(
    network: pune_network.PuneRoadNetwork,
    requests: List[models.RideRequest],
    flex_shares: Sequence[float] = (0.10, 0.25, 0.45),
    alphas: Sequence[float] = (0.00, 0.25, 0.45, 0.65, 0.80, 0.95),
    num_requests_per_run: int = 480,
    num_drivers: int = 300,
    driver_seed: int = 42,
) -> List[Dict[str, Any]]:
  """Experiment 2 — 18-Run Pareto Sensitivity Sweep (3 flex shares x 6 alphas, 480 rides/run)."""
  sub_reqs = requests[:num_requests_per_run]
  rows: List[Dict[str, Any]] = []
  for flex in flex_shares:
    sweep_drivers = simulator.generate_simulated_drivers(
        network, num_drivers=num_drivers, any_dest_share=flex, seed=driver_seed
    )
    for alpha_val in alphas:
      res = run_cabwise_batch_optimal(
          network, sweep_drivers, sub_reqs, alpha=alpha_val, seed=2026
      )
      kpi = summarize_kpis(res)
      rows.append({
          "any_dest_share": round(flex, 2),
          "alpha": round(alpha_val, 2),
          "pickup_weight_pct": int(round((1.0 - alpha_val) * 100)),
          "preference_weight_pct": int(round(alpha_val * 100)),
          "match_rate_pct": kpi["match_rate_pct"],
          "peripheral_match_rate_pct": kpi["peripheral_match_rate_pct"],
          "avg_pickup_wait_min": kpi["avg_pickup_wait_min"],
          "avg_empty_return_km": kpi["avg_empty_return_km"],
          "avg_driver_match_pct": kpi["avg_driver_match_pct"],
          "driver_earnings_per_km": kpi["driver_earnings_per_km"],
          "rta_compliance_pct": kpi["rta_compliance_pct"],
      })
  return rows


def run_kothrud_hinjawadi_example(
    network: pune_network.PuneRoadNetwork,
) -> Dict[str, Any]:
  """2-driver case study from Kothrud to Hinjawadi (15.95 km, ₹414.70 Hatchback)."""
  req = models.RideRequest(
      request_id="CASE-KOT-HJD-01",
      batch_window_id=1,
      time_period="Peak_Morning",
      is_night_hours=False,
      pickup_locality_id="KOT",
      dropoff_locality_id="HJD",
      vehicle_category="Hatchback",
      luggage_items=0,
      max_wait_min=15.0,
      willing_upfront_variation=True,
  )
  driver_1 = models.DriverProfile(
      driver_id="DRV-0001",
      vehicle_category="Hatchback",
      current_locality_id="KOT",
      preferred_operating_locality_id="KOT",
      preferred_destination_zone="Central_West",
      preferred_destination_locality_id=None,
      preference_mode="LOCALITY_BOUND",
      open_to_any_destination=False,
      end_of_shift_locality_id=None,
      max_pickup_km=4.5,
      shift_remaining_min=240,
  )
  driver_2 = models.DriverProfile(
      driver_id="DRV-0002",
      vehicle_category="Hatchback",
      current_locality_id="KOT",
      preferred_operating_locality_id="HJD",
      preferred_destination_zone="West_IT",
      preferred_destination_locality_id="HJD",
      preference_mode="DIRECTION_BOUND",
      open_to_any_destination=False,
      end_of_shift_locality_id=None,
      max_pickup_km=5.5,
      shift_remaining_min=180,
  )
  trip_km = network.road_distance_km("KOT", "HJD")
  std_fare = rta_fare.compute_rta_fare("Hatchback", trip_km, False, 0)

  def _eval(drv: models.DriverProfile, p_km: float, is_cabwise: bool) -> Dict[str, Any]:
    eta = network.pickup_eta_min("KOT", "KOT", "Peak_Morning", p_km)
    match_ratio = compute_driver_match_pct(network, drv, req)
    empty_km = network.expected_empty_return_km("HJD", drv)
    score_100 = compute_match_score_100(eta, match_ratio, empty_km, alpha=DEFAULT_ALPHA)
    refusal = (
        _cabwise_refusal_chance(match_ratio, False, 1.0)
        if is_cabwise
        else _old_way_refusal_chance(match_ratio, empty_km, trip_km, p_km, drv.max_pickup_km)
    )
    earn_km = rta_fare.compute_driver_earnings_per_km(
        "Hatchback", std_fare.total_quoted_fare_inr, p_km, trip_km, empty_km
    )
    return {
        "driver_id": drv.driver_id,
        "preference_mode": drv.preference_mode,
        "pickup_distance_km": p_km,
        "pickup_eta_min": eta,
        "driver_match_pct": round(match_ratio * 100, 1),
        "expected_empty_return_km": empty_km,
        "refusal_risk_pct": round(refusal * 100, 1),
        "match_score_100": score_100,
        "driver_earnings_per_km": earn_km,
    }

  return {
      "corridor": "Kothrud (KOT) -> Hinjawadi Phase 1-3 (HJD)",
      "vehicle_category": "Hatchback",
      "road_distance_km": trip_km,
      "rta_standard_fare_inr": std_fare.rta_standard_fare_inr,
      "old_way_driver": _eval(driver_1, 0.45, is_cabwise=False),
      "cabwise_driver": _eval(driver_2, 1.15, is_cabwise=True),
  }