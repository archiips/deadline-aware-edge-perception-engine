# Deadline-Aware Edge Perception Engine implementation plan

[Project design](PROJECT_DETAILS.md) · [Architecture overview](docs/architecture.webp)

The release is complete when a reviewer can run a recorded workload, reproduce the comparison of three scheduling policies, and inspect same-session Colab CPU/CUDA results. The main measure is on-time results per second with complete frame accounting. All NVIDIA work runs in Colab. The open-source contribution has its own project and is independent of this release.

## Phase 1 · Mac CPU vertical slice

- [x] Pin a batch-one FP32 detector and reusable traffic video. Record upstream revisions, licenses, and SHA-256 checksums.
- [x] Build a C++20 CLI with CMake. Decode frames, letterbox and normalize RGB input for NanoDet, execute ONNX Runtime on CPU, decode class scores and boxes, and emit CSV records keyed by frame ID.
- [x] Replay a real clip and verify expected traffic detections, finite source-coordinate boxes and contiguous frame IDs. Check invalid inputs and clean EOF. Document how to reproduce the run.

**Decision.** Use OpenCV Zoo NanoDet at 416 × 416 and the CC0 Munich rush-hour clip. Use installed FFmpeg libraries for native video decode and resize. OpenCV would add another dependency for the same baseline, while a Python bridge would move the inference path out of the C++ executable. Use the official ONNX Runtime C++ release locally. Keep the baseline serial and unpaced so its per-frame decode and processing times stay distinct from future paced replay and deadline measurements.

**Review revision.** Separate frame and detection records so zero-detection frames remain visible. Verify real detections in addition to build success. Keep downloaded assets and build products out of source control. Treat malformed input and backend failure as errors. Keep preprocessing geometry explicit and reject unexpected model tensor shapes. The baseline validates the sample path and produces raw timings for calibration. Scheduler service under load is a later experiment.

**Verification (December 10, 2026).** A fresh Release configure and build passed with AppleClang on Apple Silicon. CTest passed seven checks, including full 500-frame EOF, traffic detections, frame identity and box bounds, malformed and missing video, missing model, and invalid frame limit. The 12-frame CSV sample contains 50 detections, including 40 car detections. These counts validate the baseline path and do not measure detector accuracy. Run instructions and SHA-256 checksums are in the [README](README.md).

## Phase 2 · Bounded replay and scheduling

- [x] Add a paced replay producer using scheduled monotonic release times, a bounded queue, a frame-slot pool and one inference worker.
- [x] Implement bounded FIFO, latest-frame-first and deadline-aware policies as specified in the design. Record every terminal outcome and reason by frame ID.
- [x] Verify dispatch, overflow, expiry, drain and cancellation using a fake clock and scripted service times. Test slot reuse and outcome conservation under sustained load. Exercise address and thread sanitizers separately when supported.

**Exit evidence.** Deterministic policy cases pass and a real-video overload run reconciles all offered IDs. Queue and frame-pool high-water marks stay within the configured capacities.

**Pilot result (December 10, 2026).** The default suite passed 18/18. Address/UndefinedBehaviorSanitizer and ThreadSanitizer each passed the eight dependency-independent scheduler and replay cases. Each policy accounted for all 60 frames in the real-clip overload check. See the [pilot spec and review](docs/phase-2-pilot.md).

## Phase 3 · Reproducible scheduler benchmark

- [x] Add versioned workloads below, near and above capacity, plus a burst and recovery scenario. Freeze the service estimate per trial and hold the arrival schedule, model and capacities constant across policies.
- [x] Save run manifests, frame traces and a reducer for on-time results per second, outcome proportions, completed-frame percentiles, publication gaps and resource use.
- [x] Repeat each comparison at least three times with varied order, report spread and include sensitivity to deadline and capacity. Separate incomplete runs, source misses and steady-state results.

**Exit evidence.** A second run can recreate the report from raw traces. The analysis addresses whether deadline-aware dropping beats latest-frame-first and under what conditions.

**Benchmark result (December 10, 2026).** Completed 54 CPU trials across six workloads. Reconciled all 4,536 frame outcomes, including 11 source misses. See the [Mac CPU report and raw capture](docs/benchmarks/mac-cpu.md).

## Phase 4 · Colab CUDA

- [x] Add CUDA provider selection to the native executable and validate actual provider placement and output parity against same-session FP32 CPU results.
- [x] Package a repeatable launch via the Colab CLI or notebook. Use Colab MCP for interactive debugging if supported. Export raw results and environment manifests before ending the runtime.
- [x] Run paired CPU and CUDA experiments on the same Colab host. Report Mac measurements separately. Pursue overlap, alternate precision or batching only when a profile or explicit experiment warrants it.

**Exit evidence.** A fresh Colab runtime can rebuild and run paired trials. Saved records identify the driver, GPU, runtime, provider placement, input hashes and trial settings.

**Benchmark result (December 10, 2026).** The same Colab T4 VM ran three serial pairs and 36 paced trials. GPU placement and output parity were verified before timing. See the [paired results and capture](docs/benchmarks/colab-t4.md).

## Phase 5 · Release and portfolio

- [ ] Publish build and run instructions, the benchmark report, raw evidence or retrieval instructions, and the original and detailed architecture diagrams.
- [x] Render and verify a short trace replay demonstrating overload under FIFO and deadline-aware scheduling.
- [x] Review the release candidate and rerun the CPU instructions from a clean build.
- [ ] Write résumé bullets after release review.

**Exit evidence.** A reviewer can run the sample, reproduce the summaries and identify the workload and machine behind every performance claim.

**Review snapshot (December 10, 2026).** The README and [17-second demo](docs/demo/fifo-vs-deadline.mp4) are ready for review. Clean Release build and 22 CTest cases passed. Publication is pending.

## Deferred experiments

Live capture, physical edge deployment, multiple cameras, TensorRT, FP16 and INT8 remain follow-up work. If precision changes, use labeled evaluation and report accuracy alongside the timing results.
