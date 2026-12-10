"""Check the published CLI contract on the pinned traffic fixture."""
import csv
import io
import math
import subprocess
import sys

exe, model, clip, mode = sys.argv[1:]
arguments = {
    "traffic_smoke": [model, clip, "12"],
    "clean_eof": [model, clip],
    "invalid_video": [model, clip + ".missing", "12"],
    "malformed_video": [model, model, "12"],
    "invalid_model": [model + ".missing", clip, "12"],
    "invalid_limit": [model, clip, "0"],
}
errors = {
    "invalid_video": "video",
    "malformed_video": "video",
    "invalid_model": ".missing",
    "invalid_limit": "MAX_FRAMES",
}

run = subprocess.run([exe, *arguments[mode]], capture_output=True, text=True, check=False)
if mode in errors:
    assert run.returncode != 0 and errors[mode] in run.stderr, run.stderr
    sys.exit(0)

assert run.returncode == 0, run.stderr
rows = list(csv.DictReader(io.StringIO(run.stdout)))
frames = [r for r in rows if r["type"] == "frame"]
assert [int(r["frame_id"]) for r in frames] == list(range(500 if mode == "clean_eof" else 12))
for row in frames:
    for key in ("decode_ms", "processing_ms", "total_ms"):
        duration = float(row[key])
        assert math.isfinite(duration) and duration >= 0, row
detections = [r for r in rows if r["type"] == "detection"]
assert any(int(r["class_id"]) in (2, 5, 7) for r in detections), "Expected at least one road vehicle"
for row in detections:
    x1, y1, x2, y2 = (float(row[key]) for key in ("x1", "y1", "x2", "y2"))
    assert 0 <= x1 < x2 <= 1920 and 0 <= y1 < y2 <= 1080, row
    assert 0 <= float(row["confidence"]) <= 1 and 0 <= int(row["frame_id"]) < len(frames), row
assert len(rows) == len(frames) + len(detections)
