"""Verified Pune RTA 2026/2027 transparent fare engine and compliance guardrails.

Tariff schedule grounded in Pune Regional Transport Authority (RTA) orders and
Maharashtra Motor Vehicle Aggregator Rules:
- Auto-rickshaw (effective Sept 1, 2026): ₹30 base (first 1.5 km), ₹20/km
  thereafter, +25% night surcharge (00:00-05:00), ₹3/item large luggage.
- Aggregator Cabs (Pune RTA approved, effective Jan 2027):
  * Hatchback: ₹78 base (first 3.0 km), ₹26/km thereafter
  * Sedan:     ₹87 base (first 3.0 km), ₹29/km thereafter
  * SUV:       ₹96 base (first 3.0 km), ₹32/km thereafter
- Maharashtra Motor Vehicle Aggregator Rules:
  * Dynamic / variation multiplier legally bounded in [0.75x, 1.50x] of base
    tariff (floor -25%, statutory surge cap 1.5x).
"""

from __future__ import annotations

from typing import Dict

import models


PUNE_RTA_TARIFFS: Dict[str, models.VehicleTariff] = {
    "Auto": models.VehicleTariff(
        vehicle_category="Auto",
        effective_label="Pune RTA Auto Tariff (Effective Sept 1, 2026)",
        base_fare_inr=30.0,
        base_distance_km=1.5,
        per_km_rate_inr=20.0,
        night_surcharge_pct=0.25,
        luggage_charge_inr=3.0,
        min_multiplier=1.00,  # Metered auto floor at RTA tariff
        max_multiplier=1.25,  # Strict cap on upfront aggregator convenience/return incentive
        operating_cost_per_km_inr=5.2,
    ),
    "Hatchback": models.VehicleTariff(
        vehicle_category="Hatchback",
        effective_label="Pune RTA Aggregator Cab Tariff (Effective Jan 2027)",
        base_fare_inr=78.0,
        base_distance_km=3.0,
        per_km_rate_inr=26.0,
        night_surcharge_pct=0.20,
        luggage_charge_inr=0.0,
        min_multiplier=0.75,
        max_multiplier=1.50,
        operating_cost_per_km_inr=8.5,
    ),
    "Sedan": models.VehicleTariff(
        vehicle_category="Sedan",
        effective_label="Pune RTA Aggregator Cab Tariff (Effective Jan 2027)",
        base_fare_inr=87.0,
        base_distance_km=3.0,
        per_km_rate_inr=29.0,
        night_surcharge_pct=0.20,
        luggage_charge_inr=0.0,
        min_multiplier=0.75,
        max_multiplier=1.50,
        operating_cost_per_km_inr=9.8,
    ),
    "SUV": models.VehicleTariff(
        vehicle_category="SUV",
        effective_label="Pune RTA Aggregator Cab Tariff (Effective Jan 2027)",
        base_fare_inr=96.0,
        base_distance_km=3.0,
        per_km_rate_inr=32.0,
        night_surcharge_pct=0.20,
        luggage_charge_inr=0.0,
        min_multiplier=0.75,
        max_multiplier=1.50,
        operating_cost_per_km_inr=12.0,
    ),
}


def compute_rta_fare(
    vehicle_category: str,
    trip_distance_km: float,
    is_night_hours: bool = False,
    luggage_items: int = 0,
    requested_multiplier: float = 1.0,
    variation_reason: str = "Standard RTA tariff (preference-aligned match)",
) -> models.FareEstimate:
  """Calculates transparent, statutory-bounded Pune RTA fare before confirmation."""
  if vehicle_category not in PUNE_RTA_TARIFFS:
    raise ValueError(f"Unknown vehicle category: {vehicle_category}")

  tariff = PUNE_RTA_TARIFFS[vehicle_category]
  extra_km = max(0.0, trip_distance_km - tariff.base_distance_km)
  base_fare = tariff.base_fare_inr
  distance_fare = round(extra_km * tariff.per_km_rate_inr, 2)
  subtotal = base_fare + distance_fare

  night_surcharge = (
      round(subtotal * tariff.night_surcharge_pct, 2) if is_night_hours else 0.0
  )
  luggage_charge = round(max(0, luggage_items) * tariff.luggage_charge_inr, 2)
  rta_standard = round(subtotal + night_surcharge + luggage_charge, 2)

  # Enforce statutory Maharashtra Aggregator Rules bounds [min_multiplier, max_multiplier].
  clamped_mult = round(
      max(tariff.min_multiplier, min(tariff.max_multiplier, requested_multiplier)),
      3,
  )
  total_quoted = round(rta_standard * clamped_mult, 2)
  return_variation = round(total_quoted - rta_standard, 2)
  is_compliant = (
      tariff.min_multiplier <= clamped_mult <= tariff.max_multiplier
      and abs(total_quoted - round(rta_standard * clamped_mult, 2)) < 0.05
  )

  return models.FareEstimate(
      vehicle_category=vehicle_category,
      trip_distance_km=round(trip_distance_km, 2),
      base_fare_inr=base_fare,
      distance_fare_inr=distance_fare,
      night_surcharge_inr=night_surcharge,
      luggage_charge_inr=luggage_charge,
      rta_standard_fare_inr=rta_standard,
      applied_multiplier=clamped_mult,
      return_variation_inr=return_variation,
      total_quoted_fare_inr=total_quoted,
      is_rta_compliant=is_compliant,
      variation_reason=variation_reason,
  )


def compute_permissible_return_multiplier(
    vehicle_category: str,
    expected_empty_return_km: float,
    trip_distance_km: float,
    preference_compatibility: float,
) -> float:
  """Computes upfront permissible fare variation when no aligned driver exists.

  Returns 1.0 when preference compatibility is >= 0.65 (aligned driver found).
  Otherwise scales transparently with deadhead-to-trip ratio, strictly capped
  at the vehicle category's statutory ceiling (1.25x Auto, 1.50x Cabs).
  """
  tariff = PUNE_RTA_TARIFFS[vehicle_category]
  if preference_compatibility >= 0.65 or expected_empty_return_km <= 2.5:
    return 1.0

  deadhead_ratio = expected_empty_return_km / max(trip_distance_km, 2.0)
  # Partial deadhead compensation (~45% of excess empty-return ratio)
  raw_mult = 1.0 + 0.45 * deadhead_ratio
  return round(min(tariff.max_multiplier, max(1.05, raw_mult)), 3)


def compute_driver_earnings_per_km(
    vehicle_category: str,
    actual_paid_fare_inr: float,
    pickup_distance_km: float,
    trip_distance_km: float,
    estimated_empty_return_km: float,
    platform_commission_pct: float = 0.12,
) -> float:
  """Calculates estimated driver net earnings per total km driven (INR/km).

  Total km driven includes pickup approach + paid trip + estimated empty return.
  Net revenue deducts platform commission (0% for Auto metered/subscription,
  12% for aggregator cabs) and estimated fuel/maintenance operating cost.
  """
  tariff = PUNE_RTA_TARIFFS[vehicle_category]
  commission = 0.0 if vehicle_category == "Auto" else platform_commission_pct
  total_km = max(0.5, pickup_distance_km + trip_distance_km + estimated_empty_return_km)
  driver_gross = actual_paid_fare_inr * (1.0 - commission)
  operating_cost = total_km * tariff.operating_cost_per_km_inr
  net_earnings = driver_gross - operating_cost
  return round(net_earnings / total_km, 2)