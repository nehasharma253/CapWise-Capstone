"""Core domain models for CabWise ride matching and fare transparency."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


DATA_SOURCE_SIMULATED = "SIMULATED_OPERATIONAL_SCENARIO"
DATA_SOURCE_GEO = "VERIFIED_PUNE_LOCALITY_COORDINATES"
DATA_SOURCE_RTA = "VERIFIED_PUNE_RTA_2026_2027_SCHEDULE"


@dataclass(frozen=True)
class Locality:
  """Represents a real Pune/PCMC locality node in the road network."""

  locality_id: str
  name: str
  zone: str  # Central, Transit_Hub, West_IT, East_IT, North_PCMC, South, Peripheral
  tier: str  # Core_Transit, IT_Hub, Residential, Peripheral
  lat: float
  lon: float
  return_demand_prob: float  # Probability [0, 1] of securing a return fare within 15 min
  demand_weight: float  # Relative trip generation weight
  data_source: str = DATA_SOURCE_GEO


@dataclass(frozen=True)
class RoadEdge:
  """Undirected arterial road corridor connecting two Pune localities."""

  source_id: str
  target_id: str
  corridor_name: str
  road_distance_km: float
  base_speed_kmph: float


@dataclass(frozen=True)
class VehicleTariff:
  """Pune RTA 2026/2027 statutory fare schedule for a vehicle category."""

  vehicle_category: str  # Auto, Hatchback, Sedan, SUV
  effective_label: str
  base_fare_inr: float
  base_distance_km: float
  per_km_rate_inr: float
  night_surcharge_pct: float  # 0.25 for Auto (00:00-05:00), 0.25 for Cabs if applicable
  luggage_charge_inr: float  # ₹3 per item for Auto
  min_multiplier: float  # 0.75x Maharashtra Aggregator Rules floor (1.0x for metered Auto)
  max_multiplier: float  # 1.50x Maharashtra Aggregator Rules statutory ceiling
  operating_cost_per_km_inr: float  # Estimated fuel + maintenance cost/km (simulated)
  data_source: str = DATA_SOURCE_RTA


@dataclass(frozen=True)
class DriverProfile:
  """Simulated driver with all five dynamic CabWise preference dimensions."""

  driver_id: str
  vehicle_category: str  # Auto, Hatchback, Sedan, SUV
  current_locality_id: str
  preferred_operating_locality_id: str
  preferred_destination_zone: Optional[str]  # Preferred destination zone or None
  preferred_destination_locality_id: Optional[str]  # Target locality for direction/end-of-shift
  preference_mode: str  # LOCALITY_BOUND, DIRECTION_BOUND, END_OF_SHIFT_RETURN, ANY_DESTINATION
  open_to_any_destination: bool
  end_of_shift_locality_id: Optional[str]
  max_pickup_km: float
  shift_remaining_min: int
  data_source: str = DATA_SOURCE_SIMULATED


@dataclass(frozen=True)
class RideRequest:
  """Simulated passenger ride request across Pune localities."""

  request_id: str
  batch_window_id: int  # 2-minute dispatch batch index
  time_period: str  # Peak_Morning, Midday, Peak_Evening, Late_Evening, Night
  is_night_hours: bool  # True during 00:00-05:00
  pickup_locality_id: str
  dropoff_locality_id: str
  vehicle_category: str
  luggage_items: int
  max_wait_min: float
  willing_upfront_variation: bool  # Passenger accepts legally permissible upfront variation if needed
  data_source: str = DATA_SOURCE_SIMULATED


@dataclass(frozen=True)
class FareEstimate:
  """Transparent pre-confirmation RTA-compliant fare breakdown."""

  vehicle_category: str
  trip_distance_km: float
  base_fare_inr: float
  distance_fare_inr: float
  night_surcharge_inr: float
  luggage_charge_inr: float
  rta_standard_fare_inr: float
  applied_multiplier: float
  return_variation_inr: float
  total_quoted_fare_inr: float
  is_rta_compliant: bool
  variation_reason: str


@dataclass(frozen=True)
class MatchOutcome:
  """Evaluation record for one ride request under a specific matching algorithm."""

  algorithm: str  # Baseline_Nearest, CabWise_Online, CabWise_Batch_Optimal
  request_id: str
  batch_window_id: int
  time_period: str
  vehicle_category: str
  pickup_locality_id: str
  dropoff_locality_id: str
  dropoff_tier: str
  matched: bool
  driver_id: Optional[str]
  driver_preference_mode: Optional[str]
  refusal_count: int
  pickup_distance_km: float
  pickup_wait_min: float
  trip_distance_km: float
  estimated_empty_return_km: float
  preference_compatibility: float  # [0.0, 1.0]
  composite_score: float
  rta_standard_fare_inr: float
  quoted_fare_inr: float
  actual_paid_fare_inr: float
  informal_overcharge_inr: float
  applied_multiplier: float
  fare_compliant: bool
  used_upfront_variation: bool
  driver_net_earnings_per_km_inr: float
  unmatched_reason: str = ""
  notes: str = field(default="")