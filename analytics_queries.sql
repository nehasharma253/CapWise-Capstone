-- CabWise: 8 Analytical SQL Queries (Read-Only Verification Layer)
-- Executed against cabwise_pune.db (3,600 match_results + 18 sensitivity_sweep rows).

-- QUERY 1: Overall 3-Algorithm Comparison (Baseline Nearest vs. CabWise Online vs. CabWise Batch Optimal)
SELECT
    algorithm,
    COUNT(*) AS total_rides,
    SUM(matched) AS matched_rides,
    ROUND(100.0 * AVG(matched), 1) AS match_rate_pct,
    ROUND(AVG(CASE WHEN matched = 1 THEN estimated_empty_return_km END), 2) AS avg_empty_return_km,
    ROUND(AVG(CASE WHEN matched = 1 THEN pickup_wait_min END), 2) AS avg_wait_min,
    ROUND(100.0 * AVG(CASE WHEN matched = 1 THEN preference_compatibility END), 1) AS driver_match_pct,
    ROUND(AVG(CASE WHEN matched = 1 THEN driver_net_earnings_per_km_inr END), 2) AS driver_earnings_per_km,
    ROUND(100.0 * AVG(CASE WHEN matched = 1 THEN fare_compliant END), 1) AS rta_compliance_pct,
    ROUND(AVG(refusal_count), 3) AS avg_refusals
FROM match_results
GROUP BY algorithm
ORDER BY CASE algorithm
    WHEN 'Baseline_Nearest' THEN 1
    WHEN 'CabWise_Online' THEN 2
    WHEN 'CabWise_Batch_Optimal' THEN 3
    ELSE 4
END;

-- QUERY 2: Area-Type Trade-Offs (Core Transit vs. IT Hubs vs. Residential vs. Peripheral)
SELECT
    dropoff_tier AS area_type,
    algorithm,
    COUNT(*) AS total_rides,
    ROUND(100.0 * AVG(matched), 1) AS match_rate_pct,
    ROUND(AVG(CASE WHEN matched = 1 THEN pickup_wait_min END), 2) AS avg_wait_min,
    ROUND(AVG(CASE WHEN matched = 1 THEN estimated_empty_return_km END), 2) AS avg_empty_return_km,
    ROUND(AVG(CASE WHEN matched = 1 THEN applied_multiplier END), 3) AS avg_fare_multiplier,
    ROUND(100.0 * AVG(CASE WHEN matched = 1 THEN used_upfront_variation END), 1) AS upfront_fee_used_pct
FROM match_results
GROUP BY dropoff_tier, algorithm
ORDER BY dropoff_tier, algorithm;

-- QUERY 3: Driver Earnings, Overcharges & RTA Compliance by Vehicle Category
SELECT
    vehicle_category,
    algorithm,
    COUNT(*) AS rides,
    ROUND(100.0 * AVG(matched), 1) AS match_rate_pct,
    ROUND(AVG(CASE WHEN matched = 1 THEN estimated_empty_return_km END), 2) AS avg_empty_return_km,
    ROUND(AVG(CASE WHEN matched = 1 THEN informal_overcharge_inr END), 2) AS avg_extra_cash_demanded,
    ROUND(AVG(CASE WHEN matched = 1 THEN driver_net_earnings_per_km_inr END), 2) AS driver_earnings_per_km,
    ROUND(100.0 * AVG(CASE WHEN matched = 1 THEN fare_compliant END), 1) AS rta_compliance_pct
FROM match_results
GROUP BY vehicle_category, algorithm
ORDER BY vehicle_category, algorithm;

-- QUERY 4: Performance Across 5 Pune Traffic Periods (Peak Morning, Midday, Peak Evening, Late Evening, Night)
SELECT
    time_period,
    algorithm,
    COUNT(*) AS rides,
    ROUND(100.0 * AVG(matched), 1) AS match_rate_pct,
    ROUND(AVG(CASE WHEN matched = 1 THEN pickup_wait_min END), 2) AS avg_wait_min,
    ROUND(AVG(CASE WHEN matched = 1 THEN estimated_empty_return_km END), 2) AS avg_empty_return_km,
    ROUND(AVG(CASE WHEN matched = 1 THEN driver_net_earnings_per_km_inr END), 2) AS driver_earnings_per_km
FROM match_results
GROUP BY time_period, algorithm
ORDER BY time_period, algorithm;

-- QUERY 5: Kothrud (KOT) -> Hinjawadi (HJD) Corridor Benchmark
SELECT
    algorithm,
    COUNT(*) AS rides,
    ROUND(100.0 * AVG(matched), 1) AS match_rate_pct,
    ROUND(AVG(CASE WHEN matched = 1 THEN pickup_wait_min END), 2) AS avg_wait_min,
    ROUND(AVG(CASE WHEN matched = 1 THEN estimated_empty_return_km END), 2) AS avg_empty_return_km,
    ROUND(100.0 * AVG(CASE WHEN matched = 1 THEN preference_compatibility END), 1) AS driver_match_pct,
    ROUND(AVG(CASE WHEN matched = 1 THEN driver_net_earnings_per_km_inr END), 2) AS driver_earnings_per_km,
    ROUND(100.0 * AVG(CASE WHEN matched = 1 THEN fare_compliant END), 1) AS rta_compliance_pct
FROM match_results
WHERE pickup_locality_id = 'KOT' AND dropoff_locality_id = 'HJD'
GROUP BY algorithm
ORDER BY algorithm;

-- QUERY 6: Individual Peripheral Pune Suburbs (Chakan, Undri, Wagholi, Katraj, Kondhwa)
SELECT
    l.name AS outer_area,
    l.return_demand_prob AS return_ride_chance,
    m.algorithm,
    COUNT(*) AS rides,
    ROUND(100.0 * AVG(m.matched), 1) AS match_rate_pct,
    ROUND(AVG(CASE WHEN m.matched = 1 THEN m.estimated_empty_return_km END), 2) AS avg_empty_return_km,
    ROUND(AVG(CASE WHEN m.matched = 1 THEN m.applied_multiplier END), 3) AS avg_fare_multiplier
FROM match_results m
JOIN localities l ON m.dropoff_locality_id = l.locality_id
WHERE l.tier = 'Peripheral'
GROUP BY l.name, l.return_demand_prob, m.algorithm
ORDER BY l.return_demand_prob ASC, l.name, m.algorithm;

-- QUERY 7: Driver Impact by Preference Mode (Locality, Direction, End-of-Shift, Any-Destination)
SELECT
    driver_preference_mode,
    algorithm,
    COUNT(*) AS matched_rides,
    ROUND(AVG(estimated_empty_return_km), 2) AS avg_empty_return_km,
    ROUND(100.0 * AVG(preference_compatibility), 1) AS driver_match_pct,
    ROUND(AVG(driver_net_earnings_per_km_inr), 2) AS driver_earnings_per_km
FROM match_results
WHERE matched = 1 AND driver_preference_mode IS NOT NULL
GROUP BY driver_preference_mode, algorithm
ORDER BY driver_preference_mode, algorithm;

-- QUERY 8: 18-Run Pareto Sensitivity Sweep (3 Flexible-Driver Shares x 6 Alpha Weights)
SELECT
    CAST(ROUND(any_dest_share * 100) AS INTEGER) AS flexible_drivers_pct,
    alpha,
    pickup_weight_pct,
    preference_weight_pct,
    match_rate_pct,
    peripheral_match_rate_pct,
    avg_pickup_wait_min,
    avg_empty_return_km,
    avg_driver_match_pct,
    driver_earnings_per_km,
    rta_compliance_pct
FROM sensitivity_sweep
ORDER BY any_dest_share ASC, alpha ASC;