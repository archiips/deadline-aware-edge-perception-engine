# Deadline-Aware Edge Perception Engine · Project report

[Source and quickstart](../README.md) · [Architecture](../PROJECT_DETAILS.md#architecture) · [Interactive replay](https://deadline-aware-perception-replay.vercel.app/)

## What shipped

A developer can supply a recorded video, choose an arrival rate, a frame deadline and a queue capacity, and run three scheduling policies through the same FP32 NanoDet detector. The command produces a local HTML report, JSON summary, per-frame CSV traces and logs. A second command runs the comparison remotely over SSH and retrieves the same artifacts. The published replay lets a reader play, scrub and inspect individual frames from the measured FIFO and deadline-aware overload runs.

## Engineering work

- Built a C++20 pipeline that decodes video with FFmpeg and runs batch-one inference with ONNX Runtime. An absolute replay schedule determines frame releases and deadlines. A bounded queue and retained frame slots limit buffered work. A single worker reuses input buffers.
- Implemented bounded FIFO, latest-frame-first and deadline-aware dispatch. Latest-frame-first drops stale queued frames. Deadline-aware scheduling calibrates a service-time estimate and skips frames with insufficient remaining time. In-flight inference runs to completion.
- Recorded one terminal outcome per offered frame, including source misses, late completions and scheduler drops. The benchmark rotates policy order and validates frame accounting before reducing traces.
- Added Python commands for local and SSH execution. Remote execution uses standard OpenSSH tools and a unique run directory. A separate benchmark path supports CPU and CUDA in the same executable.

## Measured results

### Scheduler behavior on Apple M3 CPU

The benchmark used one recorded traffic clip, six workload configurations, three policies and three repeats per configuration. All **4,536 offered frames across 54 trials** reconciled, including **11 source misses**. Standard trials used a 70 ms deadline and four waiting slots.

| Offered workload | FIFO | Latest-frame-first | Deadline-aware |
| --- | ---: | ---: | ---: |
| 33 FPS, below capacity | 33.0 | 33.0 | 33.0 |
| 56 FPS, near capacity | 56.0 | 55.3 | 56.0 |
| 92 FPS, overload | 7.7 | 55.9 | 58.0 |
| 33 → 92 → 33 FPS, burst | 28.7 | 37.9 | 38.5 |
| 92 FPS, 45 ms deadline | 4.4 | 55.9 | 55.9 |
| 92 FPS, one waiting slot | 55.9 | 55.9 | 55.9 |

Values are **median on-time results per second** across three trials. The rate uses the scheduled offering window and excludes drain time. In standard overload, deadline-aware scheduling delivered **about 7.5×** FIFO's on-time rate. Latest-frame-first was close at **55.9 versus 58.0** and had lower completed-frame p99 latency, **31.4 ms versus 66.8 ms**. All three tied with one waiting slot. The choice of policy depends on whether the workload prioritizes timely result rate or freshness among completed results.

[Benchmark methods, trial ranges and raw capture](benchmarks/mac-cpu.md)

### CPU versus CUDA on the same Colab T4 VM

| Serial measurement | CPU | CUDA | Speedup |
| --- | ---: | ---: | ---: |
| Median per-frame processing | 40.71 ms | 8.17 ms | 4.98× |
| Median decode plus processing | 48.77 ms | 16.01 ms | 3.05× |

Both providers used the same binary, ONNX Runtime version, FP32 model and frame sequence. Each value is the median of three per-run medians, with 72 measured frames per run after warm-up. Processing includes preprocessing, synchronous inference and postprocessing. The output parity check matched all **50 detections** by frame and class, with minimum matched box IoU of **0.999995**. Across the paced CUDA runs at 21 and 33 FPS, all **1,080 offered frames** met the 70 ms deadline. Those arrival rates were chosen around the CPU service rate.

[Paired benchmark, provider profiles and raw capture](benchmarks/colab-t4.md)

## Release verification

| Workflow | Evidence |
| --- | --- |
| Apple Silicon local video | Built from a clean clone, downloaded the verified model on first use, and generated all three policy reports from a separate MP4. |
| Ubuntu 24.04 ARM64 over SSH | Built in a fresh Linux ARM64 container, uploaded a clip with SCP, ran all policies remotely, and retrieved the HTML, JSON, traces and logs. At 60 FPS and 40 ms, deadline-aware completed 14 of 30 frames on time. FIFO and latest each completed 1 of 30 on time. All 90 offered outcomes reconciled. This was a single functional smoke run. |
| Automated tests | The asset-enabled local CTest suite covers arrival timing, all three schedulers, frame accounting, cancellation and failure paths, reducer validation, backend selection and the local report workflow. 23 checks passed. |
| Public demo | The interactive replay and 17-second video show two measured Mac runs offering 84 frames each at 92 FPS with a 70 ms deadline and four waiting slots. |

The Mac and Colab captures establish results for their recorded workloads. **Physical Raspberry Pi 5 performance and live camera capture are future work.** The next hardware check is a light-load and overload replay on the Pi over SSH, followed by a separate live-input milestone.

## Résumé bullets

Pick two or three that fit the role.

- **Systems engineering** — Built a C++20 edge-perception runtime with FFmpeg and ONNX Runtime, implementing three bounded frame schedulers and reconciling 4,536 frame outcomes across 54 benchmark trials.
- **Scheduling and performance** — Delivered 58.0 versus 7.7 on-time frame results per second with deadline-aware scheduling versus FIFO at 92 FPS offered load and a 70 ms deadline on Apple M3.
- **ML infrastructure** — Benchmarked CPU and CUDA on the same Colab T4 VM and measured a 4.98× speedup in median per-frame processing (40.71 → 8.17 ms), with all 50 sampled detections matched by frame and class.
- **Usability and deployment** — Shipped a CLI that compares three schedulers on user-supplied video and generates per-frame reports, plus an SSH workflow verified end to end on Ubuntu ARM64.
