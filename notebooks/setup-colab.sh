#!/usr/bin/env bash
# Run from the project root on an Ubuntu Colab T4 runtime.
set -euo pipefail

if [[ "$(uname -sm)" != "Linux x86_64" ]]; then
  echo "This setup uses the Linux x86-64 ONNX Runtime C++ release." >&2
  exit 1
fi
nvidia-smi --query-gpu=name,driver_version,memory.total --format=csv,noheader

mkdir -p .local/assets .local/deps
fetch() {
  local url=$1 target=$2 digest=$3
  if [[ ! -f "$target" ]]; then
    curl -fsSL --retry 2 -A 'DeadlineAwarePerception/1.0 (benchmark fixture)' "$url" -o "$target.part"
    printf '%s  %s\n' "$digest" "$target.part" | sha256sum -c -
    mv "$target.part" "$target"
  else
    printf '%s  %s\n' "$digest" "$target" | sha256sum -c -
  fi
}

fetch https://media.githubusercontent.com/media/opencv/opencv_zoo/48b10fa505aeb51fbd127fc60a5c660040e823b7/models/object_detection_nanodet/object_detection_nanodet_2022nov.onnx \
  .local/assets/nanodet.onnx 4b82da9944b88577175ee23a459dce2e26e6e4be573def65b1055dc2d9720186
fetch https://upload.wikimedia.org/wikipedia/commons/a/a3/Video_Codec_Test_rush_hour_1080p25.y4m.webm \
  .local/assets/rush-hour.webm bb587147edb58630b0025b1e86cc2bdfe85fc7caf1f2c8f179e4226749963e76
fetch https://github.com/microsoft/onnxruntime/releases/download/v1.23.2/onnxruntime-linux-x64-gpu-1.23.2.tgz \
  .local/deps/ort-linux.tgz 2083e361072a79ce16a90dcd5f5cb3ab92574a82a3ce0ac01e5cfa3158176f53
tar -xzf .local/deps/ort-linux.tgz -C .local/deps
ort="$PWD/.local/deps/onnxruntime-linux-x64-gpu-1.23.2"

if ! dpkg -s libavformat-dev libavcodec-dev libavutil-dev libswscale-dev >/dev/null 2>&1; then
  apt-get update -qq
  apt-get install -y -qq libavformat-dev libavcodec-dev libavutil-dev libswscale-dev
fi

provider="$ort/lib/libonnxruntime_providers_cuda.so"
if ldd "$provider" | grep -q 'not found'; then
  # Colab's host toolkit can be newer than this CUDA 12 release. Install
  # matching user-space libraries in the workspace without changing the VM driver.
  python3 -m pip install --quiet --target .local/deps/cuda12 \
    'nvidia-cuda-runtime-cu12>=12.8,<13' 'nvidia-cublas-cu12>=12.8,<13' \
    'nvidia-cudnn-cu12>=9.8,<10' 'nvidia-cufft-cu12>=11,<12' \
    'nvidia-curand-cu12>=10,<11'
fi

libpath="$ort/lib"
if [[ -d .local/deps/cuda12/nvidia ]]; then
  while IFS= read -r directory; do
    libpath="$libpath:$directory"
  done < <(find "$PWD/.local/deps/cuda12/nvidia" -type d -name lib | sort)
fi
export LD_LIBRARY_PATH="$libpath${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
printf 'export LD_LIBRARY_PATH=%q\n' "$LD_LIBRARY_PATH" > .local/colab-env.sh
ldd "$provider" > .local/colab-provider-libraries.txt
if grep -F 'not found' .local/colab-provider-libraries.txt; then
  echo "ONNX Runtime CUDA provider dependencies are unresolved." >&2
  exit 1
fi

cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DONNXRUNTIME_ROOT="$ort"
cmake --build build -j2
ctest --test-dir build --output-on-failure
