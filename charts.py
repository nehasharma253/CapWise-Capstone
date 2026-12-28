"""Clean Matplotlib charts for CabWise: 3-Algorithm Benchmarks, Pune Map & Pareto Knee."""

from __future__ import annotations

import os
from typing import Any, Dict, List

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

import pune_network


ALGO_ORDER = ["Baseline_Nearest", "CabWise_Online", "CabWise_Batch_Optimal"]

PALETTE = {
    "Baseline_Nearest": "#5F6368",       # Neutral Gray
    "CabWise_Online": "#1A73E8",         # Google Blue
    "CabWise_Batch_Optimal": "#137333",  # Google Green (Hungarian Batch)
}

LABELS = {
    "Baseline_Nearest": "Baseline (Nearest)",
    "CabWise_Online": "CabWise Online",
    "CabWise_Batch_Optimal": "CabWise Batch (Hungarian)",
}

SHORT_LABELS = [
    "Baseline\n(Nearest)",
    "CabWise\nOnline",
    "CabWise Batch\n(Hungarian)",
]


def _setup_style() -> None:
  plt.rcParams.update({
      "figure.facecolor": "white",
      "axes.facecolor": "white",
      "axes.edgecolor": "#DADCE0",
      "axes.linewidth": 0.9,
      "axes.grid": True,
      "grid.color": "#F1F3F4",
      "grid.linewidth": 0.8,
      "axes.axisbelow": True,
      "font.family": "sans-serif",
      "font.size": 10.5,
      "axes.titlesize": 12,
      "axes.titleweight": "bold",
      "axes.labelsize": 10,
      "xtick.color": "#3C4043",
      "ytick.color": "#3C4043",
      "text.color": "#202124",
  })


def generate_all_charts(
    out_dir: str,
    network: pune_network.PuneRoadNetwork,
    sql_results: Dict[str, List[Dict[str, Any]]],
) -> List[str]:
  """Generates 4 publication-ready charts (3-algo KPIs, Pune map, Area/Vehicle, Pareto Knee)."""
  os.makedirs(out_dir, exist_ok=True)
  _setup_style()
  return [
      _plot_overall_kpis(out_dir, sql_results["q1_overall_comparison"]),
      _plot_pune_map(out_dir, network),
      _plot_area_and_vehicle(
          out_dir,
          sql_results["q2_area_type_tradeoffs"],
          sql_results["q3_vehicle_earnings"],
      ),
      _plot_pareto_sensitivity(out_dir, sql_results["q8_sensitivity_sweep"]),
  ]


def _plot_overall_kpis(out_dir: str, rows: List[Dict[str, Any]]) -> str:
  """Figure 1: 3-algorithm comparison across the 4 headline KPIs."""
  by_algo = {r["algorithm"]: r for r in rows}
  x = np.arange(len(ALGO_ORDER))
  colors = [PALETTE[a] for a in ALGO_ORDER]

  fig, axes = plt.subplots(2, 2, figsize=(9.4, 6.0), dpi=220)
  panels = [
      ("avg_empty_return_km", "Average empty return (km) — lower is better", "km"),
      ("driver_match_pct", "Driver preference match (%) — higher is better", "%"),
      ("avg_wait_min", "Average pickup wait (min) — lower is better", "min"),
      ("rta_compliance_pct", "RTA fare compliance (%) — higher is better", "%"),
  ]

  for ax, (key, title, unit) in zip(axes.flat, panels):
    vals = [float(by_algo[a][key]) for a in ALGO_ORDER]
    bars = ax.bar(x, vals, color=colors, width=0.52)
    ax.set_title(title, loc="left", pad=9, fontsize=11)
    ax.set_xticks(x)
    ax.set_xticklabels(SHORT_LABELS, fontsize=9.2)
    ax.set_ylabel(unit)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ymax = 114.0 if unit == "%" else max(vals) * 1.25
    ax.set_ylim(0, ymax)
    for bar, val in zip(bars, vals):
      fmt = f"{val:.1f}%" if unit == "%" else f"{val:.2f}"
      ax.text(
          bar.get_x() + bar.get_width() / 2.0,
          val + ymax * 0.03,
          fmt,
          ha="center",
          va="bottom",
          fontsize=9.8,
          fontweight="bold",
      )

  fig.tight_layout(pad=1.6)
  path = os.path.join(out_dir, "fig1_kpi_comparison.png")
  fig.savefig(path, bbox_inches="tight")
  plt.close(fig)
  return path


def _plot_pune_map(out_dir: str, network: pune_network.PuneRoadNetwork) -> str:
  """Figure 2: Clean map of 24 Pune areas grouped into 4 return-demand tiers."""
  fig, ax = plt.subplots(figsize=(8.6, 5.7), dpi=220)

  for edge in network.edges:
    src = network.localities[edge.source_id]
    dst = network.localities[edge.target_id]
    ax.plot([src.lon, dst.lon], [src.lat, dst.lat], color="#DADCE0", lw=1.0, zorder=1)

  kot = network.localities["KOT"]
  hjd = network.localities["HJD"]
  ax.annotate(
      "",
      xy=(hjd.lon, hjd.lat),
      xytext=(kot.lon, kot.lat),
      arrowprops=dict(arrowstyle="->", color="#D93025", lw=2.5, ls="--"),
      zorder=3,
  )
  ax.text(
      (kot.lon + hjd.lon) / 2.0 - 0.023,
      (kot.lat + hjd.lat) / 2.0 - 0.008,
      "Example trip:\nKothrud → Hinjawadi",
      fontsize=8.8,
      fontweight="bold",
      color="#B31412",
      zorder=5,
  )

  tier_colors = {
      "Core_Transit": "#1A73E8",
      "IT_Hub": "#137333",
      "Residential": "#F9AB00",
      "Peripheral": "#D93025",
  }
  tier_names = {
      "Core_Transit": "City Center & Transit Hubs (easy return)",
      "IT_Hub": "IT Hubs (Hinjawadi, Kharadi, Baner)",
      "Residential": "Residential Areas (Kothrud, Aundh, Pimpri)",
      "Peripheral": "Outer Suburbs (harder return: Chakan, Wagholi)",
  }

  for tier in ("Core_Transit", "IT_Hub", "Residential", "Peripheral"):
    locs = [l for l in network.localities.values() if l.tier == tier]
    ax.scatter(
        [l.lon for l in locs],
        [l.lat for l in locs],
        s=[130 + 220 * l.return_demand_prob for l in locs],
        color=tier_colors[tier],
        edgecolors="white",
        linewidths=1.2,
        alpha=0.92,
        label=tier_names[tier],
        zorder=4,
    )

  offsets = {
      "KOT": (-10, -15), "DEC": (-56, -15), "SHV": (-44, 11), "SWR": (-14, -16),
      "PST": (-6, 13), "CMP": (9, -12), "KPK": (9, 8), "AIR": (9, 8),
      "VMN": (10, -10), "KHD": (9, 6), "MGP": (10, 6), "HDP": (10, -12),
      "HJD": (-14, 9), "WKD": (8, 8), "BNR": (-16, 8), "AUN": (8, 8),
      "PMP": (8, 8), "NGD": (-12, 9), "SNG": (-20, -14), "KTJ": (-8, -14),
      "KND": (8, -11), "UND": (8, -11), "WGH": (-16, 9), "CHK": (9, -4),
  }
  short_names = {"PST": "Pune Station", "CHK": "Chakan"}
  for loc in network.localities.values():
    dx, dy = offsets.get(loc.locality_id, (6, 6))
    label = short_names.get(loc.locality_id, loc.name.split(" (")[0])
    ax.annotate(
        label, (loc.lon, loc.lat), textcoords="offset points", xytext=(dx, dy),
        fontsize=8.0, color="#202124", zorder=5,
    )

  ax.set_title("24 Pune & PCMC areas grouped by return-ride chance", loc="left", pad=10)
  ax.set_xlabel("Longitude (°E)")
  ax.set_ylabel("Latitude (°N)")
  ax.spines["top"].set_visible(False)
  ax.spines["right"].set_visible(False)
  ax.legend(
      frameon=True, facecolor="white", edgecolor="#DADCE0",
      fontsize=8.3, loc="upper left", markerscale=0.65,
  )

  fig.tight_layout()
  path = os.path.join(out_dir, "fig2_pune_map.png")
  fig.savefig(path, bbox_inches="tight")
  plt.close(fig)
  return path


def _plot_area_and_vehicle(
    out_dir: str,
    area_rows: List[Dict[str, Any]],
    veh_rows: List[Dict[str, Any]],
) -> str:
  """Figure 3: Empty return by Pune area type + Driver net earnings by vehicle (3 algorithms)."""
  tiers = ["Core_Transit", "IT_Hub", "Residential", "Peripheral"]
  tier_labels = ["City\nHubs", "IT\nHubs", "Residential", "Outer\nAreas"]
  cats = ["Auto", "Hatchback", "Sedan", "SUV"]

  area_lu = {(r["area_type"], r["algorithm"]): r for r in area_rows}
  veh_lu = {(r["vehicle_category"], r["algorithm"]): r for r in veh_rows}

  fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(9.8, 4.2), dpi=220)
  x1 = np.arange(len(tiers))
  x2 = np.arange(len(cats))
  w = 0.25

  for idx, algo in enumerate(ALGO_ORDER):
    shift = (idx - 1) * w
    empty_vals = [float(area_lu[(t, algo)]["avg_empty_return_km"]) for t in tiers]
    earn_vals = [float(veh_lu[(c, algo)]["driver_earnings_per_km"]) for c in cats]

    ax1.bar(x1 + shift, empty_vals, width=w, color=PALETTE[algo], label=LABELS[algo])
    ax2.bar(x2 + shift, earn_vals, width=w, color=PALETTE[algo], label=LABELS[algo])

  ax1.set_title("Empty return by Pune area type (km)", loc="left", pad=8)
  ax1.set_xticks(x1)
  ax1.set_xticklabels(tier_labels, fontsize=9.5)
  ax1.set_ylabel("Average empty return (km)")
  ax1.spines["top"].set_visible(False)
  ax1.spines["right"].set_visible(False)

  ax2.set_title("Driver net earnings per total km (₹/km)", loc="left", pad=8)
  ax2.set_xticks(x2)
  ax2.set_xticklabels(cats, fontsize=9.5)
  ax2.set_ylabel("Net ₹ per total km driven")
  ax2.set_ylim(0, 12.8)
  ax2.spines["top"].set_visible(False)
  ax2.spines["right"].set_visible(False)

  handles, labels = ax1.get_legend_handles_labels()
  fig.legend(
      handles, labels, loc="upper center", bbox_to_anchor=(0.5, 1.05),
      ncol=3, frameon=False, fontsize=9.2,
  )
  fig.tight_layout(rect=(0, 0, 1, 0.94), pad=1.4)
  path = os.path.join(out_dir, "fig3_area_and_vehicle_impact.png")
  fig.savefig(path, bbox_inches="tight")
  plt.close(fig)
  return path


def _plot_pareto_sensitivity(
    out_dir: str,
    sweep_rows: List[Dict[str, Any]],
) -> str:
  """Figure 4 (Slide 14): 18-run Pareto Frontier (Wait vs. Deadhead) & Peripheral Match vs. alpha."""
  flex_colors = {10: "#D93025", 25: "#1A73E8", 45: "#137333"}
  fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.0, 4.3), dpi=220)

  for flex_pct in (10, 25, 45):
    pts = sorted(
        [r for r in sweep_rows if int(r["flexible_drivers_pct"]) == flex_pct],
        key=lambda r: float(r["alpha"]),
    )
    if not pts:
      continue
    waits = [float(r["avg_pickup_wait_min"]) for r in pts]
    deadheads = [float(r["avg_empty_return_km"]) for r in pts]
    alphas = [float(r["alpha"]) for r in pts]
    periph = [float(r["peripheral_match_rate_pct"]) for r in pts]
    color = flex_colors[flex_pct]
    lbl = f"{flex_pct}% flexible drivers"

    ax1.plot(waits, deadheads, marker="o", lw=2.0, color=color, label=lbl)
    ax2.plot(alphas, periph, marker="s", lw=2.0, color=color, label=lbl)

    if flex_pct == 25:
      for r in pts:
        a = float(r["alpha"])
        if a in (0.00, 0.45, 0.65, 0.95):
          ax1.annotate(
              f"α={a:.2f}",
              (float(r["avg_pickup_wait_min"]), float(r["avg_empty_return_km"])),
              textcoords="offset points",
              xytext=(5, 6),
              fontsize=8.5,
              fontweight="bold" if a == 0.65 else "normal",
              color="#202124",
          )

  ax1.set_title("Wait time vs. empty-return Pareto frontier", loc="left", pad=8)
  ax1.set_xlabel("Average pickup wait time (min)")
  ax1.set_ylabel("Average empty-return distance (km)")
  ax1.spines["top"].set_visible(False)
  ax1.spines["right"].set_visible(False)
  ax1.legend(frameon=False, fontsize=8.8, loc="upper right")

  ax2.set_title("Peripheral destination match rate vs. α", loc="left", pad=8)
  ax2.set_xlabel("Driver-preference weight (α)")
  ax2.set_ylabel("Peripheral destination match rate (%)")
  ax2.set_ylim(50, 102)
  ax2.spines["top"].set_visible(False)
  ax2.spines["right"].set_visible(False)
  ax2.legend(frameon=False, fontsize=8.8, loc="lower right")

  fig.tight_layout(pad=1.5)
  path = os.path.join(out_dir, "fig4_pareto_sensitivity.png")
  fig.savefig(path, bbox_inches="tight")
  plt.close(fig)
  return path