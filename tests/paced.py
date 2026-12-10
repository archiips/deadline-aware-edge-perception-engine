"""Reconcile real replay outcomes independently of the C++ scheduler."""
import csv
import io
import math
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

exe, model, clip, policy, report_path = sys.argv[1:]
fps, frames, capacity, budget, estimate = 120, 60, 2, 70, 25
run = subprocess.run(
    [exe, "--paced", policy, model, clip, *map(str, (fps, frames, capacity, budget, estimate))],
    capture_output=True,
    text=True,
    check=True,
    timeout=20,
)
rows = list(csv.DictReader(io.StringIO(run.stdout)))
assert [int(row["frame_id"]) for row in rows] == list(range(frames))
counts = Counter(row["outcome"] for row in rows)
drops_by_policy = {
    "fifo": {"queue_full"},
    "latest": {"evicted", "superseded"},
    "deadline": {"evicted", "expired", "infeasible"},
}
assert counts.keys() <= {"source_miss", "on_time", "late"} | drops_by_policy[policy], counts
assert counts["on_time"] + counts["late"] > 0, counts
assert sum(counts[reason] for reason in drops_by_policy[policy]) + counts["source_miss"] > 0, counts

for index, row in enumerate(rows):
    release, deadline, terminal = (float(row[key]) for key in ("release_ms", "deadline_ms", "terminal_ms"))
    assert all(map(math.isfinite, (release, deadline, terminal))), row
    assert abs(release - index * 1000 / fps) < 0.000002, row
    assert abs(deadline - release - budget) < 0.000002, row
    if row["outcome"] == "source_miss":
        assert terminal >= (index + 1) * 1000 / fps - 0.000002, row
        assert not row["admission_ms"] and not row["dispatch_ms"] and not row["detections"], row
        continue

    admission = float(row["admission_ms"])
    assert release <= admission <= terminal, row
    if row["outcome"] in ("on_time", "late"):
        dispatch = float(row["dispatch_ms"])
        assert admission <= dispatch <= terminal and int(row["detections"]) >= 0, row
        assert (terminal <= deadline) == (row["outcome"] == "on_time"), row
    else:
        assert not row["dispatch_ms"] and not row["detections"], row

summary = re.search(r"frames=(\d+) queue_peak=(\d+) slot_peak=(\d+)", run.stderr)
assert summary, run.stderr
offered, queue_peak, slot_peak = map(int, summary.groups())
assert offered == sum(counts.values()) == frames
assert 0 < queue_peak <= capacity and queue_peak <= slot_peak <= capacity + 2
Path(report_path).write_text(run.stdout)
print(f"{policy}: {dict(sorted(counts.items()))}, queue peak={queue_peak}, slot peak={slot_peak}")
