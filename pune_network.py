"""Pune & PCMC geospatial locality graph and road-network routing engine.

Uses verified geographic coordinates for 24 major Pune/PCMC localities and
models 54 arterial road corridors with time-of-day congestion speeds.
"""

from __future__ import annotations

import heapq
import math
from typing import Dict, List, Tuple

import models


# Speed multipliers by Pune time-of-day traffic regime.
TIME_PERIOD_SPEED_FACTOR: Dict[str, float] = {
    "Peak_Morning": 0.68,   # 08:00-11:00 heavy commute to Hinjawadi/Kharadi/Central
    "Midday": 0.92,         # 11:00-17:00 moderate traffic
    "Peak_Evening": 0.62,   # 17:00-21:00 heaviest congestion
    "Late_Evening": 1.00,   # 21:00-00:00 smooth arterial flow
    "Night": 1.18,          # 00:00-05:00 free-flow night traffic
}


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
  """Returns great-circle distance in kilometers between two WGS84 points."""
  radius_km = 6371.0
  phi1, phi2 = math.radians(lat1), math.radians(lat2)
  dphi = math.radians(lat2 - lat1)
  dlambda = math.radians(lon2 - lon1)
  a = (
      math.sin(dphi / 2.0) ** 2
      + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
  )
  return 2.0 * radius_km * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


def compass_bearing_deg(
    lat1: float, lon1: float, lat2: float, lon2: float
) -> float:
  """Returns initial compass bearing in [0, 360) degrees from point 1 to 2."""
  phi1, phi2 = math.radians(lat1), math.radians(lat2)
  dlambda = math.radians(lon2 - lon1)
  x = math.sin(dlambda) * math.cos(phi2)
  y = (
      math.cos(phi1) * math.sin(phi2)
      - math.sin(phi1) * math.cos(phi2) * math.cos(dlambda)
  )
  return (math.degrees(math.atan2(x, y)) + 360.0) % 360.0


def angular_alignment(bearing_a: float, bearing_b: float) -> float:
  """Maps angle difference in degrees to [0.0, 1.0] directional compatibility."""
  diff = abs(bearing_a - bearing_b) % 360.0
  if diff > 180.0:
    diff = 360.0 - diff
  # cos(0)=1.0 -> 1.0; cos(90)=0.0 -> 0.5; cos(180)=-1.0 -> 0.0
  return 0.5 * (1.0 + math.cos(math.radians(diff)))


def build_pune_localities() -> List[models.Locality]:
  """Returns 24 verified Pune & PCMC localities with realistic demand tiers."""
  return [
      # Core & Transit Hubs
      models.Locality("KOT", "Kothrud", "Central_West", "Residential", 18.5074, 73.8077, 0.84, 0.075),
      models.Locality("DEC", "Deccan Gymkhana", "Central", "Core_Transit", 18.5158, 73.8414, 0.90, 0.055),
      models.Locality("SHV", "Shivajinagar", "Central", "Core_Transit", 18.5308, 73.8475, 0.92, 0.065),
      models.Locality("SWR", "Swargate", "Central_South", "Core_Transit", 18.5018, 73.8636, 0.90, 0.060),
      models.Locality("PST", "Pune Railway Station", "Central", "Core_Transit", 18.5289, 73.8744, 0.94, 0.070),
      models.Locality("CMP", "Camp (MG Road)", "Central", "Core_Transit", 18.5135, 73.8794, 0.87, 0.045),
      models.Locality("KPK", "Koregaon Park", "Central_East", "Core_Transit", 18.5362, 73.8940, 0.86, 0.045),
      models.Locality("AIR", "Pune Airport (Lohegaon)", "East", "Core_Transit", 18.5822, 73.9197, 0.91, 0.060),
      # West & East IT Hubs
      models.Locality("HJD", "Hinjawadi (Phase 1-3)", "West_IT", "IT_Hub", 18.5913, 73.7389, 0.72, 0.085),
      models.Locality("WKD", "Wakad", "West_IT", "IT_Hub", 18.5993, 73.7625, 0.78, 0.055),
      models.Locality("BNR", "Baner", "West_IT", "IT_Hub", 18.5590, 73.7868, 0.83, 0.060),
      models.Locality("AUN", "Aundh", "Central_West", "Residential", 18.5580, 73.8075, 0.85, 0.045),
      models.Locality("VMN", "Viman Nagar", "East_IT", "IT_Hub", 18.5679, 73.9143, 0.87, 0.055),
      models.Locality("KHD", "Kharadi (EON IT Park)", "East_IT", "IT_Hub", 18.5515, 73.9475, 0.74, 0.060),
      models.Locality("MGP", "Magarpatta City", "East_IT", "IT_Hub", 18.5158, 73.9272, 0.81, 0.045),
      models.Locality("HDP", "Hadapsar", "East", "Residential", 18.5089, 73.9260, 0.76, 0.040),
      # North PCMC & South Residential
      models.Locality("PMP", "Pimpri", "North_PCMC", "Residential", 18.6298, 73.7997, 0.77, 0.035),
      models.Locality("NGD", "Nigdi / Akurdi", "North_PCMC", "Residential", 18.6517, 73.7684, 0.68, 0.025),
      models.Locality("SNG", "Sinhagad Road", "South", "Residential", 18.4789, 73.8228, 0.73, 0.030),
      # Peripheral / Lower Return-Demand Destinations (for servability trade-off tests)
      models.Locality("KTJ", "Katraj", "South", "Peripheral", 18.4529, 73.8652, 0.48, 0.025),
      models.Locality("KND", "Kondhwa", "South", "Peripheral", 18.4695, 73.8890, 0.52, 0.022),
      models.Locality("UND", "Undri", "Peripheral_South", "Peripheral", 18.4574, 73.9125, 0.34, 0.018),
      models.Locality("WGH", "Wagholi", "Peripheral_East", "Peripheral", 18.5808, 73.9787, 0.36, 0.020),
      models.Locality("CHK", "Chakan Industrial Area", "Peripheral_North", "Peripheral", 18.7606, 73.8636, 0.24, 0.015),
  ]


def build_pune_road_edges(
    localities: Dict[str, models.Locality],
) -> List[models.RoadEdge]:
  """Builds realistic Pune arterial road corridors with road-circuity distances."""
  # Each tuple: (src, dst, corridor_name, circuity_factor, base_speed_kmph)
  corridor_specs: List[Tuple[str, str, str, float, float]] = [
      # Central & West corridors
      ("KOT", "DEC", "Karve Road / Paud Road", 1.24, 24.0),
      ("KOT", "SWR", "Karve Road - Tilak Road", 1.28, 23.0),
      ("KOT", "SNG", "Warje - Sinhagad Bypass", 1.26, 28.0),
      ("KOT", "BNR", "Chandani Chowk - Pashan - Baner Link", 1.32, 29.0),
      ("KOT", "AUN", "Paud Road - University Circle", 1.27, 25.0),
      ("KOT", "HJD", "Chandani Chowk - Sus - Hinjawadi NH-48", 1.35, 34.0),
      ("DEC", "SHV", "JM Road / FC Road", 1.22, 21.0),
      ("DEC", "SWR", "Tilak Road", 1.25, 22.0),
      ("DEC", "AUN", "Ganeshkhind Road", 1.24, 24.0),
      ("DEC", "CMP", "Laxmi Road - MG Road", 1.26, 20.0),
      ("SHV", "PST", "Sangamwadi - Bund Garden Road", 1.22, 24.0),
      ("SHV", "AUN", "University Road (Ganeshkhind)", 1.22, 25.0),
      ("SHV", "PMP", "Old Mumbai-Pune Highway (NH-48)", 1.20, 32.0),
      ("SHV", "KPK", "Bund Garden Road", 1.25, 24.0),
      # Transit Hubs & East corridors
      ("SWR", "PST", "Jawaharlal Nehru Road", 1.26, 22.0),
      ("SWR", "CMP", "Shankar Sheth Road", 1.24, 22.0),
      ("SWR", "SNG", "Satara Road - Sinhagad Link", 1.28, 25.0),
      ("SWR", "KTJ", "Pune-Satara Road (NH-65)", 1.20, 27.0),
      ("SWR", "KND", "Bibwewadi - Kondhwa Road", 1.28, 24.0),
      ("PST", "CMP", "Ambedkar Road", 1.22, 21.0),
      ("PST", "KPK", "Koregaon Park Main Road", 1.22, 23.0),
      ("PST", "VMN", "Nagar Road (Yerawada)", 1.24, 27.0),
      ("PST", "AIR", "Airport Road via Yerawada", 1.26, 29.0),
      ("CMP", "KPK", "South Main Road", 1.25, 22.0),
      ("CMP", "HDP", "Solapur Highway (Fatima Nagar)", 1.23, 27.0),
      ("CMP", "KND", "Wanowrie - Salunke Vihar Road", 1.28, 25.0),
      ("KPK", "VMN", "Kalyani Nagar - Viman Nagar", 1.23, 27.0),
      ("KPK", "MGP", "Mundhwa - Magarpatta Road", 1.26, 26.0),
      ("KPK", "KHD", "Kharadi Bypass via Kalyani Nagar", 1.25, 28.0),
      ("VMN", "AIR", "Symbiosis - Lohegaon Airport Road", 1.22, 28.0),
      ("VMN", "KHD", "Nagar Road - Kharadi", 1.22, 29.0),
      ("VMN", "WGH", "Pune-Ahmednagar Highway", 1.20, 34.0),
      ("AIR", "WGH", "Lohegaon - Wagholi Road", 1.28, 30.0),
      ("AIR", "PMP", "Vishrantwadi - Bhosari Link", 1.30, 31.0),
      ("KHD", "MGP", "Mundhwa Bridge - Kharadi South", 1.28, 25.0),
      ("KHD", "HDP", "Kharadi - Hadapsar Bypass", 1.26, 27.0),
      ("KHD", "WGH", "Nagar Road East", 1.20, 33.0),
      ("MGP", "HDP", "Magarpatta Main Gate - Solapur Rd", 1.25, 22.0),
      ("HDP", "KND", "NIBM - Hadapsar Link", 1.30, 26.0),
      ("HDP", "UND", "Handewadi - Undri Road", 1.26, 28.0),
      # West IT & North PCMC corridors
      ("AUN", "BNR", "Baner Road", 1.22, 26.0),
      ("AUN", "WKD", "Sangvi - Jagtap Dairy - Wakad", 1.26, 28.0),
      ("AUN", "PMP", "Pimple Saudagar - Pimpri Road", 1.24, 29.0),
      ("BNR", "WKD", "Mumbai-Bangalore Highway (NH-48)", 1.22, 34.0),
      ("BNR", "HJD", "Balewadi - Wakad Bridge - Hinjawadi", 1.28, 32.0),
      ("WKD", "HJD", "Hinjawadi IT Park Road", 1.26, 28.0),
      ("WKD", "PMP", "Kalewadi - Pimpri Road", 1.25, 28.0),
      ("WKD", "NGD", "Ravet - Nigdi Expressway Link", 1.24, 34.0),
      ("HJD", "NGD", "Tathawade - Akurdi Link", 1.30, 31.0),
      ("PMP", "NGD", "Old Mumbai-Pune Highway (PCMC)", 1.18, 33.0),
      ("PMP", "CHK", "Pune-Nashik Highway (NH-60)", 1.22, 38.0),
      ("NGD", "CHK", "Talawade - Chakan MIDC Road", 1.28, 36.0),
      # South & Peripheral corridors
      ("SNG", "KTJ", "Katraj - Dehu Road Bypass (NH-48)", 1.22, 34.0),
      ("KTJ", "KND", "Katraj - Kondhwa Road", 1.24, 27.0),
      ("KTJ", "UND", "Katraj - Pisoli - Undri Link", 1.28, 28.0),
      ("KND", "UND", "NIBM Annexe - Undri Road", 1.24, 26.0),
  ]

  edges: List[models.RoadEdge] = []
  for src_id, dst_id, corridor, circuity, base_speed in corridor_specs:
    src = localities[src_id]
    dst = localities[dst_id]
    straight = haversine_km(src.lat, src.lon, dst.lat, dst.lon)
    road_km = round(max(1.2, straight * circuity), 2)
    edges.append(
        models.RoadEdge(
            source_id=src_id,
            target_id=dst_id,
            corridor_name=corridor,
            road_distance_km=road_km,
            base_speed_kmph=base_speed,
        )
    )
  return edges


class PuneRoadNetwork:
  """Precomputed shortest-path road network across 24 Pune localities."""

  def __init__(self) -> None:
    self.localities: Dict[str, models.Locality] = {
        loc.locality_id: loc for loc in build_pune_localities()
    }
    self.edges: List[models.RoadEdge] = build_pune_road_edges(self.localities)
    self._adj: Dict[str, List[Tuple[str, float, float]]] = {
        loc_id: [] for loc_id in self.localities
    }
    for edge in self.edges:
      self._adj[edge.source_id].append(
          (edge.target_id, edge.road_distance_km, edge.base_speed_kmph)
      )
      self._adj[edge.target_id].append(
          (edge.source_id, edge.road_distance_km, edge.base_speed_kmph)
      )

    self._dist_km: Dict[Tuple[str, str], float] = {}
    self._base_time_min: Dict[Tuple[str, str], float] = {}
    self._precompute_all_pairs()

  def _precompute_all_pairs(self) -> None:
    """Runs Dijkstra from every locality for exact shortest road distance."""
    for origin in self.localities:
      dist = {loc_id: float("inf") for loc_id in self.localities}
      time_min = {loc_id: float("inf") for loc_id in self.localities}
      dist[origin] = 0.0
      time_min[origin] = 0.0
      heap: List[Tuple[float, str]] = [(0.0, origin)]
      while heap:
        cur_d, node = heapq.heappop(heap)
        if cur_d > dist[node]:
          continue
        for nxt, edge_km, speed_kmph in self._adj[node]:
          cand_d = cur_d + edge_km
          cand_t = time_min[node] + (edge_km / speed_kmph) * 60.0
          if cand_d < dist[nxt]:
            dist[nxt] = cand_d
            time_min[nxt] = cand_t
            heapq.heappush(heap, (cand_d, nxt))
      for dest in self.localities:
        self._dist_km[(origin, dest)] = round(dist[dest], 2)
        self._base_time_min[(origin, dest)] = round(time_min[dest], 2)

  def road_distance_km(self, origin_id: str, dest_id: str) -> float:
    """Returns shortest road distance in km (intra-locality defaults to 1.4 km)."""
    if origin_id == dest_id:
      return 1.4
    return self._dist_km[(origin_id, dest_id)]

  def pickup_distance_km(
      self, driver_loc_id: str, pickup_loc_id: str, intra_offset_km: float = 0.85
  ) -> float:
    """Returns road distance from driver to passenger pickup."""
    if driver_loc_id == pickup_loc_id:
      return round(intra_offset_km, 2)
    return self._dist_km[(driver_loc_id, pickup_loc_id)]

  def travel_time_min(
      self, origin_id: str, dest_id: str, time_period: str
  ) -> float:
    """Returns estimated travel time in minutes adjusted for traffic regime."""
    factor = TIME_PERIOD_SPEED_FACTOR.get(time_period, 0.90)
    if origin_id == dest_id:
      base_min = (1.4 / 20.0) * 60.0
    else:
      base_min = self._base_time_min[(origin_id, dest_id)]
    return round(base_min / factor, 2)

  def pickup_eta_min(
      self,
      driver_loc_id: str,
      pickup_loc_id: str,
      time_period: str,
      intra_offset_km: float = 0.85,
  ) -> float:
    """Returns pickup waiting ETA in minutes (includes 1.5 min dispatch/boarding)."""
    factor = TIME_PERIOD_SPEED_FACTOR.get(time_period, 0.90)
    if driver_loc_id == pickup_loc_id:
      drive_min = (intra_offset_km / (20.0 * factor)) * 60.0
    else:
      drive_min = self._base_time_min[(driver_loc_id, pickup_loc_id)] / factor
    return round(1.5 + drive_min, 2)

  def bearing_deg(self, origin_id: str, dest_id: str) -> float:
    """Returns compass bearing in degrees between two localities."""
    if origin_id == dest_id:
      return 0.0
    src = self.localities[origin_id]
    dst = self.localities[dest_id]
    return compass_bearing_deg(src.lat, src.lon, dst.lat, dst.lon)

  def expected_empty_return_km(
      self,
      dropoff_id: str,
      driver: models.DriverProfile,
  ) -> float:
    """Estimates expected deadhead (empty return) km after dropping at dropoff_id.

    Accounts for dropoff locality's return-fare probability: if a driver gets a
    return trip at the dropoff locality, empty return is minimal (~1.0 km).
    Otherwise, the driver must reposition empty toward their preferred operating
    locality or end-of-shift destination (or nearest hub for ANY_DESTINATION).
    """
    dropoff = self.localities[dropoff_id]
    p_return = dropoff.return_demand_prob

    if driver.preference_mode == "END_OF_SHIFT_RETURN" and driver.end_of_shift_locality_id:
      target_id = driver.end_of_shift_locality_id
      if dropoff_id == target_id:
        return 0.5
      raw_back_km = self._dist_km[(dropoff_id, target_id)]
      # End-of-shift drivers are less likely to wait around for a random fare
      effective_p = 0.35 * p_return
      return round((1.0 - effective_p) * raw_back_km + effective_p * 1.2, 2)

    if driver.preference_mode == "ANY_DESTINATION":
      # Flexible drivers only reposition if dropoff is low-return peripheral
      nearest_core_km = min(
          self._dist_km[(dropoff_id, loc_id)]
          for loc_id, loc in self.localities.items()
          if loc.return_demand_prob >= 0.80
      )
      return round((1.0 - p_return) * nearest_core_km + p_return * 0.8, 2)

    # LOCALITY_BOUND or DIRECTION_BOUND
    anchor_id = (
        driver.preferred_destination_locality_id
        if driver.preference_mode == "DIRECTION_BOUND"
        and driver.preferred_destination_locality_id
        else driver.preferred_operating_locality_id
    )
    if dropoff_id == anchor_id:
      return 0.7
    raw_back_km = self._dist_km[(dropoff_id, anchor_id)]
    # If dropoff is inside driver's preferred destination zone, reduced deadhead
    if (
        driver.preferred_destination_zone
        and dropoff.zone == driver.preferred_destination_zone
    ):
      return round(0.35 * (1.0 - p_return) * raw_back_km + 0.8, 2)
    return round((1.0 - p_return) * raw_back_km + p_return * 1.1, 2)