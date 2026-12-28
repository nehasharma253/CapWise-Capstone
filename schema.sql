-- CabWise Relational Database Schema (SQLite — 7 Normalized Tables)
-- Experiment 1 (match_results): 3,600 logs = 1,200 rides x 3 algorithms
--   (Baseline_Nearest, CabWise_Online, CabWise_Batch_Optimal via Hungarian)
-- Experiment 2 (sensitivity_sweep): 18 runs = 3 flexible-driver shares x 6 alpha values

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS localities (
    locality_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    zone TEXT NOT NULL,
    tier TEXT NOT NULL CHECK (tier IN ('Core_Transit', 'IT_Hub', 'Residential', 'Peripheral')),
    lat REAL NOT NULL,
    lon REAL NOT NULL,
    return_demand_prob REAL NOT NULL,
    demand_weight REAL NOT NULL,
    data_source TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS road_edges (
    edge_id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id TEXT NOT NULL REFERENCES localities(locality_id),
    target_id TEXT NOT NULL REFERENCES localities(locality_id),
    corridor_name TEXT NOT NULL,
    road_distance_km REAL NOT NULL,
    base_speed_kmph REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS rta_fare_rules (
    vehicle_category TEXT PRIMARY KEY,
    effective_label TEXT NOT NULL,
    base_fare_inr REAL NOT NULL,
    base_distance_km REAL NOT NULL,
    per_km_rate_inr REAL NOT NULL,
    night_surcharge_pct REAL NOT NULL,
    luggage_charge_inr REAL NOT NULL,
    min_multiplier REAL NOT NULL,
    max_multiplier REAL NOT NULL,
    operating_cost_per_km_inr REAL NOT NULL,
    data_source TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS drivers (
    driver_id TEXT PRIMARY KEY,
    vehicle_category TEXT NOT NULL REFERENCES rta_fare_rules(vehicle_category),
    current_locality_id TEXT NOT NULL REFERENCES localities(locality_id),
    preferred_operating_locality_id TEXT NOT NULL REFERENCES localities(locality_id),
    preferred_destination_zone TEXT,
    preferred_destination_locality_id TEXT REFERENCES localities(locality_id),
    preference_mode TEXT NOT NULL,
    open_to_any_destination INTEGER NOT NULL,
    end_of_shift_locality_id TEXT REFERENCES localities(locality_id),
    max_pickup_km REAL NOT NULL,
    shift_remaining_min INTEGER NOT NULL,
    data_source TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ride_requests (
    request_id TEXT PRIMARY KEY,
    batch_window_id INTEGER NOT NULL,
    time_period TEXT NOT NULL,
    is_night_hours INTEGER NOT NULL,
    pickup_locality_id TEXT NOT NULL REFERENCES localities(locality_id),
    dropoff_locality_id TEXT NOT NULL REFERENCES localities(locality_id),
    vehicle_category TEXT NOT NULL REFERENCES rta_fare_rules(vehicle_category),
    luggage_items INTEGER NOT NULL,
    max_wait_min REAL NOT NULL,
    willing_upfront_variation INTEGER NOT NULL,
    data_source TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS match_results (
    result_id INTEGER PRIMARY KEY AUTOINCREMENT,
    algorithm TEXT NOT NULL CHECK (algorithm IN ('Baseline_Nearest', 'CabWise_Online', 'CabWise_Batch_Optimal')),
    request_id TEXT NOT NULL REFERENCES ride_requests(request_id),
    batch_window_id INTEGER NOT NULL,
    time_period TEXT NOT NULL,
    vehicle_category TEXT NOT NULL,
    pickup_locality_id TEXT NOT NULL REFERENCES localities(locality_id),
    dropoff_locality_id TEXT NOT NULL REFERENCES localities(locality_id),
    dropoff_tier TEXT NOT NULL,
    matched INTEGER NOT NULL,
    driver_id TEXT REFERENCES drivers(driver_id),
    driver_preference_mode TEXT,
    refusal_count INTEGER NOT NULL,
    pickup_distance_km REAL NOT NULL,
    pickup_wait_min REAL NOT NULL,
    trip_distance_km REAL NOT NULL,
    estimated_empty_return_km REAL NOT NULL,
    preference_compatibility REAL NOT NULL,
    match_score_100 REAL NOT NULL,
    rta_standard_fare_inr REAL NOT NULL,
    quoted_fare_inr REAL NOT NULL,
    actual_paid_fare_inr REAL NOT NULL,
    informal_overcharge_inr REAL NOT NULL,
    applied_multiplier REAL NOT NULL,
    fare_compliant INTEGER NOT NULL,
    used_upfront_variation INTEGER NOT NULL,
    driver_net_earnings_per_km_inr REAL NOT NULL,
    unmatched_reason TEXT
);

CREATE TABLE IF NOT EXISTS sensitivity_sweep (
    any_dest_share REAL NOT NULL,
    alpha REAL NOT NULL,
    pickup_weight_pct INTEGER NOT NULL,
    preference_weight_pct INTEGER NOT NULL,
    match_rate_pct REAL NOT NULL,
    peripheral_match_rate_pct REAL NOT NULL,
    avg_pickup_wait_min REAL NOT NULL,
    avg_empty_return_km REAL NOT NULL,
    avg_driver_match_pct REAL NOT NULL,
    driver_earnings_per_km REAL NOT NULL,
    rta_compliance_pct REAL NOT NULL,
    PRIMARY KEY (any_dest_share, alpha)
);