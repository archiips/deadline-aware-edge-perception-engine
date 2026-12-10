# Deadline-Aware Edge Perception Engine

**Status** · CPU replay, bounded scheduling, the [Mac CPU benchmark](docs/benchmarks/mac-cpu.md) and the [paired Colab benchmark](docs/benchmarks/colab-t4.md) are complete. See the [phased implementation plan](PROJECT_PLAN.md) and [baseline run instructions](README.md).

Build a C++20 command-line runtime that replays camera frames, runs object detection and measures how many usable results it delivers before their deadlines. The audience is a systems or ML infrastructure reviewer who wants to reproduce the experiment and understand the trade-offs. The central question is whether a scheduler that estimates time remaining can deliver more timely results than FIFO or a simple freshness policy under the same load.

## Scope and definition of done

The first complete release includes recorded-video replay with FFmpeg, one fixed-shape ONNX detector, a bounded pipeline, three scheduling policies, a Mac CPU workflow, and a matching Linux CPU/CUDA comparison on Google Colab. Deliver a reproducible CLI example, machine-readable traces, a benchmark report and a short demonstration of the running engine under overload. GPU execution takes place in Colab. The engine measures **soft real-time** behavior. Its reported maximum latency is an observation from a particular workload.

Live capture, multiple streams, batch inference, FP16/INT8, TensorRT and physical edge deployment are follow-up experiments. Begin with batch size one and FP32. The CPU baseline uses OpenCV Zoo NanoDet and the CC0 Munich rush-hour clip. Pin their hashes, sources, licenses, input shape and preprocessing rules. Where redistribution is restricted, document how to obtain the assets and keep them out of the repository.

## Architecture

![Original high-level architecture](docs/architecture.webp)

```mermaid
flowchart LR
    A[FFmpeg decode and paced replay] --> B[Preallocated frame slots]
    B --> C[Bounded ready queue]
    C --> D[Policy and deadline check]
    D --> E[Single worker with cached input buffers]
    E --> F[ONNX Runtime CPU or CUDA]
    F --> G[Postprocess and publish result]
    A -. offer and source timing .-> H[Frame outcome records]
    C -. queue depths and evictions .-> H
    D -. skips .-> H
    G -. completed results and timing .-> H
    H --> I[JSON or CSV and report]
```

| Component | Responsibility |
| --- | --- |
| Replay producer | Decode and offer frames against absolute monotonic target times. Retain source index and report replay jitter and source-side misses. Use a minimal decoder staging buffer and keep file I/O off the inference thread. |
| Frame pool and queue | Give each queued or in-flight frame exclusive ownership of a slot. Allocate for the queue, one in-flight slot and one producer staging slot. Move handles through the queue and return slots on completion, drop or failure. Serialize queue mutation with a mutex and wake the worker with a condition variable. |
| Inference worker | Choose a frame before preprocessing, reuse input scratch space, invoke the chosen backend and postprocess before publishing. Hold no queue lock during inference. A frame already executing runs to completion in v1. |
| Results and metrics | Publish an in-process result containing frame identity and detections. Record one terminal outcome for each offered ID. Bound instrumentation with a fixed trial frame count and pre-sized records. Serialize traces after the timed run. |

At normal end of input, close admission and drain the queue. On cancellation or fatal error, account for queued IDs, let the in-flight inference finish or return an error, and join both threads. A run interrupted by backend failure is recorded separately. It is excluded from normal latency comparisons.

Phase 2 uses a bounded, reserved vector of slot handles and a pool of retained FFmpeg frame references. Then profile allocations and compare a fixed-capacity queue under identical scheduling rules if queue allocation is material. Account separately for decoder allocations, application buffers and runtime scratch space. Tesla’s library documents compile-time capacity and allocation-free container storage. The application still owns synchronization and frame lifetime. [Tesla fixed-containers](https://github.com/teslamotors/fixed-containers)

### Scheduling rules

Start with a proposed **100 ms** budget and **four waiting slots**. Phase 2 also exposes both settings for targeted smoke tests. Hold both fixed in the primary comparison and vary them in a sensitivity sweep. A frame’s deadline is its scheduled replay time plus the budget. For equal release times, FIFO and deadline-aware dispatch favor the lower frame ID. Latest-frame-first favors the higher frame ID.

| Policy | When full | When the worker is free |
| --- | --- | --- |
| Bounded FIFO | Drop the new arrival | Dispatch the oldest queued frame |
| Latest-frame-first | Evict the oldest queued frame | Dispatch the newest queued frame and drop the older frames it supersedes |
| Deadline aware | Remove expired frames first, then evict the oldest queued frame if needed | Remove frames whose remaining time is shorter than the estimated processing time, then dispatch the earliest deadline among the feasible frames |

For the first experiment, estimate processing time from a separate warm-up/calibration run on the same backend and model. Start with the calibrated p90 of preprocessing through publication with the queue bypassed. Freeze the estimate for the trial, record its value and inspect prediction errors. A conservative estimate can discard frames that would have finished on time, especially after a temporary slowdown. Latest-frame-first is the baseline that the added complexity must justify. An adaptive estimate is a follow-up if calibration drift is visible.

With a single 45 ms worker and a 30 FPS source, simplified capacity is about 22 FPS before other overhead. The actual experiment will show which outputs arrive on time and what each policy drops. A deterministic fake backend lets tests control service time and exercise this case without GPU or video timing noise.

## Benchmark protocol

1. **Calibrate.** Time source availability and steady-state batch-one service separately. Use a short warm-up and a fixed input sequence. Validate frame IDs and model outputs before collecting performance data.
2. **Compare policies.** Run below, near and above the measured baseline capacity, plus one burst and recovery scenario. Use the same predeclared arrival schedule, frame IDs, queue capacity, detector, precision and deadline within each comparison. Alternate policy order across at least three repeats and show run-to-run spread. Record decoder underruns and replay jitter. If source timing materially differs between policies, rerun the scheduler experiment with the same bounded predecoded fixture and report video replay separately.
3. **Compare backends.** Use identical workload settings and FP32 on CPU and CUDA in the same Colab session. Verify actual provider use and record any CPU-assigned operators. Report Mac CPU results in a separate group.
4. **Check the result.** Reconcile offered IDs against terminal outcomes, compare time series during overload and recovery, and report when the simple policy ties or beats deadline-aware scheduling. Report failed or interrupted trials and any missing evidence.

| Measure | Definition |
| --- | --- |
| On-time results per second | Completed by deadline from the fixed offered cohort divided by its scheduled offering interval in seconds. Frames are classified after draining. Label this as an offered-window rate. |
| On-time coverage | On-time completions divided by all scheduled opportunities. Report source misses separately from scheduler drops. Count a completed empty detection result as a valid result. |
| Frame accounting | Scheduled opportunities equal Source misses + On-time completions + Late completions + Queue or policy drops + Processing failures or cancellations. Give each opportunity one terminal outcome and record each reason. |
| End-to-end latency | Result publication time minus scheduled release time, using one monotonic clock. Report p50/p95/p99 and maximum observed for completed frames, with counts. Record release-to-admission, queue wait and worker duration separately. Track cold start independently. |
| Resource and freshness evidence | Queue high-water mark and depth over time, frame pool high-water mark, peak RSS, measured GPU memory where available, completion throughput, and gaps between on-time publications. Keep device-only timing separate and use synchronized CUDA timing when profiling. |

The report should include a stacked outcome chart over load, a queue-depth trace for the burst, and a table of on-time output rate and tail latency. For the demo, show the same replay during overload under FIFO and one alternative with frame age and outcomes visible. If FP16 or INT8 is added, evaluate detection quality on the same labeled frames, with a declared metric such as mAP and identical postprocessing. Keep that precision experiment separate from scheduling comparisons.

## Implementation checkpoints

| Checkpoint | Proposed areas | Acceptance checks |
| --- | --- | --- |
| CPU vertical slice | `CMakeLists.txt`, `src/main.cpp`, replay and detector code, model/input manifest | From a clean build, replay a short clip, produce detections and correlate each result to its frame. Reject bad model paths, unsupported shapes and malformed or unreadable input with a clear exit status. |
| Bounded runtime | Runtime frame pool, queue and worker, `tests/` | A fake-clock fixture checks policy order, expiry boundaries, burst recovery, accounting and slot reuse. Test capacity one, clean drain, cancellation, source failure and backend failure. Run supported address and thread sanitizer checks separately for ownership and synchronization. |
| Benchmark harness | `benchmarks/` configurations and analysis | Under sustained overload, queued and in-flight frames stay within the declared limits. A finite trace reconciles every ID and reports its sample population. Repeated runs expose any ranking changes across loads. |
| Colab GPU | `notebooks/` and CUDA backend configuration | Rebuild in a fresh GPU session, validate provider placement and check output parity within a declared tolerance. Run paired CPU/CUDA trials and export raw results before the session ends. |
| Portfolio release | Usage docs, benchmark report and demo | A second reader can reproduce the CPU replay and summaries from the documented inputs. Show what changes under overload and describe which claims apply to which host. |

The CPU baseline uses CMake and CTest. Set up the pinned assets and C++ dependencies using the [build instructions](README.md), then run the local checks:

```sh
cmake -S . -B build
cmake --build build
ctest --test-dir build --output-on-failure
```

### Mac and Colab execution

Develop and run the CPU tests on the Mac. Build and invoke the same native CLI on Colab for GPU benchmarks. Choose the launch method at the GPU checkpoint.

- **Colab CLI** for repeatable terminal-driven runs. Verify CLI authentication and GPU availability, then use one named Colab runtime for paired CPU and CUDA trials. Export the raw results to the Mac before stopping the runtime. [Google Colab CLI](https://github.com/googlecolab/google-colab-cli)
- **Colab MCP** for interactive notebook debugging in the signed-in browser. Check whether the local Codex client supports the server’s dynamic tool discovery. The signed-in Colab notebook is also available as a manual fallback. [Google Colab MCP](https://github.com/googlecolab/colab-mcp)

Preflight a Linux C++ ONNX Runtime distribution against the actual CUDA/cuDNN environment before depending on it. Start with standard synchronous inference. Profile before adding pinned transfers, I/O binding or explicit streams. Colab availability varies, so each cell should be rerunnable from pinned inputs and completed trials should be exported as they finish. [ONNX Runtime CUDA provider](https://onnxruntime.ai/docs/execution-providers/CUDA-ExecutionProvider.html) · [Google Colab FAQ](https://research.google.com/colaboratory/faq.html)

Record source revision, compiler, CPU/GPU, runtime, driver, provider placement, thread settings, model and video hashes, resolution, seed, warm-up and trial configuration with each export. Use source/build identifiers to tie the report to a repeatable run.

## Open-source contribution

Use **a separate sibling checkout of your fork** when you choose a task, for example `../fixed-containers/`. Keep its upstream history, build and PR branch independent. The engine can link to the public contribution and can independently pin a library revision if a queue comparison warrants it.

- Start with a small, unclaimed C++ correctness, test or documentation task in Tesla’s `fixed-containers`. Check open and recently closed PRs as well as issue comments. The handoff’s #239 lead already has a proposed patch as of the December 10, 2026 review. [Issue #239](https://github.com/teslamotors/fixed-containers/issues/239) · [PR #246](https://github.com/teslamotors/fixed-containers/pull/246) · [Issue tracker](https://github.com/teslamotors/fixed-containers/issues)
- Follow upstream build and contribution instructions. For a correctness change, bring a focused regression test and a small patch. Useful review or test coverage can also be a contribution when maintainers welcome it. Scope the engine so it can ship while upstream review is pending.
- If there is a substantive contribution, link the public PR and state its status accurately. A merged change is a stronger résumé artifact, and a public submission can still show the technical work. Describe the actual repository and change.
- Keep the alternatives from the handoff as separate leads. Zephyr fits embedded work, fleet-telemetry fits the Fleet Release Console, and dashcam fits video tooling. Check upstream ownership and licensing before committing to any of them. [Zephyr fork](https://github.com/teslamotors/zephyr) · [Fleet telemetry](https://github.com/teslamotors/fleet-telemetry) · [Dashcam](https://github.com/teslamotors/dashcam)

## Portfolio positioning

Keep Catalog on the résumé until the engine has reproducible results. Keep the Fleet Release Console as a separate project about release validation and recovery. Present this project as **Real-Time Edge Perception Runtime** and describe measured on-time output, tail latency and memory on the actual test setup. Only add quantified bullets after collecting the evidence.
