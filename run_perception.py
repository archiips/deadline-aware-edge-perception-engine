"""Replay a local video through all three C++ perception schedulers."""
import argparse
from collections import Counter
import csv
from datetime import datetime
from html import escape
import io
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from urllib.request import urlopen

from benchmarks.benchmark import DROPS, POLICIES, analyze_trace, json_write, percentile, sha256

ROOT = Path(__file__).resolve().parent
MODEL = ROOT / ".local/assets/nanodet.onnx"
MODEL_URL = (
    "https://media.githubusercontent.com/media/opencv/opencv_zoo/"
    "48b10fa505aeb51fbd127fc60a5c660040e823b7/models/object_detection_nanodet/"
    "object_detection_nanodet_2022nov.onnx"
)
NAMES = {"fifo": "FIFO", "latest": "Latest-frame-first", "deadline": "Deadline-aware"}


def detector():
    digest = json.loads((ROOT / "benchmarks/workloads.json").read_text())["model_sha256"]
    if MODEL.exists():
        if sha256(MODEL) != digest:
            raise ValueError(f"Cached detector failed its checksum. Move the file aside and retry: {MODEL}")
        return MODEL, digest
    MODEL.parent.mkdir(parents=True, exist_ok=True)
    print("Downloading the built-in NanoDet weights (one-time setup).", flush=True)
    with tempfile.NamedTemporaryFile(dir=MODEL.parent, prefix=".nanodet-", delete=False) as file:
        pending = Path(file.name)
    try:
        with urlopen(MODEL_URL, timeout=30) as response, pending.open("wb") as file:
            shutil.copyfileobj(response, file)
        if sha256(pending) != digest:
            raise ValueError("Downloaded detector failed its checksum")
        pending.replace(MODEL)
    finally:
        pending.unlink(missing_ok=True)
    return MODEL, digest


def capture(directory, name, args, timeout):
    result = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    trace = directory / f"{name}.csv"
    log = directory / f"{name}.log"
    trace.write_text(result.stdout)
    log.write_text(result.stderr)
    if result.returncode:
        raise ValueError(f"{name} failed. See {log}: {result.stderr.strip()[-500:]}")
    return result.stdout, result.stderr


def calibration(directory, executable, model, video, limit):
    trial_limit = min(limit, 32)
    trace, _ = capture(directory, "calibration", [executable, model, video, str(trial_limit)], 120)
    rows = [row for row in csv.DictReader(io.StringIO(trace)) if row["type"] == "frame"]
    count = len(rows)
    if not 0 < count <= trial_limit or [int(r["frame_id"]) for r in rows] != list(range(count)):
        raise ValueError("Calibration produced an invalid frame cohort")
    warmup = min(4, count // 3)
    durations = [float(row["processing_ms"]) for row in rows[warmup:]]
    if any(not math.isfinite(duration) or duration < 0 for duration in durations):
        raise ValueError("Calibration produced invalid timings")
    estimate = min(60_000, max(1, math.ceil(percentile(durations, .9))))
    return warmup, estimate, len(durations)


def render_report(result):
    rows = []
    for policy, stats in result["policies"].items():
        counts = Counter(stats["counts"])
        dropped = sum(counts[reason] for reason in DROPS[policy])
        p95 = "—" if stats["p95_ms"] is None else f"{stats['p95_ms']:.1f} ms"
        rows.append(
            f"<tr><th scope='row'>{NAMES[policy]}</th><td>{counts['on_time']}</td>"
            f"<td>{counts['late']}</td><td>{dropped}</td><td>{counts['source_miss']}</td>"
            f"<td>{stats['on_time_per_s']:.2f}</td><td>{p95}</td>"
            f"<td><a href='{policy}.csv'>Trace</a> · <a href='{policy}.log'>Log</a></td></tr>"
        )
    settings = result["settings"]
    return f"""<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Local perception report</title>
<style>
  :root {{ color-scheme: light dark; font-family: system-ui, sans-serif }}
  body {{ margin: 0 auto; max-width: 66rem; padding: 1.5rem; line-height: 1.55 }}
  h1 {{ letter-spacing: -.045em; line-height: 1.1 }}
  p {{ max-width: 78ch }}
  .table {{ overflow: auto; border-block: 1px solid GrayText }}
  table {{ width: 100%; border-collapse: collapse }}
  th, td {{ padding: .6rem; white-space: nowrap; text-align: right; border-bottom: 1px solid color-mix(in srgb, CanvasText 18%, transparent) }}
  th:first-child {{ text-align: left }}
</style>
<main>
<h1>Local perception report</h1>
<p><strong>{escape(result['video'])}</strong> · NanoDet FP32 on CPU</p>
<p>{settings['fps']} FPS target · {settings['deadline_ms']} ms deadline · {settings['capacity']} waiting slots
· {settings['frames']} scheduled frames per policy (limit {settings['frame_limit']})</p>
<div class="table" tabindex="0" aria-label="Scrollable scheduler results">
<table><thead><tr><th scope="col">Scheduler</th><th scope="col">On time</th>
<th scope="col">Late</th><th scope="col">Dropped</th><th scope="col">Source misses</th>
<th scope="col">On time/s</th><th scope="col">p95 latency</th><th scope="col">Evidence</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table>
</div>
<p>Each row is one run on this machine. On-time rate uses the scheduled offering window.
Latency runs from scheduled arrival to result and includes completed frames only.
Source misses happened before queue admission. Dropped frames were discarded by the scheduler.</p>
<p>The deadline-aware policy used a {settings['estimate_ms']} ms service estimate
from {settings['calibration_samples']} serial samples. Each run warmed up on {settings['warmup_frames']} frames.</p>
<p><a href="report.json">Machine-readable report</a> · <a href="calibration.csv">Calibration trace</a></p>
</main></html>
"""


def run(args):
    video = args.video.resolve()
    executable = args.engine.resolve()
    if not video.is_file():
        raise ValueError(f"Expected a local video file: {video}")
    if not executable.is_file():
        raise ValueError("The C++ engine is missing. Run bash scripts/setup-local.sh first.")
    output = args.output or ROOT / "build/reports" / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    output = output.resolve()
    output.mkdir(parents=True)
    model, digest = detector()
    warmup, estimate, samples = calibration(output, executable, model, video, args.frames)
    workload = {"fps": args.fps, "deadline_ms": args.deadline_ms, "capacity": args.capacity}
    results = {}
    for policy in POLICIES:
        print(f"Running {NAMES[policy]}…", flush=True)
        command = [executable, "--paced", policy, model, video,
                   *map(str, (args.fps, args.frames, args.capacity, args.deadline_ms, estimate)),
                   "--warmup", str(warmup)]
        trace, log = capture(output, policy, command, args.frames / args.fps + 120)
        offered = sum(1 for _ in csv.DictReader(io.StringIO(trace)))
        if not 0 < offered <= args.frames or (results and offered != workload["frames"]):
            raise ValueError(f"{policy}: input ended at a different frame. See {output}")
        workload["frames"] = offered
        results[policy] = analyze_trace(trace, log, workload, policy)

    result = {"schema": 1, "video": video.name, "model": "OpenCV Zoo NanoDet 2022nov FP32",
              "model_sha256": digest, "backend": "CPU",
              "settings": dict(workload, frame_limit=args.frames, estimate_ms=estimate,
                               warmup_frames=warmup, calibration_samples=samples),
              "policies": results}
    json_write(output / "report.json", result)
    (output / "report.html").write_text(render_report(result))
    print(f"Open report: {(output / 'report.html').as_uri()}")


def bounded(upper):
    def parse(text):
        value = int(text)
        if not 1 <= value <= upper:
            raise argparse.ArgumentTypeError(f"expected an integer in [1, {upper}]")
        return value
    return parse


def add_run_arguments(parser):
    parser.add_argument("--fps", type=bounded(1000), default=30, help="Target arrival rate (default: 30)")
    parser.add_argument("--deadline-ms", type=bounded(60_000), default=100,
                        help="Per-frame deadline in milliseconds (default: 100)")
    parser.add_argument("--capacity", type=bounded(1024), default=4, help="Waiting slots (default: 4)")
    parser.add_argument("--frames", type=bounded(100_000), default=300, help="Frame limit (default: 300)")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path, help="Local video file")
    add_run_arguments(parser)
    parser.add_argument("--engine", type=Path, default=ROOT / "build/edge_perception", help="Native engine path")
    parser.add_argument("--output", type=Path, help="New report directory (default: timestamped under build/reports)")
    args = parser.parse_args()
    try:
        run(args)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(f"perception: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
