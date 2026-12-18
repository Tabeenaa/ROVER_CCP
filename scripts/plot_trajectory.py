#!/usr/bin/env python3
"""
plot_trajectory.py — ROVER CCP Swarm Path Visualiser
=====================================================
Generates a 4-panel figure:
  • Individual trajectory for rover1, rover2, rover3
  • Combined swarm overview (bottom full-width)
Saves trajectory_plot.png and shows interactive window.

Run:
    python plot_trajectory.py
"""

import csv
import os
import matplotlib
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
from collections import defaultdict

matplotlib.rcParams.update({
    "font.family": "DejaVu Sans",
    "axes.titlesize": 11,
    "axes.labelsize": 9,
    "xtick.labelsize": 8,
    "ytick.labelsize": 8,
})

DOCS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs")
LOG_FILE = os.path.join(DOCS_DIR, "telemetry_log.csv")

# -- Colour palette -----------------------------------------------------------
ROVER_STYLE = {
    "rover1": {"color": "#6366f1", "label": "Rover 1 (Physical)"},
    "rover2": {"color": "#f59e0b", "label": "Rover 2 (Digital Twin)"},
    "rover3": {"color": "#10b981", "label": "Rover 3 (Digital Twin)"},
}
DEFAULT_COLOR = "#94a3b8"

# -- Load CSV -----------------------------------------------------------------
if not os.path.exists(LOG_FILE):
    print(f"[ERROR] '{LOG_FILE}' not found. Run logger.py first.")
    raise SystemExit(1)

paths = defaultdict(list)
with open(LOG_FILE, mode="r", encoding="utf-8") as f:
    reader = csv.DictReader(f)
    for row in reader:
        rover = row.get("rover_id", "").strip()
        if not rover:
            continue
        try:
            val_x = row.get("x") or row.get("col")
            val_y = row.get("y") or row.get("row")
            if val_x not in (None, "") and val_y not in (None, ""):
                paths[rover].append((float(val_x), float(val_y)))
        except ValueError:
            continue

if not paths:
    print("[ERROR] No valid coordinate data found in log file.")
    raise SystemExit(0)

print(f"Loaded paths: { {k: len(v) for k, v in paths.items()} }")

# -- Helper -------------------------------------------------------------------
def plot_rover_on_ax(ax, rover_id, points):
    style = ROVER_STYLE.get(rover_id, {"color": DEFAULT_COLOR, "label": rover_id})
    color = style["color"]
    label = style["label"]
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    ax.plot(xs, ys, linewidth=1.3, color=color, alpha=0.85, zorder=2)
    ax.scatter(xs[0],  ys[0],  s=60, color="white", edgecolors=color, linewidths=2, zorder=4, label="Start")
    ax.scatter(xs[-1], ys[-1], s=70, marker="*", color=color, zorder=4, label="End")
    step = max(1, len(xs) // 40)
    ax.scatter(xs[::step], ys[::step], s=6, color=color, alpha=0.5, zorder=3)
    ax.set_title(f"{label} — {len(xs)} pts", fontweight="bold", pad=5)
    ax.set_xlabel("X (m / col)")
    ax.set_ylabel("Y (m / row)")
    ax.invert_yaxis()
    ax.grid(True, linestyle="--", linewidth=0.5, alpha=0.5)
    ax.set_facecolor("#f8f9ff")
    bbox_props = dict(boxstyle="round,pad=0.3", facecolor="white", edgecolor=color, alpha=0.8, linewidth=1)
    ax.annotate(f"{len(xs)} pts", xy=(0.97, 0.97), xycoords="axes fraction",
                ha="right", va="top", fontsize=7, bbox=bbox_props, color=color)
    return mpatches.Patch(color=color, label=label)

# -- Build figure -------------------------------------------------------------
ROVERS = ["rover1", "rover2", "rover3"]
fig = plt.figure(figsize=(16, 11))
fig.patch.set_facecolor("#1e1e2e")
fig.suptitle("ROVER CCP — Swarm Trajectory Report", fontsize=14, fontweight="bold", color="white", y=0.98)

gs = fig.add_gridspec(2, 3, hspace=0.42, wspace=0.35, left=0.06, right=0.97, top=0.92, bottom=0.07)

# Top row: one panel per rover
for idx, rover_id in enumerate(ROVERS):
    ax = fig.add_subplot(gs[0, idx])
    ax.set_facecolor("#f8f9ff")
    if rover_id in paths and paths[rover_id]:
        plot_rover_on_ax(ax, rover_id, paths[rover_id])
    else:
        style = ROVER_STYLE.get(rover_id, {"color": DEFAULT_COLOR, "label": rover_id})
        ax.text(0.5, 0.5, f"No data for\n{rover_id}", transform=ax.transAxes,
                ha="center", va="center", fontsize=10, color="#94a3b8")
        ax.set_title(style["label"], fontweight="bold", pad=5)
        ax.grid(True, linestyle="--", linewidth=0.5, alpha=0.5)

# Bottom row: combined swarm view (full width)
ax_all = fig.add_subplot(gs[1, :])
ax_all.set_facecolor("#f0f1ff")
ax_all.set_title("Combined Swarm Overview — All Rovers", fontweight="bold", pad=6)
ax_all.set_xlabel("X Position (metres / col)")
ax_all.set_ylabel("Y Position (metres / row)")
ax_all.invert_yaxis()
ax_all.grid(True, linestyle="--", linewidth=0.5, alpha=0.5)

combined_patches = []
for rover_id in ROVERS:
    if rover_id not in paths or not paths[rover_id]:
        continue
    pts = paths[rover_id]
    style = ROVER_STYLE.get(rover_id, {"color": DEFAULT_COLOR, "label": rover_id})
    color = style["color"]
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    ax_all.plot(xs, ys, linewidth=1.5, color=color, alpha=0.85, zorder=2)
    ax_all.scatter(xs[0],  ys[0],  s=80, color="white", edgecolors=color, linewidths=2.5, zorder=5)
    ax_all.scatter(xs[-1], ys[-1], s=80, marker="*", color=color, zorder=5)
    step = max(1, len(xs) // 30)
    ax_all.scatter(xs[::step], ys[::step], s=8, color=color, alpha=0.4, zorder=3)
    combined_patches.append(mpatches.Patch(color=color, label=f"{style['label']} ({len(xs)} pts)"))

if combined_patches:
    ax_all.legend(handles=combined_patches, loc="upper right", fontsize=8, framealpha=0.9)

# -- Save ---------------------------------------------------------------------
OUT_PNG = os.path.join(DOCS_DIR, "trajectory_plot.png")
plt.savefig(OUT_PNG, dpi=180, bbox_inches="tight", facecolor=fig.get_facecolor())
print(f"[OK] Saved -> {OUT_PNG}")

try:
    plt.show()
except Exception:
    pass
