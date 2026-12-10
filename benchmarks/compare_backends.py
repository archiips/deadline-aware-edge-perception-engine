"""Validate and compare CPU/CUDA on one Linux GPU VM."""
import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import io
import json
import math
from pathlib import Path
import re
import statistics
import subprocess

from benchmark import POLICIES, analyze_trace, environment, json_write, percentile, sha256

BACKENDS = ("cpu", "cuda")
WARMUP = 8
SERIAL_FRAMES = 80
PROFILE_FRAMES = 12
PACED_FRAMES = 60
REPEATS = 3


def node_placement(profile):
    counts = Counter()
    for event in profile:
        if event.get("cat") != "Node":
            continue
        attributes = event.get("args", {})
        if provider := attributes.get("provider"):
            counts[(provider, attributes.get("op_name", "unknown"))] += 1
    return {provider: {op: count for (ep, op), count in sorted(counts.items()) if ep == provider}
            for provider in sorted({ep for ep, _ in counts})}


def intersection_over_union(a, b):
    overlap = math.prod(max(0, min(a[i + 2], b[i + 2]) - max(a[i], b[i])) for i in range(2))
    area = lambda box: (box[2] - box[0]) * (box[3] - box[1])
    return overlap / (area(a) + area(b) - overlap)


def serial_rows(trace, expected):
    rows = list(csv.DictReader(io.StringIO(trace)))
    frames = [row for row in rows if row["type"] == "frame"]
    if [int(row["frame_id"]) for row in frames] != list(range(expected)):
        raise ValueError("Serial run did not complete the expected frames")
    return rows, frames


def detection_groups(rows):
    groups = defaultdict(list)
    for row in rows:
        if row["type"] == "detection":
            box = tuple(float(row[key]) for key in ("x1", "y1", "x2", "y2"))
            score = float(row["confidence"])
            if (not all(math.isfinite(value) for value in (*box, score))
                    or not (box[0] < box[2] and box[1] < box[3] and 0 <= score <= 1)):
                raise ValueError("Invalid detection geometry or confidence")
            groups[(int(row["frame_id"]), int(row["class_id"]))].append((box, score))
    return groups


def parity(cpu_rows, cuda_rows):
    cpu = detection_groups(cpu_rows)
    cuda = detection_groups(cuda_rows)
    matches = []
    for key in cpu.keys() & cuda.keys():
        candidates = []
        for i, (a, score_a) in enumerate(cpu[key]):
            for j, (b, score_b) in enumerate(cuda[key]):
                iou = intersection_over_union(a, b)
                difference = abs(score_a - score_b)
                if iou >= .95 and difference <= .01:
                    candidates.append((iou, difference, i, j))
        selected_cpu, selected_cuda = set(), set()
        for iou, difference, i, j in sorted(candidates, key=lambda match: (-match[0], match[1], *match[2:])):
            if i not in selected_cpu and j not in selected_cuda:
                selected_cpu.add(i)
                selected_cuda.add(j)
                matches.append((iou, difference))

    totals = {name: sum(map(len, groups.values())) for name, groups in zip(BACKENDS, (cpu, cuda))}
    return {"detections": totals, "matched": len(matches),
            "minimum_iou": min((iou for iou, _ in matches), default=None),
            "maximum_score_delta": max((diff for _, diff in matches), default=None),
            "passed": bool(matches) and len(matches) / max(totals.values()) >= .98}


def timing(frames):
    stats = {}
    for key in ("processing_ms", "total_ms"):
        values = [float(row[key]) for row in frames[WARMUP:]]
        if any(not math.isfinite(value) or value <= 0 for value in values):
            raise ValueError("Invalid serial latency")
        stats[key] = {"p50": statistics.median(values), "p95": percentile(values, .95),
                      "p90": percentile(values, .90)}
    return stats


def capture(command, cwd, prefix):
    result = subprocess.run(command, cwd=cwd, capture_output=True, text=True, timeout=120)
    prefix.with_suffix(".csv").write_text(result.stdout)
    prefix.with_suffix(".stderr").write_text(result.stderr)
    if result.returncode:
        raise RuntimeError(f"{prefix.name} exited {result.returncode}: {result.stderr[-2000:]}")
    return result.stdout, result.stderr


def gpu_info():
    command = ["nvidia-smi", "--query-gpu=name,driver_version,memory.total", "--format=csv,noheader"]
    return subprocess.check_output(command, text=True, timeout=10).strip()


def boot_digest():
    return hashlib.sha256(Path("/proc/sys/kernel/random/boot_id").read_bytes()).hexdigest()


def comparison(args):
    fixture = json.loads(Path(__file__).with_name("workloads.json").read_text())
    assets = {name: sha256(getattr(args, name)) for name in ("model", "video")}
    if any(fixture[f"{name}_sha256"] != digest for name, digest in assets.items()):
        raise ValueError("Model or video failed the pinned hash check")
    output = args.output.resolve()
    output.mkdir(parents=True)
    binary, model, video = (getattr(args, name).resolve() for name in ("executable", "model", "video"))
    host = environment(binary)
    host.pop("provider")
    host["cuda_tf32"] = False
    host["gpu_name_driver_memory"] = gpu_info()
    host["boot_id_sha256"] = boot_digest()
    host["source_bundle_sha256"] = args.bundle_sha256
    host["runtime"] = "Google Colab" if args.bundle_sha256 else "Linux GPU host"
    summary = {"environment": host, "assets": assets, "status": "running",
               "profile_frames": PROFILE_FRAMES, "serial_frames": SERIAL_FRAMES,
               "warmup_frames": WARMUP, "repeats": REPEATS, "placement": {},
               "serial": {}, "paced": {}}
    json_write(output / "summary.json", summary)

    try:
        detections = {}
        for backend in BACKENDS:
            command = [binary, "--backend", backend, "--ort-profile", f"ort-{backend}", model, video,
                       str(PROFILE_FRAMES)]
            trace, log = capture(command, output, output / f"profile-{backend}")
            filename = re.search(r"^ort_profile=(ort-[\w_.-]+\.json)$", log, re.MULTILINE)
            if not filename:
                raise ValueError(f"Missing {backend} ONNX Runtime profile filename")
            profile_path = output / filename[1]
            summary["placement"][backend] = node_placement(json.loads(profile_path.read_text()))
            detections[backend], _ = serial_rows(trace, PROFILE_FRAMES)

        if set(summary["placement"]["cpu"]) != {"CPUExecutionProvider"}:
            raise ValueError("The reference profile is not CPU-only")
        if not summary["placement"]["cuda"].get("CUDAExecutionProvider", {}).get("Conv"):
            raise ValueError("The CUDA profile does not show convolution on the GPU")
        summary["parity"] = parity(detections["cpu"], detections["cuda"])
        if not summary["parity"]["passed"]:
            raise ValueError(f"CPU and CUDA output parity failed: {summary['parity']}")

        for repeat in range(REPEATS):
            order = BACKENDS if repeat % 2 == 0 else BACKENDS[::-1]
            for backend in order:
                command = [binary, "--backend", backend, model, video, str(SERIAL_FRAMES)]
                stem = f"serial-{repeat + 1}-{backend}"
                trace, _ = capture(command, output, output / stem)
                _, frames = serial_rows(trace, SERIAL_FRAMES)
                summary["serial"].setdefault(backend, []).append(timing(frames))
            json_write(output / "summary.json", summary)

        processing = {name: statistics.median(run["processing_ms"]["p50"] for run in summary["serial"][name])
                      for name in BACKENDS}
        summary["serial_median_processing_ms"] = processing
        summary["serial_processing_speedup"] = processing["cpu"] / processing["cuda"]
        summary["estimate_ms"] = {
            name: max(1, math.ceil(statistics.median(run["processing_ms"]["p90"]
                                                   for run in summary["serial"][name])))
            for name in BACKENDS
        }
        # Include decode in the load anchor to leave an achievable source cadence.
        nominal = 1000 / statistics.median(run["total_ms"]["p50"] for run in summary["serial"]["cpu"])
        for name, factor in (("near_cpu", 1.0), ("above_cpu", 1.6)):
            workload = {"fps": max(1, round(factor * nominal)), "frames": PACED_FRAMES,
                        "capacity": 4, "deadline_ms": 70}
            summary["paced"][name] = {"workload": workload, "trials": []}
            for repeat in range(REPEATS):
                order = BACKENDS if repeat % 2 == 0 else BACKENDS[::-1]
                for policy in POLICIES[repeat:] + POLICIES[:repeat]:
                    for backend in order:
                        stem = f"{name}-{repeat + 1}-{policy}-{backend}"
                        command = [binary, "--backend", backend, "--paced", policy, model, video,
                                   *map(str, (workload["fps"], PACED_FRAMES, 4, 70,
                                              summary["estimate_ms"][backend])),
                                   "--warmup", str(WARMUP)]
                        trace, logs = capture(command, output, output / stem)
                        result = analyze_trace(trace, logs, workload, policy)
                        summary["paced"][name]["trials"].append(
                            dict(result, backend=backend, policy=policy, repeat=repeat + 1, trace=stem))
                    json_write(output / "summary.json", summary)
                print(f"{name}: completed pair set {repeat + 1}/{REPEATS}", flush=True)

        if host["boot_id_sha256"] != boot_digest() or host["gpu_name_driver_memory"] != gpu_info():
            raise RuntimeError("Colab VM or GPU identity changed during the run")
        summary["status"] = "complete"
    except Exception as error:
        summary["status"] = "failed"
        summary["error"] = str(error)
        raise
    finally:
        json_write(output / "summary.json", summary)
    print(f"CPU/CUDA processing speedup: {summary['serial_processing_speedup']:.2f}x", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for argument in ("executable", "model", "video", "output"):
        parser.add_argument(f"--{argument}", type=Path, required=True)
    parser.add_argument("--bundle-sha256")
    comparison(parser.parse_args())
