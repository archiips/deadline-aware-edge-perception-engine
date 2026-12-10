"""Run and independently reduce the CPU scheduler benchmark."""
import argparse
from collections import Counter
import csv
from datetime import datetime, timezone
import hashlib
import io
import json
import math
import os
from pathlib import Path
import platform
import re
import statistics
import subprocess
import sys

POLICIES = ("fifo", "latest", "deadline")
COMPLETE = {"on_time", "late"}
DROPS = {
    "fifo": {"queue_full"},
    "latest": {"evicted", "superseded"},
    "deadline": {"evicted", "expired", "infeasible"},
}


def percentile(values, p):
    return sorted(values)[math.ceil(len(values) * p) - 1] if values else None


def offset_ns(frame, workload):
    """Match the integer nanosecond schedule in the C++ replay driver."""
    fps = workload["fps"]
    burst = workload.get("burst")
    span = lambda count, rate: count * 1_000_000_000 // rate
    if not burst or frame <= burst["start"]:
        return span(frame, fps)
    active = min(frame - burst["start"], burst["count"])
    return (span(burst["start"], fps) + span(active, burst["fps"])
            + span(frame - burst["start"] - active, fps))


def workload_matrix(config, nominal):
    base = {name: config[name] for name in ("frames", "deadline_ms", "capacity")}
    steady = [
        dict(base, name=name, fps=max(1, round(nominal * config["load_factors"][name])))
        for name in ("below", "near", "above")
    ]
    below, _, above = steady
    return [
        *steady,
        dict(below, name="burst", burst=dict(config["burst"], fps=above["fps"])),
        dict(above, name="tight_deadline", deadline_ms=config["sensitivity"]["deadline_ms"]),
        dict(above, name="small_queue", capacity=config["sensitivity"]["capacity"]),
    ]


def analyze_trace(trace, logs, workload, policy):
    reader = csv.DictReader(io.StringIO(trace))
    schema = ["frame_id", "release_ms", "deadline_ms", "admission_ms", "dispatch_ms",
              "terminal_ms", "outcome", "detections"]
    if reader.fieldnames != schema:
        raise ValueError("Trace columns do not match the paced CSV format")
    rows = list(reader)
    offered = workload["frames"]
    if [int(row["frame_id"]) for row in rows] != list(range(offered)):
        raise ValueError("Incomplete, duplicated, or reordered frame IDs")
    summary = re.search(r"^frames=(\d+) queue_peak=(\d+) slot_peak=(\d+) peak_rss_bytes=(\d+)$",
                        logs, re.MULTILINE)
    if not summary:
        raise ValueError("Missing resource summary")
    count, queue_peak, slot_peak, rss = map(int, summary.groups())
    if (count != offered or not 0 <= queue_peak <= workload["capacity"]
            or not queue_peak <= slot_peak <= workload["capacity"] + 2 or rss <= 0):
        raise ValueError("Frame totals or resource bounds are inconsistent")

    counts = Counter()
    latency = []
    publications = []
    segments = {}
    allowed = COMPLETE | {"source_miss"} | DROPS[policy]
    burst = workload.get("burst")
    epsilon = 0.000002
    for index, row in enumerate(rows):
        outcome = row["outcome"]
        if outcome not in allowed:
            raise ValueError(f"Unexpected outcome on frame {index}: {outcome}")
        release, deadline, terminal = (float(row[name]) for name in
                                       ("release_ms", "deadline_ms", "terminal_ms"))
        if (not all(map(math.isfinite, (release, deadline, terminal)))
                or abs(release - offset_ns(index, workload) / 1e6) > epsilon
                or abs(deadline - release - workload["deadline_ms"]) > epsilon
                or terminal < release):
            raise ValueError(f"Invalid release, deadline, or terminal time on frame {index}")
        if outcome == "source_miss":
            if (any(row[key] for key in ("admission_ms", "dispatch_ms", "detections"))
                    or terminal < offset_ns(index + 1, workload) / 1e6 - epsilon):
                raise ValueError(f"Invalid source-miss record on frame {index}")
        else:
            admission = float(row["admission_ms"])
            if not (release <= admission <= terminal
                    and admission < offset_ns(index + 1, workload) / 1e6 + epsilon):
                raise ValueError(f"Invalid admission on frame {index}")
            if outcome in COMPLETE:
                dispatch = float(row["dispatch_ms"])
                if (not admission <= dispatch <= terminal or int(row["detections"]) < 0
                        or (terminal <= deadline) != (outcome == "on_time")):
                    raise ValueError(f"Completion disagrees with the trace on frame {index}")
                latency.append(terminal - release)
                if outcome == "on_time":
                    publications.append(terminal)
            elif row["dispatch_ms"] or row["detections"]:
                raise ValueError(f"Dropped frame {index} has completion data")
        counts[outcome] += 1

        if burst:
            segment = "pre" if index < burst["start"] else (
                "burst" if index < burst["start"] + burst["count"] else "recovery")
            segments.setdefault(segment, Counter())[outcome] += 1

    duration_s = offset_ns(offered, workload) / 1e9
    publications.sort()
    return {
        "offered": offered,
        "duration_s": duration_s,
        "counts": dict(counts),
        "segments": {name: dict(counts) for name, counts in segments.items()},
        "on_time_per_s": counts["on_time"] / duration_s,
        "coverage": counts["on_time"] / offered,
        "completed": len(latency),
        "p50_ms": percentile(latency, .50),
        "p95_ms": percentile(latency, .95),
        "p99_ms": percentile(latency, .99),
        "max_latency_ms": max(latency, default=None),
        "max_on_time_gap_ms": max((right - left for left, right in zip(publications, publications[1:])),
                                 default=None),
        "queue_peak": queue_peak,
        "slot_peak": slot_peak,
        "peak_rss_bytes": rss,
    }


def sha256(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def json_write(path, data):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, indent=2, sort_keys=True, allow_nan=False) + "\n")
    temporary.replace(path)


def capture(*command):
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=5, check=True)
        return result.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None


def environment(executable):
    linked = capture("otool", "-L", str(executable)) if sys.platform == "darwin" else capture("ldd", str(executable))
    libraries = [] if linked is None else [
        line.strip().split()[0].rsplit("/", 1)[-1] for line in linked.splitlines()[1:]
        if any(name in line for name in ("onnxruntime", "avcodec", "avformat", "avutil", "swscale"))
    ]
    return {
        "cpu": capture("sysctl", "-n", "machdep.cpu.brand_string") or platform.processor() or platform.machine(),
        "logical_cores": os.cpu_count(),
        "system": platform.system(),
        "system_release": (capture("sw_vers", "-productVersion") or platform.mac_ver()[0])
        if sys.platform == "darwin" else platform.release(),
        "architecture": platform.machine(),
        "linked_libraries": libraries,
        "source_revision": capture("git", "rev-parse", "HEAD"),
        "source_dirty": bool(capture("git", "status", "--porcelain")),
        "binary_sha256": sha256(executable),
        "compiler": (capture("c++", "--version") or "unknown").splitlines()[0],
        "provider": "CPU",
        "precision": "FP32",
        "ort_intra_op_threads": 1,
    }


def calibrate(output, executable, model, video, config):
    count = config["calibration_frames"]
    run = subprocess.run([executable, model, video, str(count)], capture_output=True, text=True, timeout=60)
    (output / "calibration.csv").write_text(run.stdout)
    (output / "calibration.stderr").write_text(run.stderr)
    if run.returncode:
        raise RuntimeError("Calibration failed. See calibration.stderr.")
    frames = [row for row in csv.DictReader(io.StringIO(run.stdout)) if row["type"] == "frame"]
    if [int(row["frame_id"]) for row in frames] != list(range(count)):
        raise ValueError("Calibration frame IDs are incomplete")
    samples = frames[config["warmup_frames"]:]
    service = [float(row["processing_ms"]) for row in samples]
    decode = [float(row["decode_ms"]) for row in samples]
    if not service or any(not math.isfinite(value) or value < 0 for value in service + decode):
        raise ValueError("Invalid calibration timing samples")
    median = statistics.median(service)
    p90 = percentile(service, .90)
    return {
        "sample_count": len(samples), "processing_p50_ms": median, "processing_p90_ms": p90,
        "decode_p50_ms": statistics.median(decode), "nominal_fps": 1000 / median,
        "estimate_ms": max(1, math.ceil(p90)),
    }


def run_trial(output, command, trial, workload):
    stem = trial["id"]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=60)
        trace, logs = result.stdout, result.stderr
        trial["returncode"] = result.returncode
        if result.returncode:
            trial["error"] = f"Process exited {result.returncode}"
        else:
            try:
                analyze_trace(trace, logs, workload, trial["policy"])
            except ValueError as error:
                trial["error"] = str(error)
    except subprocess.TimeoutExpired as error:
        trace = (error.stdout or b"").decode(errors="replace")
        logs = (error.stderr or b"").decode(errors="replace")
        trial["error"] = "Process timed out"
    (output / f"{stem}.csv").write_text(trace)
    (output / f"{stem}.stderr").write_text(logs)
    trial["status"] = "failed" if "error" in trial else "ok"
    print(f'{stem}: {trial["status"]}', flush=True)


def run_benchmark(args):
    config = json.loads(args.config.read_text())
    if config["schema"] != 1 or config["repeats"] < 3:
        raise ValueError("Expected workload schema 1 and at least three repeats")
    for asset, key in ((args.model, "model_sha256"), (args.video, "video_sha256")):
        if sha256(asset) != config[key]:
            raise ValueError(f"Asset hash does not match the workload manifest: {asset.name}")
    output = args.output
    host = environment(args.executable)
    output.mkdir(parents=True)
    calibration = calibrate(output, args.executable, args.model, args.video, config)
    workloads = workload_matrix(config, calibration["nominal_fps"])
    matrix = {workload["name"]: workload for workload in workloads}
    candidates = []
    for workload in workloads:
        for repeat in range(config["repeats"]):
            for policy in POLICIES[repeat % len(POLICIES):] + POLICIES[:repeat % len(POLICIES)]:
                name = workload["name"]
                candidates.append({"id": f"{name}-{repeat + 1}-{policy}", "workload": name,
                                   "repeat": repeat + 1, "policy": policy, "status": "pending"})

    manifest = {"schema": 1, "started_utc": datetime.now(timezone.utc).isoformat(), "environment": host,
                "config": config, "calibration": calibration, "workloads": matrix, "trials": candidates}
    json_write(output / "manifest.json", manifest)
    for trial in candidates:
        workload = matrix[trial["workload"]]
        command = [args.executable, "--paced", trial["policy"], args.model, args.video,
                   *map(str, (workload["fps"], workload["frames"], workload["capacity"],
                              workload["deadline_ms"], calibration["estimate_ms"])),
                   "--warmup", str(config["warmup_frames"])]
        if burst := workload.get("burst"):
            command += ["--burst", *map(str, (burst["start"], burst["count"], burst["fps"]))]
        run_trial(output, command, trial, workload)
        json_write(output / "manifest.json", manifest)
    return reduce_run(output)


def reduce_run(output):
    manifest = json.loads((output / "manifest.json").read_text())
    rows = []
    failures = []
    for trial in manifest["trials"]:
        if trial["status"] != "ok":
            failures.append(trial)
            continue
        stem = trial["id"]
        stats = analyze_trace((output / f"{stem}.csv").read_text(), (output / f"{stem}.stderr").read_text(),
                              manifest["workloads"][trial["workload"]], trial["policy"])
        rows.append(dict(trial, **stats))
    groups = []
    for name in manifest["workloads"]:
        for policy in POLICIES:
            runs = [trial for trial in rows if trial["workload"] == name and trial["policy"] == policy]
            if runs:
                rates = [trial["on_time_per_s"] for trial in runs]
                tails = [trial["p99_ms"] for trial in runs if trial["p99_ms"] is not None]
                gaps = [trial["max_on_time_gap_ms"] for trial in runs if trial["max_on_time_gap_ms"] is not None]
                counts = sum((Counter(trial["counts"]) for trial in runs), Counter())
                groups.append({
                    "workload": name, "policy": policy, "runs": len(runs), "counts": dict(counts),
                    "median_on_time_per_s": statistics.median(rates), "min_on_time_per_s": min(rates),
                    "max_on_time_per_s": max(rates), "median_trial_p99_ms": statistics.median(tails) if tails else None,
                    "largest_on_time_gap_ms": max(gaps, default=None),
                    "peak_rss_bytes": max(trial["peak_rss_bytes"] for trial in runs),
                    "queue_peak": max(trial["queue_peak"] for trial in runs),
                    "slot_peak": max(trial["slot_peak"] for trial in runs),
                    "segments": {segment: dict(sum((Counter(trial["segments"].get(segment, {})) for trial in runs),
                                                  Counter()))
                                 for segment in ("pre", "burst", "recovery")} if name == "burst" else {},
                })
    compact = {key: value for key, value in manifest.items() if key != "trials"}
    json_write(output / "summary.json", dict(compact, groups=groups, trials=rows, incomplete=failures))
    print(f"{len(rows)} valid trials, {len(failures)} incomplete. See {output / 'summary.json'}.")
    return int(bool(failures))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="mode", required=True)
    run = commands.add_parser("run")
    for option in ("executable", "model", "video", "output"):
        run.add_argument(f"--{option}", type=Path, required=True)
    run.add_argument("--config", type=Path, default=Path(__file__).with_name("workloads.json"))
    reduce = commands.add_parser("reduce")
    reduce.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        return run_benchmark(args) if args.mode == "run" else reduce_run(args.output)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print(f"benchmark: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
