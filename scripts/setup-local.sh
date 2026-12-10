#!/usr/bin/env bash
# Build the local CPU runner on Apple Silicon.
set -euo pipefail
cd "$(dirname "$0")/.."

if [[ "$(uname -sm)" != "Darwin arm64" ]]; then
  echo "Automatic setup is available on Apple Silicon. See docs/setup.md." >&2
  exit 1
fi
if ! command -v brew >/dev/null || ! command -v cmake >/dev/null ||
   ! test -f "$(brew --prefix ffmpeg)/include/libavformat/avformat.h"; then
  echo "Install the build prerequisites with Homebrew: brew install cmake ffmpeg" >&2
  exit 1
fi

archive=.local/deps/ort.tgz
runtime=.local/deps/onnxruntime-osx-arm64-1.23.2
mkdir -p .local/deps
if [[ ! -f "$archive" ]]; then
  curl -fsSL --retry 2 https://github.com/microsoft/onnxruntime/releases/download/v1.23.2/onnxruntime-osx-arm64-1.23.2.tgz -o "$archive.part"
  mv "$archive.part" "$archive"
fi
printf '%s  %s\n' b4d513ab2b26f088c66891dbbc1408166708773d7cc4163de7bdca0e9bbb7856 "$archive" | shasum -a 256 -c -
if [[ ! -f "$runtime/include/onnxruntime_cxx_api.h" ]]; then
  tar -xzf "$archive" -C .local/deps
fi
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release \
  -DONNXRUNTIME_ROOT="$PWD/$runtime" -DFFMPEG_ROOT="$(brew --prefix ffmpeg)"
cmake --build build
