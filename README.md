# Deadline-Aware Edge Perception Engine

The Mac CPU baseline decodes local video with FFmpeg and runs NanoDet inference with ONNX Runtime. It emits CSV with zero-based frame IDs, bounding boxes in source pixels, class IDs, confidence and stage timings. See the [project design](PROJECT_DETAILS.md) and [phased implementation plan](PROJECT_PLAN.md).

## Build and run on Apple Silicon

Use CMake 3.24 or newer, a C++20 compiler, Homebrew FFmpeg development libraries, and Python 3 for CTest. Install missing Homebrew packages with `brew install cmake ffmpeg`.

From the project root, download the pinned dependencies and verify the checksums before extracting the runtime.

```sh
mkdir -p .local/assets .local/deps
curl -fL https://github.com/microsoft/onnxruntime/releases/download/v1.23.2/onnxruntime-osx-arm64-1.23.2.tgz \
  -o .local/deps/ort.tgz
curl -fL https://media.githubusercontent.com/media/opencv/opencv_zoo/48b10fa505aeb51fbd127fc60a5c660040e823b7/models/object_detection_nanodet/object_detection_nanodet_2022nov.onnx \
  -o .local/assets/nanodet.onnx
curl -fL -A 'DeadlineAwarePerception/1.0 (local research sample)' \
  https://upload.wikimedia.org/wikipedia/commons/a/a3/Video_Codec_Test_rush_hour_1080p25.y4m.webm \
  -o .local/assets/rush-hour.webm
shasum -a 256 -c <<'CHECKSUMS' && tar -xzf .local/deps/ort.tgz -C .local/deps
b4d513ab2b26f088c66891dbbc1408166708773d7cc4163de7bdca0e9bbb7856  .local/deps/ort.tgz
4b82da9944b88577175ee23a459dce2e26e6e4be573def65b1055dc2d9720186  .local/assets/nanodet.onnx
bb587147edb58630b0025b1e86cc2bdfe85fc7caf1f2c8f179e4226749963e76  .local/assets/rush-hour.webm
CHECKSUMS
```

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release \
  -DONNXRUNTIME_ROOT="$PWD/.local/deps/onnxruntime-osx-arm64-1.23.2" \
  -DFFMPEG_ROOT="$(brew --prefix ffmpeg)"
cmake --build build
ctest --test-dir build --output-on-failure
build/edge_perception .local/assets/nanodet.onnx .local/assets/rush-hour.webm 12 > build/cpu-sample.csv
```

Omit the last argument to process the full video. Each decoded frame emits one `frame` row even when it produces zero detections. Associated `detection` rows share its ID. Class IDs use the model’s zero-based COCO ordering. Decode time covers reading through decoded frame retrieval. Processing includes letterboxing, normalization, CPU inference and postprocessing. Total covers both stages and excludes CSV writing and model startup. The first frame includes cold inference effects. This serial replay runs as fast as it can.

## Asset provenance

- **Detector.** OpenCV Zoo NanoDet November 2022 FP32 export, pinned to Zoo commit `48b10fa505aeb51fbd127fc60a5c660040e823b7`. The model directory is Apache-2.0. Input is 416 × 416, batch one, RGB letterbox with planar normalization. Six output tensors pair class scores and box distributions at strides 8, 16 and 32. The baseline uses confidence 0.35 and class-agnostic NMS at IoU 0.60. Preprocessing and decoding follow the Zoo C++ demo, with FFmpeg resizing and source-space suppression. [Model documentation and license](https://github.com/opencv/opencv_zoo/tree/48b10fa505aeb51fbd127fc60a5c660040e823b7/models/object_detection_nanodet)
- **Clip.** *Video Codec Test rush hour 1080p25* by Taurus Media Technik. The Commons source is CC0 1.0, with 500 frames at 1920 × 1080 and 25 FPS. Its fixed-camera traffic provides a repeatable scene for functional testing and replay experiments. [Source and reuse terms](https://commons.wikimedia.org/wiki/File:Video_Codec_Test_rush_hour_1080p25.y4m.webm)
- **Runtime.** ONNX Runtime 1.23.2 official macOS arm64 C++ distribution. The executable uses the CPU provider with one intra-op thread. [Release](https://github.com/microsoft/onnxruntime/releases/tag/v1.23.2)

## Paced replay pilot

```sh
build/edge_perception --paced fifo .local/assets/nanodet.onnx .local/assets/rush-hour.webm 120 60 2 70 25 > build/fifo.csv
```

Replace `fifo` with `latest` or `deadline` to repeat the run. The trailing arguments are replay FPS, maximum frames, queue capacity, deadline in milliseconds, and service estimate in milliseconds. The optional settings default to four waiting slots, a 100 ms deadline, and a fixed 25 ms estimate. FPS sets the target arrival schedule regardless of the clip's media FPS. The serial mode above still emits individual boxes. Paced mode reports one terminal row per source frame or decode failure and the detection count for each completed frame.

The paced CSV contains release, deadline, admission, dispatch and terminal timestamps in milliseconds relative to the first target release. Missing timestamps mean the frame did not reach that stage. Queue and slot peaks are written to stderr. Normal EOF drains admitted frames. Interrupted runs can return a partial trace and an error. The output supports outcome accounting and pilot checks. Phase 3 adds calibrated workloads, repetition, and a benchmark report.

See the [Phase 2 pilot spec and review](docs/phase-2-pilot.md).
