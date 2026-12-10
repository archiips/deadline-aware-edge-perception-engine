"""Render documentation charts from a completed benchmark capture."""
import argparse
from collections import defaultdict
import csv
import json
from pathlib import Path

import matplotlib as mpl

mpl.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D

from benchmark import POLICIES, offset_ns

INK = "#142638"
MUTED = "#526679"
GRID = "#d6e1e9"
COLORS = {"fifo": "#2165a4", "latest": "#007c63", "deadline": "#b34325"}
LABELS = {"fifo": "FIFO", "latest": "Latest-frame-first", "deadline": "Deadline-aware"}
mpl.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 11, "text.color": INK, "axes.labelcolor": INK,
    "xtick.color": MUTED, "ytick.color": MUTED, "axes.edgecolor": GRID, "svg.hashsalt": "edge-perception",
    "figure.facecolor": "white", "savefig.facecolor": "white", "axes.spines.right": False,
    "axes.spines.top": False,
})


def heading(fig, title, note):
    fig.text(.095, .95, title, size=21, weight="bold", va="top")
    fig.text(.095, .865, note, size=10, color=MUTED, va="top")


def save(fig, path):
    fig.savefig(path, dpi=150, metadata={"Software": "Phase 3 scheduler benchmark"})
    plt.close(fig)


def throughput(summary, output):
    workloads = ("below", "near", "above")
    groups = {(group["workload"], group["policy"]): group for group in summary["groups"]}
    fig, ax = plt.subplots(figsize=(9.2, 4.5))
    heading(fig, "On-time results across steady loads",
            "Points show the median of three trials. Whiskers show the full observed range.")
    positions = range(len(workloads))
    for offset, policy in zip((-.19, 0, .19), POLICIES):
        runs = [groups[name, policy] for name in workloads]
        medians = [run["median_on_time_per_s"] for run in runs]
        errors = [[median - run["min_on_time_per_s"] for median, run in zip(medians, runs)],
                  [run["max_on_time_per_s"] - median for median, run in zip(medians, runs)]]
        ax.errorbar([pos + offset for pos in positions], medians, yerr=errors, fmt="o", markersize=7,
                    capsize=4, lw=1.65, color=COLORS[policy], label=LABELS[policy])
    ax.set_xticks(list(positions), [f'{name.title()} capacity\n{summary["workloads"][name]["fps"]} FPS offered'
                                     for name in workloads])
    ax.set_ylabel("On-time results per second")
    ax.set_ylim(bottom=0)
    ax.set_xlim(-.4, 2.4)
    ax.grid(axis="y", color=GRID, linewidth=.7)
    ax.set_axisbelow(True)
    handles = [Line2D([0], [0], marker="o", linestyle="none", color=COLORS[p], label=LABELS[p])
               for p in POLICIES]
    ax.legend(handles=handles, loc="upper left", ncol=3, frameon=False, fontsize=9)
    top = max(groups[name, policy]["max_on_time_per_s"] for name in workloads for policy in POLICIES)
    ax.set_ylim(0, top * 1.20)
    fig.subplots_adjust(left=.105, right=.96, top=.77, bottom=.19)
    save(fig, output / "steady-throughput.png")


def waiting_depth(path, duration):
    changes = defaultdict(int)
    with path.open() as stream:
        for row in csv.DictReader(stream):
            if row["admission_ms"]:
                ready = float(row["admission_ms"]) / 1000
                leave = float(row["dispatch_ms"] or row["terminal_ms"]) / 1000
                if leave > ready:
                    changes[ready] += 1
                    changes[leave] -= 1
    points_x, points_y = [0], [0]
    depth = 0
    for time, delta in sorted(changes.items()):
        depth += delta
        points_x.append(time)
        points_y.append(depth)
    points_x.append(max(duration, points_x[-1]))
    points_y.append(0)
    return points_x, points_y


def burst_depth(summary, capture, output):
    workload = summary["workloads"]["burst"]
    burst = workload["burst"]
    start = offset_ns(burst["start"], workload) / 1e9
    end = offset_ns(burst["start"] + burst["count"], workload) / 1e9
    duration = offset_ns(workload["frames"], workload) / 1e9
    fig, axes = plt.subplots(3, 1, sharex=True, figsize=(9.2, 5.1))
    heading(fig, "Queue pressure during a burst",
            f'{workload["fps"]} → {burst["fps"]} → {workload["fps"]} FPS offered · repeat 2 · waiting frames only')
    ends = []
    for ax, policy in zip(axes, POLICIES):
        times, depth = waiting_depth(capture / f"burst-2-{policy}.csv", duration)
        ends.append(times[-1])
        ax.axvspan(start, end, color="#e8f0f8", zorder=0)
        ax.step(times, depth, where="post", color=COLORS[policy], linewidth=1.3)
        ax.set_ylabel(LABELS[policy], rotation=0, labelpad=9, ha="right", size=9)
        ax.set_ylim(-.12, workload["capacity"] + .38)
        ax.set_yticks([0, workload["capacity"]])
        ax.grid(axis="y", color=GRID, linewidth=.65)
    axes[-1].set_xlim(0, max(ends))
    axes[-1].set_xlabel("Seconds since first scheduled release")
    fig.subplots_adjust(left=.23, right=.95, top=.76, bottom=.15, hspace=.32)
    save(fig, output / "burst-queue.png")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    summary = json.loads((args.capture / "summary.json").read_text())
    if summary["incomplete"]:
        parser.error("Charts require a complete benchmark capture")
    args.output.mkdir(parents=True, exist_ok=True)
    throughput(summary, args.output)
    burst_depth(summary, args.capture, args.output)


if __name__ == "__main__":
    main()
