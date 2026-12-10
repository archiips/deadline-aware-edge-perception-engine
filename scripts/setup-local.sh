#!/usr/bin/env bash
# Build the local CPU runner on Apple Silicon or Ubuntu ARM64.
set -euo pipefail
cd "$(dirname "$0")/.."

ffmpeg_args=()
case "$(uname -sm)" in
  "Darwin arm64")
    if ! command -v brew >/dev/null || ! command -v cmake >/dev/null ||
       ! test -f "$(brew --prefix ffmpeg)/include/libavformat/avformat.h"; then
      echo "Install the build prerequisites with Homebrew: brew install cmake ffmpeg" >&2
      exit 1
    fi
    platform=osx-arm64
    archive=.local/deps/ort.tgz
    checksum=b4d513ab2b26f088c66891dbbc1408166708773d7cc4163de7bdca0e9bbb7856
    verify=(shasum -a 256 -c -)
    ffmpeg_args=(-DFFMPEG_ROOT="$(brew --prefix ffmpeg)")
    ;;
  "Linux aarch64")
    platform=linux-aarch64
    archive=.local/deps/ort-linux-aarch64.tgz
    checksum=7c63c73560ed76b1fac6cff8204ffe34fe180e70d6582b5332ec094810241e5c
    verify=(sha256sum -c -)
    ;;
  *)
    echo "Automatic setup supports Apple Silicon and Ubuntu ARM64. See docs/setup.md." >&2
    exit 1
    ;;
esac

distribution="onnxruntime-$platform-1.23.2"
runtime=".local/deps/$distribution"
mkdir -p .local/deps
if [[ ! -f "$archive" ]]; then
  curl -fsSL --retry 2 "https://github.com/microsoft/onnxruntime/releases/download/v1.23.2/$distribution.tgz" -o "$archive.part"
  mv "$archive.part" "$archive"
fi
printf '%s  %s\n' "$checksum" "$archive" | "${verify[@]}"
if [[ ! -f "$runtime/include/onnxruntime_cxx_api.h" ]]; then
  tar -xzf "$archive" -C .local/deps
fi
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release \
  -DONNXRUNTIME_ROOT="$PWD/$runtime" "${ffmpeg_args[@]}"
cmake --build build
