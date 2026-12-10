# Phase 2 pilot

## Spec

Preserve the existing serial CLI and CSV format. Add a paced mode with one producer, one worker, a finite offer limit, and a preallocated table of frame outcomes. An offer uses its absolute monotonic release time. Decode can run one frame ahead. A decoded frame that arrives at or beyond its next scheduled release is recorded as a source miss. Normal EOF ends the source cohort without inventing frame IDs.

Use one mutex for queue, slot and outcome transitions. Preallocate capacity plus two slot handles for the queue, staging and inference. Slots hold reference-counted decoded frames and release their payload on retirement. Decoder buffer allocation remains outside this bound. Invoke decode and inference outside the mutex. Keep completed detections in process through the end of postprocessing and record the count. Keep the original serial mode for exporting boxes.

FIFO drops incoming frames at capacity. Latest-frame-first evicts the oldest at capacity and supersedes the remaining older entries when it dispatches. Deadline-aware removes expired entries at admission, then evicts the oldest if still full. On dispatch it prunes unserviceable entries and takes the oldest feasible deadline. All frames in a trial have one deadline budget, giving release order and deadline order the same ordering. Completion at the deadline counts on time. A fixed service estimate is supplied by configuration for this pilot.

Normal EOF drains. Cancellation or an error stops admission, records queued frames as cancelled, and lets in-flight inference return or fail. A source error receives an ID at the failed decode attempt. A frame staged during cancellation is counted if it was decoded. Return the trace and the first error so the CLI can publish a partial run and exit unsuccessfully.

## Build checkpoints

1. Add clock-controlled policy tests and a bounded state component. Pass overflow, tie, expiry, feasibility, completion, drain and cancellation scenarios.
2. Add the two-thread replay driver and FFmpeg/ONNX adaptation. Verify error propagation, ownership and cleanup with injected source and backend failures. Keep the scheduler independent of dependency-specific frame types.
3. Register real-clip integration checks and run the previous CPU suite, new tests, and separate supported sanitizer builds. Review the diff and independently reconcile the trace.

## Review revisions before implementation

Use explicit supplied timestamps for deterministic policy checks. Host scheduling jitter belongs in the real replay smoke test. Avoid requiring a specific policy ranking from an OS-timed run. Record outcome reason and enough phase timestamps to independently recompute each completed deadline classification. Preferring a single synchronized state machine leaves lock-free queues and dynamic estimates for experiments justified by later measurements. A finite frame limit also bounds trace storage and prevents a long clip from growing memory without limit.

## Review and results

- The first threaded source-miss fixture used a delay shorter than the initial predecode lead plus one offer window. It failed as expected for that timing. The corrected fixture crosses the actual source-miss boundary and passes under both sanitizers.
- The deterministic tests cover overflow under all policies, equal-release ordering for latest-first, completion and feasibility boundaries, expiry, failure, and slot retirement. A scripted comparison demonstrates that a conservative estimate can discard a frame FIFO would complete on time.
- The threaded tests check drain, source misses, injected source and backend errors, and cancellation with ownership tracked independently of the scheduler. The real replay test independently recomputes on-time classifications from timestamps, rejects duplicate or missing frame IDs, and checks capacity bounds.
- The existing serial CLI cases still pass. ASan/UBSan and TSan covered the scheduler and replay core with fake source/backend callbacks. The real FFmpeg/ONNX replay was tested in the regular build.

### Recorded overload smoke test

Each policy offered 60 frames at 120 FPS using two waiting slots, a 70 ms deadline and a 25 ms estimate on the same Mac. Each reached queue peak 2 and slot peak 4.

| Policy | On time | Late | Source misses | Policy drops |
| --- | ---: | ---: | ---: | --- |
| FIFO | 28 | 0 | 0 | 32 full-queue rejects |
| Latest-frame-first | 28 | 0 | 0 | 6 evictions, 26 supersessions |
| Deadline-aware | 27 | 0 | 0 | 33 evictions |

This run exercised real overload and accounting. Deadline-aware feasibility and expiry were exercised in the deterministic tests. The single run does not establish a policy ranking. The release benchmark will calibrate the estimate and repeat across loads and deadlines.

### Evidence and commands

- `cmake --build build` and `ctest --test-dir build --output-on-failure` passed all 18 cases.
- Separate builds used `-fsanitize=address,undefined -fno-omit-frame-pointer` and `-fsanitize=thread -fno-omit-frame-pointer`. In each, CTest with `-R '^(scheduler|replay)_'` passed all eight selected cases.
- The workspace has no Git metadata. The unified diff was generated against a snapshot taken before editing. The diff, test logs, and copies of the three CSVs are in `build/phase2-evidence/`.
