# CabWise: Driver-Preference-Aware Ride Matching & Fair-Fare System (Pune)

**Team:** Mukesh · Neha · Priyanka  
**City Scope:** Pune & Pimpri-Chinchwad (PCMC) | **Stack:** Modular Python · SQLite · Matplotlib · Streamlit  

CabWise is a modular ride-matching and fare-transparency prototype designed to reduce driver cancellations, empty return trips (*deadhead*), and off-app cash surcharges in Pune. Instead of greedily assigning only the nearest driver, CabWise jointly optimizes **passenger pickup speed**, **driver directional/area preference**, and **expected empty-return distance** while strictly enforcing official **2026/2027 Pune RTA fare caps**.

---

## Key Simulation Results (1,200 Pune Rides · 300 Drivers · 3 Algorithms)

All metrics below are deterministically reproducible (`seed = 42` drivers, `seed = 101` rides) and verified via 8 analytical SQL queries in `analytics_queries.sql` against `cabwise_pune.db`.

| Metric | `Baseline_Nearest` | `CabWise_Online` | `CabWise_Batch_Optimal` (Hungarian) |
| :--- | :---: | :---: | :---: |
| **Match Rate (%)** | 91.8% (1,102/1,200) | 88.6% (1,063/1,200) | **89.5%** (1,074/1,200) |
| **Avg Empty Return (km)** | 4.44 km | **3.21 km** (-27.7%) | **3.23 km** (-27.3%) |
| **Avg Rider Wait (min)** | 8.40 min | **7.60 min** | **8.17 min** |
| **Driver Preference Match (%)** | 66.4% | **81.7%** (+15.3 pp) | **81.3%** (+14.9 pp) |
| **Driver Net Earnings (₹/km)** | ₹9.30/km | ₹10.02/km | **₹10.06/km** (+8.2%) |
| **RTA Legal Compliance (%)** | 88.8% | **100.0%** | **100.0%** |
| **Avg Refusals per Ride** | 0.404 | 0.039 | **0.031** (-92.3%) |
| **Outer Suburb: Chakan Match** | 80.6% (`1.00x`) | 90.3% (`1.11x`) | **93.5%** (`1.13x`, within `1.50x` cap) |

### Visual Highlights

![3-Algorithm KPI Comparison](charts/fig1_kpi_comparison.png)

![18-Run Pareto Sensitivity Sweep](charts/fig4_pareto_sensitivity.png)

---

## Core Matching Model

For every feasible `(driver, ride)` pair within the maximum pickup radius, CabWise computes a normalized utility score:

```text
U(d, r) = (1 - α) * S_pickup + α * (0.55 * Compatibility + 0.45 * S_deadhead)
```

- **`S_pickup`**: Passenger pickup closeness score (rewards short rider wait times).
- **`Compatibility`**: Driver alignment with the drop locality, preferred zone, compass heading, or end-of-shift home direction (*soft preference*, not a hard lockout).
- **`S_deadhead`**: Expected empty-return penalty derived from the drop area's empirical return-ride probability (`p_return`) and shortest-path distance back to high-demand corridors.
- **Pareto Knee (`α = 0.65`)**: Selected via an 18-configuration sensitivity sweep (`10% / 25% / 45%` flexible drivers × 6 `α` values from `0.00` to `0.95`), capturing ~80% of deadhead reduction before rider wait time degrades sharply above `α = 0.80`.
- **Three Matching Policies**:
  1. `Baseline_Nearest`: Traditional nearest-driver greedy dispatch.
  2. `CabWise_Online`: Immediate per-request utility-maximizing dispatch (`α = 0.65`).
  3. `CabWise_Batch_Optimal`: 2-minute micro-batch global assignment (`12` requests/batch across `100` batches) solved optimally via the **Hungarian Algorithm** (`scipy.optimize.linear_sum_assignment`) with peripheral-suburb priority weighting.

---

## Modular Repository Structure

```text
.
├── models.py                   # Core domain dataclasses (Locality, RoadEdge, VehicleTariff, DriverProfile, RideRequest, MatchOutcome)
├── pune_network.py             # 24 real Pune & PCMC areas, 56 arterial road corridors, Dijkstra shortest paths & compass bearings
├── rta_fare.py                 # Official 2026/2027 Pune RTA fare schedules, night surcharges & legal bounds (1.00x–1.25x Auto; 0.75x–1.50x Cab)
├── simulator.py                # Deterministic generator for 300 drivers & 1,200 rides across 5 traffic periods and 100 two-minute batches
├── matching.py                 # Utility scoring (α=0.65), 3 algorithms (incl. Hungarian batch solver) & 18-run Pareto sensitivity sweep
├── schema.sql                  # Normalized 7-table SQLite schema
├── analytics_queries.sql       # 8 read-only verification & analytics SQL queries (Q1–Q8)
├── database.py                 # SQLite builder (`cabwise_pune.db`) and named SQL query runner
├── charts.py                   # Publication chart generator (4 Matplotlib figures)
├── streamlit_app.py            # Interactive 4-tab Streamlit web application
├── Cabwise_final.ipynb         # Slim pure-import runner notebook (imports all standalone modules & renders outputs)
├── cabwise_pune.db             # Pre-built SQLite database with 3,600 match outcomes & 18 sweep rows
├── charts/                     # Generated Matplotlib PNG figures (fig1–fig4)
├── Cabwise_final_deck.pdf      # 12-slide capstone presentation deck
├── requirements.txt            # Python package dependencies
├── .gitignore                  # Python & Jupyter ignore rules
└── README.md                   # Project documentation
```

---

## How to Run

### Option 1: Run Locally (Python + Streamlit)

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Launch the interactive 4-tab Streamlit web app
streamlit run streamlit_app.py
```

To rebuild `cabwise_pune.db`, re-run all 8 SQL verification queries, and regenerate all 4 charts from scratch:

```bash
python -c "import pune_network, simulator, matching, database, charts; net=pune_network.PuneRoadNetwork(); drvs=simulator.generate_simulated_drivers(net); reqs=simulator.generate_simulated_requests(net); out=matching.run_baseline_nearest(net,drvs,reqs)+matching.run_cabwise_online(net,drvs,reqs)+matching.run_cabwise_batch_optimal(net,drvs,reqs); sw=matching.run_sensitivity_sweep(net,reqs); database.build_sqlite_database('cabwise_pune.db',net,drvs,reqs,out,sw,schema_path='schema.sql'); res=database.run_named_sql_queries('cabwise_pune.db',queries_sql_path='analytics_queries.sql'); charts.generate_all_charts('charts',net,res); print('Rebuilt DB & charts successfully!')"
```

### Option 2: Run in Google Colab

1. Upload this repository folder (`CabWise_Final`) to your Google Drive (`MyDrive/CabWise_Final`).
2. Open **`Cabwise_final.ipynb`** in Google Colab and click **Runtime → Run all**.
3. The notebook automatically imports all 10 standalone modules (no duplicated inline code), rebuilds `cabwise_pune.db`, executes all 8 SQL queries, displays all 4 charts, and launches `streamlit_app.py`.

---

## Additional Visuals

| Pune 24-Area Network | Area & Vehicle Impact |
| :---: | :---: |
| ![Pune Network Map](charts/fig2_pune_map.png) | ![Area and Vehicle Earnings](charts/fig3_area_and_vehicle_impact.png) |

---

## Presentation & Documentation
- **Slide Deck:** [Cabwise_final_deck.pdf](Cabwise_final_deck.pdf)
- **Full Executed Notebook:** [Cabwise_final.ipynb](Cabwise_final(1).ipynb)
