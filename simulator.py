"""Deterministic simulated Pune operational dataset generator.

IMPORTANT PROVENANCE NOTICE:
While Pune locality coordinates (24 localities), arterial road topology, and
Pune RTA 2026/2027 fare schedules are grounded in verified public sources,
real-time driver availability, declared driver preferences, and individual
ride requests are SIMULATED operational scenarios (clearly tagged via
data_source = 'SIMULATED_OPERATIONAL_SCENARIO').
"""

from __future__ import annotations

import random
from typing import Dict, List, Tuple

import models
import pune_network


VEHICLE_WEIGHTS: List[Tuple[str, float]] = [
    ("Auto", 0.45),
    ("Hatchback", 0.30),
    ("Sedan", 0.15),
    ("SUV", 0.10),
]

TIME_PERIOD_WEIGHTS: List[Tuple[str, float]] = [
    ("Peak_Morning", 0.28),
    ("Midday", 0.22),
    ("Peak_Evening", 0.30),
    ("Late_Evening", 0.12),
    ("Night", 0.08),
]


def _weighted_choice(rng: random.Random, items: List[Tuple[str, float]]) -> str:
  labels = [x[0] for x in items]
  weights = [x[1] for x in items]
  return rng.choices(labels, weights=weights, k=1)[0]


def generate_simulated_drivers(
    network: pune_network.PuneRoadNetwork,
    num_drivers: int = 300,
    any_dest_share: float = 0.25,
    seed: int = 42,
) -> List[models.DriverProfile]:
  """Generates simulated Pune drivers with all 5 CabWise preference attributes."""
  rng = random.Random(seed)
  loc_ids = list(network.localities.keys())
  loc_weights = [(lid, network.localities[lid].demand_weight) for lid in loc_ids]

  # Major commuter target destinations for DIRECTION_BOUND drivers
  popular_targets = [
      ("HJD", 0.18),
      ("KHD", 0.14),
      ("PST", 0.12),
      ("AIR", 0.11),
      ("SHV", 0.10),
      ("BNR", 0.10),
      ("KOT", 0.09),
      ("SWR", 0.08),
      ("MGP", 0.08),
  ]

  rem = max(0.0, 1.0 - any_dest_share)
  mode_weights = [
      ("LOCALITY_BOUND", round(rem * 0.40, 4)),
      ("DIRECTION_BOUND", round(rem * 0.34, 4)),
      ("END_OF_SHIFT_RETURN", round(rem * 0.26, 4)),
      ("ANY_DESTINATION", round(any_dest_share, 4)),
  ]

  drivers: List[models.DriverProfile] = []
  for idx in range(1, num_drivers + 1):
    vehicle = _weighted_choice(rng, VEHICLE_WEIGHTS)
    pref_loc = _weighted_choice(rng, loc_weights)

    # Current driver location is either at preferred operating locality (65%)
    # or at a nearby locality within 7 km (35%).
    if rng.random() < 0.65:
      cur_loc = pref_loc
    else:
      nearby = [
          lid for lid in loc_ids
          if lid != pref_loc and network.road_distance_km(pref_loc, lid) <= 8.5
      ]
      cur_loc = rng.choice(nearby) if nearby else pref_loc

    mode = _weighted_choice(rng, mode_weights)
    open_any = mode == "ANY_DESTINATION"
    pref_dest_loc = None
    pref_dest_zone = None
    eos_loc = None
    shift_rem = rng.randint(90, 420)

    if mode == "DIRECTION_BOUND":
      target = _weighted_choice(rng, popular_targets)
      if target == cur_loc:
        target = "HJD" if cur_loc != "HJD" else "KOT"
      pref_dest_loc = target
      pref_dest_zone = network.localities[target].zone
    elif mode == "END_OF_SHIFT_RETURN":
      eos_loc = pref_loc
      pref_dest_loc = pref_loc
      pref_dest_zone = network.localities[pref_loc].zone
      shift_rem = rng.randint(25, 75)
      # Place end-of-shift drivers away from home so return alignment matters
      away = [
          lid for lid in loc_ids
          if network.road_distance_km(lid, eos_loc) >= 5.5
      ]
      if away:
        cur_loc = rng.choice(away)
    elif mode == "LOCALITY_BOUND":
      pref_dest_zone = network.localities[pref_loc].zone

    max_pickup = (
        round(rng.uniform(3.5, 5.5), 1)
        if vehicle == "Auto"
        else round(rng.uniform(5.0, 8.0), 1)
    )

    drivers.append(
        models.DriverProfile(
            driver_id=f"DRV-{idx:04d}",
            vehicle_category=vehicle,
            current_locality_id=cur_loc,
            preferred_operating_locality_id=pref_loc,
            preferred_destination_zone=pref_dest_zone,
            preferred_destination_locality_id=pref_dest_loc,
            preference_mode=mode,
            open_to_any_destination=open_any,
            end_of_shift_locality_id=eos_loc,
            max_pickup_km=max_pickup,
            shift_remaining_min=shift_rem,
        )
    )

  # Ensure explicit Kothrud-to-Hinjawadi illustration drivers exist in the pool
  # (mirrors the problem statement example directly).
  if len(drivers) >= 6:
    drivers[0] = models.DriverProfile(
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
    drivers[1] = models.DriverProfile(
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
    drivers[2] = models.DriverProfile(
        driver_id="DRV-0003",
        vehicle_category="Auto",
        current_locality_id="KOT",
        preferred_operating_locality_id="KOT",
        preferred_destination_zone="Central_West",
        preferred_destination_locality_id=None,
        preference_mode="LOCALITY_BOUND",
        open_to_any_destination=False,
        end_of_shift_locality_id=None,
        max_pickup_km=3.5,
        shift_remaining_min=210,
    )
    drivers[3] = models.DriverProfile(
        driver_id="DRV-0004",
        vehicle_category="Auto",
        current_locality_id="KOT",
        preferred_operating_locality_id="BNR",
        preferred_destination_zone="West_IT",
        preferred_destination_locality_id="HJD",
        preference_mode="DIRECTION_BOUND",
        open_to_any_destination=False,
        end_of_shift_locality_id=None,
        max_pickup_km=4.0,
        shift_remaining_min=150,
    )
  return drivers


def generate_simulated_requests(
    network: pune_network.PuneRoadNetwork,
    num_requests: int = 1200,
    batch_size: int = 12,
    seed: int = 101,
) -> List[models.RideRequest]:
  """Generates simulated Pune ride requests across 5 time periods and 24 localities."""
  rng = random.Random(seed)
  loc_ids = list(network.localities.keys())
  it_hubs = [lid for lid, loc in network.localities.items() if loc.tier == "IT_Hub"]
  residential = [
      lid for lid, loc in network.localities.items()
      if loc.tier in ("Residential", "Core_Transit")
  ]
  peripheral = [
      lid for lid, loc in network.localities.items() if loc.tier == "Peripheral"
  ]
  base_weights = [(lid, network.localities[lid].demand_weight) for lid in loc_ids]

  requests: List[models.RideRequest] = []
  num_batches = max(1, (num_requests + batch_size - 1) // batch_size)

  for idx in range(1, num_requests + 1):
    batch_id = ((idx - 1) // batch_size) + 1
    # Assign a coherent time_period per batch window
    period_rng = random.Random(seed * 31 + batch_id)
    time_period = _weighted_choice(period_rng, TIME_PERIOD_WEIGHTS)
    is_night = time_period == "Night"

    # Model realistic Pune directional commute patterns + guaranteed Kothrud->Hinjawadi sample
    if idx <= 36:
      pickup, dropoff = "KOT", "HJD"
    else:
      roll = rng.random()
      if time_period == "Peak_Morning" and roll < 0.42:
        pickup = rng.choice(residential)
        dropoff = rng.choice(it_hubs)
      elif time_period == "Peak_Evening" and roll < 0.42:
        pickup = rng.choice(it_hubs)
        dropoff = rng.choice(residential + peripheral)
      elif roll < 0.16:
        # Explicit peripheral-destination flow to test servability trade-offs
        pickup = _weighted_choice(rng, base_weights)
        dropoff = rng.choice(peripheral)
      else:
        pickup = _weighted_choice(rng, base_weights)
        dropoff = _weighted_choice(rng, base_weights)

    if pickup == dropoff:
      alternatives = [lid for lid in loc_ids if lid != pickup]
      dropoff = rng.choice(alternatives)

    trip_km = network.road_distance_km(pickup, dropoff)
    # Short-to-medium trips lean Auto/Hatchback; longer/Airport/Chakan trips lean Cabs
    if trip_km > 18.0 or dropoff == "AIR" or pickup == "AIR":
      vehicle = _weighted_choice(
          rng, [("Auto", 0.15), ("Hatchback", 0.40), ("Sedan", 0.28), ("SUV", 0.17)]
      )
    elif trip_km < 6.0:
      vehicle = _weighted_choice(
          rng, [("Auto", 0.65), ("Hatchback", 0.22), ("Sedan", 0.09), ("SUV", 0.04)]
      )
    else:
      vehicle = _weighted_choice(rng, VEHICLE_WEIGHTS)

    luggage = (
        rng.choices([0, 1, 2], weights=[0.45, 0.35, 0.20], k=1)[0]
        if (pickup in ("PST", "AIR", "SWR") or dropoff in ("PST", "AIR", "SWR"))
        else rng.choices([0, 1], weights=[0.90, 0.10], k=1)[0]
    )
    max_wait = round(rng.uniform(11.0, 18.0), 1)
    # 72% of passengers accept a transparent, legally permissible upfront fare variation
    # when no preference-aligned driver is available; 28% strictly want 1.0x standard fare.
    willing_variation = rng.random() < 0.72

    requests.append(
        models.RideRequest(
            request_id=f"REQ-{idx:05d}",
            batch_window_id=min(batch_id, num_batches),
            time_period=time_period,
            is_night_hours=is_night,
            pickup_locality_id=pickup,
            dropoff_locality_id=dropoff,
            vehicle_category=vehicle,
            luggage_items=luggage,
            max_wait_min=max_wait,
            willing_upfront_variation=willing_variation,
        )
    )

  return requests


def driver_pool_by_batch(
    drivers: List[models.DriverProfile],
    batch_window_id: int,
    pool_size: int = 120,
) -> List[models.DriverProfile]:
  """Selects a deterministic active snapshot of available drivers for a 2-min batch."""
  rng = random.Random(7000 + batch_window_id * 17)
  if len(drivers) <= pool_size:
    return list(drivers)
  # Always retain the 4 Kothrud illustration drivers in early batches (1-3)
  if batch_window_id <= 3:
    pinned = drivers[:4]
    rest = rng.sample(drivers[4:], k=pool_size - 4)
    return pinned + rest
  return rng.sample(drivers, k=pool_size)


def summarize_dataset_provenance(
    network: pune_network.PuneRoadNetwork,
    drivers: List[models.DriverProfile],
    requests: List[models.RideRequest],
) -> Dict[str, object]:
  """Returns metadata verifying dataset dimensions and simulated provenance."""
  return {
      "pune_localities_count": len(network.localities),
      "pune_road_corridors_count": len(network.edges),
      "simulated_drivers_count": len(drivers),
      "simulated_requests_count": len(requests),
      "geo_data_source": models.DATA_SOURCE_GEO,
      "rta_data_source": models.DATA_SOURCE_RTA,
      "operational_data_source": models.DATA_SOURCE_SIMULATED,
  }