# Local video workflow plan

The Deadline-Aware Edge Perception Engine remains a C++ vision runtime. The local workflow makes it useful to a robotics student or developer evaluating recorded camera footage on their own hardware. The public demo and existing research benchmark remain available.

## Phase A · One clip, one local report

- Add a single command taking a local video path, FPS and a deadline. Provide optional queue capacity, frame limit and output directory. Use the shipped NanoDet configuration, cache its checksum-verified weights, and calibrate the deadline estimate once against the supplied clip.
- Run FIFO, latest-frame-first and deadline-aware sequentially against the same frame cohort. Save one raw CSV and log per policy. Produce a self-contained HTML report and machine-readable JSON. Give source misses their own category.
- Reuse the native replay CLI and the existing reducer. The first supported setup is CPU on Apple Silicon. Keep CUDA, live inputs and custom detector formats outside this milestone.
- Verify a fresh setup, an MP4 with a filename containing spaces, EOF before the configured limit, a bad input, frame accounting and report rendering. Existing native and benchmark entry points retain their behavior.

**Design review.** A web upload service would add deployment and privacy costs. A native CLI rewrite would duplicate the existing report validation. A thin local command keeps video on the user's machine. Each policy runs once, so the report supports exploration and does not establish a portable ranking. Short clips share their actual cohort and never inflate denominators with nonexistent frames. Treat unsuccessful or mismatched traces as incomplete and keep the diagnostic logs.

## Phase B · First outside user

Have another person install and run the workflow on their own clip. Record setup friction and whether they can explain a choice using the report. Improve the most common blockers, add a supported second CPU platform after testing it, and decide if packaging is worth maintaining.

## Phase C · Operational feedback

If people need more evidence, add opt-in repeated trials and workload presets. Evaluate a changing service estimate against the existing policies before adding an adaptive scheduler. Add a custom ONNX adapter only for model families that can be tested end to end.

## Résumé direction

**Deadline-Aware Edge Perception Engine · C++20, ONNX Runtime, CUDA, FFmpeg.** Lead with the bounded multithreaded runtime and scheduling under overload. Use the paired Colab result as evidence and the local video workflow as evidence someone else can use the engine. Keep benchmark and deadline claims scoped to the measured capture.
