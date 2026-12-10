#include "nanodet.hpp"

#include <algorithm>
#include <cmath>
#include <functional>
#include <iostream>
#include <stdexcept>

namespace {
constexpr std::array strides{8, 16, 32};
constexpr int classes = 80;
constexpr int bins = 8;
constexpr float confidence_threshold = 0.35F;
constexpr float iou_threshold = 0.60F;

struct OutputLevel {
    const float* scores{};
    const float* boxes{};
};

float expected_distance(const float* logits) {
    const float peak = *std::max_element(logits, logits + bins);
    float total = 0;
    float weighted = 0;
    for (int bin = 0; bin < bins; ++bin) {
        const float weight = std::exp(logits[bin] - peak);
        total += weight;
        weighted += weight * bin;
    }
    return weighted / total;
}

float overlap(const Detection& a, const Detection& b) {
    const float width = std::max(0.0F, std::min(a.x2, b.x2) - std::max(a.x1, b.x1));
    const float height = std::max(0.0F, std::min(a.y2, b.y2) - std::max(a.y1, b.y1));
    const float intersection = width * height;
    return intersection / ((a.x2 - a.x1) * (a.y2 - a.y1) +
                           (b.x2 - b.x1) * (b.y2 - b.y1) - intersection);
}
}

NanoDet::NanoDet(const char* model, const InferenceOptions& inference)
    : profiling_(!inference.profile_prefix.empty()), image_(input_size * input_size * 3), input_(input_size * input_size * 3) {
    Ort::SessionOptions options;
    options.SetIntraOpNumThreads(1);
    if (inference.backend == InferenceBackend::cuda) {
        if (!std::ranges::any_of(Ort::GetAvailableProviders(), [](const auto& provider) {
                return provider == "CUDAExecutionProvider";
            })) {
            throw std::runtime_error("CUDAExecutionProvider is unavailable in this ONNX Runtime build");
        }
        Ort::CUDAProviderOptions cuda;
        cuda.Update({{"device_id", "0"}, {"use_tf32", "0"}});
        options.AppendExecutionProvider_CUDA_V2(*cuda);
    }
    if (profiling_) {
        options.EnableProfiling(inference.profile_prefix.c_str());
    }
    session_ = Ort::Session(env_, model, options);
    if (session_.GetInputCount() != 1 || session_.GetOutputCount() != 2 * strides.size()) {
        throw std::runtime_error("Expected one NanoDet input and six outputs");
    }
    const auto info = session_.GetInputTypeInfo(0);
    const auto tensor = info.GetTensorTypeAndShapeInfo();
    if (tensor.GetElementType() != ONNX_TENSOR_ELEMENT_DATA_TYPE_FLOAT ||
        tensor.GetShape() != std::vector<std::int64_t>{1, 3, input_size, input_size}) {
        throw std::runtime_error("Expected a NanoDet float32 input shaped [1,3,416,416]");
    }

    input_name_ = session_.GetInputNameAllocated(0, allocator_).get();
    for (std::size_t index = 0; index < session_.GetOutputCount(); ++index) {
        output_names_.push_back(session_.GetOutputNameAllocated(index, allocator_));
        output_name_views_.push_back(output_names_.back().get());
    }
}

void NanoDet::finish_profiling() {
    if (profiling_) {
        const auto file = session_.EndProfilingAllocated(allocator_);
        std::cerr << "ort_profile=" << file.get() << '\n';
        profiling_ = false;
    }
}

NanoDet::Letterbox NanoDet::prepare(const AVFrame& frame) {
    if (frame.width <= 0 || frame.height <= 0) {
        throw std::runtime_error("Invalid decoded frame size");
    }
    const double scale = static_cast<double>(input_size) / std::max(frame.width, frame.height);
    const int width = std::clamp(static_cast<int>(frame.width * scale), 1, input_size);
    const int height = std::clamp(static_cast<int>(frame.height * scale), 1, input_size);
    const Letterbox box{width, height, (input_size - width) / 2, (input_size - height) / 2};
    scaler_.reset(sws_getCachedContext(scaler_.release(), frame.width, frame.height,
                                      static_cast<AVPixelFormat>(frame.format), width, height,
                                      AV_PIX_FMT_RGB24, SWS_AREA, nullptr, nullptr, nullptr));
    if (!scaler_) {
        throw std::runtime_error("Cannot initialize video frame scaler");
    }
    // FFmpeg may use SIMD reads/writes at row boundaries. Resize into FFmpeg's
    // aligned output frame, then copy just the active pixels into the letterbox.
    auto free_frame = [](AVFrame* value) { av_frame_free(&value); };
    std::unique_ptr<AVFrame, decltype(free_frame)> resized(av_frame_alloc(), free_frame);
    if (!resized) {
        throw std::bad_alloc();
    }
    resized->format = AV_PIX_FMT_RGB24;
    resized->width = width;
    resized->height = height;
    if (av_frame_get_buffer(resized.get(), 32) < 0 ||
        sws_scale(scaler_.get(), frame.data, frame.linesize, 0, frame.height,
                  resized->data, resized->linesize) != height) {
        throw std::runtime_error("Cannot resize video frame");
    }

    std::ranges::fill(image_, 0);
    for (int y = 0; y < height; ++y) {
        const auto* row = resized->data[0] + y * resized->linesize[0];
        auto* target = image_.data() + ((y + box.top) * input_size + box.left) * 3;
        std::copy_n(row, width * 3, target);
    }
    constexpr std::array mean{103.53F, 116.28F, 123.675F};
    constexpr std::array standard_deviation{57.375F, 57.12F, 58.395F};
    constexpr int pixels = input_size * input_size;
    for (int channel = 0; channel < 3; ++channel) {
        for (int pixel = 0; pixel < pixels; ++pixel) {
            input_[channel * pixels + pixel] =
                (image_[3 * pixel + channel] - mean[channel]) / standard_deviation[channel];
        }
    }
    return box;
}

std::vector<Detection> NanoDet::detect(const AVFrame& frame) {
    const auto box = prepare(frame);
    constexpr std::array<std::int64_t, 4> shape{1, 3, input_size, input_size};
    const auto memory = Ort::MemoryInfo::CreateCpu(OrtArenaAllocator, OrtMemTypeDefault);
    auto tensor = Ort::Value::CreateTensor<float>(memory, input_.data(), input_.size(),
                                                  shape.data(), shape.size());
    const char* input_name = input_name_.c_str();
    auto outputs = session_.Run(Ort::RunOptions{nullptr}, &input_name, &tensor, 1,
                                output_name_views_.data(), output_name_views_.size());
    return decode(outputs, box, frame);
}

std::vector<Detection> NanoDet::decode(const std::vector<Ort::Value>& outputs,
                                       const Letterbox& box, const AVFrame& frame) const {
    std::array<OutputLevel, strides.size()> levels{};
    for (const auto& output : outputs) {
        const auto info = output.GetTensorTypeAndShapeInfo();
        const auto shape = info.GetShape();
        if (info.GetElementType() != ONNX_TENSOR_ELEMENT_DATA_TYPE_FLOAT ||
            (shape.size() != 2 && (shape.size() != 3 || shape.front() != 1))) {
            throw std::runtime_error("Unexpected NanoDet output tensor shape or type");
        }
        const auto channels = shape.back();
        const auto rows = shape[shape.size() - 2];
        auto stride = std::ranges::find_if(strides, [rows](int current) {
            const int grid = input_size / current;
            return rows == grid * grid;
        });
        if (stride == strides.end() || (channels != classes && channels != 4 * bins)) {
            throw std::runtime_error("Unexpected NanoDet output grid or channel count");
        }
        auto& level = levels[static_cast<std::size_t>(stride - strides.begin())];
        auto& values = channels == classes ? level.scores : level.boxes;
        if (values) {
            throw std::runtime_error("Duplicate NanoDet output tensor");
        }
        values = output.GetTensorData<float>();
    }

    const auto source_x = [&](float x) {
        return std::clamp((x - box.left) * frame.width / box.width, 0.0F, static_cast<float>(frame.width));
    };
    const auto source_y = [&](float y) {
        return std::clamp((y - box.top) * frame.height / box.height, 0.0F, static_cast<float>(frame.height));
    };
    std::vector<Detection> candidates;
    for (std::size_t index = 0; index < strides.size(); ++index) {
        const auto [scores, boxes] = levels[index];
        if (!scores || !boxes) {
            throw std::runtime_error("Missing NanoDet output tensor");
        }
        const int stride = strides[index];
        const int grid = input_size / stride;
        for (int point = 0; point < grid * grid; ++point) {
            const float* scores_at_point = scores + point * classes;
            const float* best = std::max_element(scores_at_point, scores_at_point + classes);
            if (!std::isfinite(*best) || *best <= confidence_threshold || *best > 1) {
                continue;
            }
            const float* distances = boxes + point * 4 * bins;
            const float x = (point % grid) * stride + 0.5F * (stride - 1);
            const float y = (point / grid) * stride + 0.5F * (stride - 1);
            const Detection candidate{
                static_cast<int>(best - scores_at_point), *best,
                source_x(x - expected_distance(distances) * stride),
                source_y(y - expected_distance(distances + bins) * stride),
                source_x(x + expected_distance(distances + 2 * bins) * stride),
                source_y(y + expected_distance(distances + 3 * bins) * stride),
            };
            if (candidate.x1 < candidate.x2 && candidate.y1 < candidate.y2) {
                candidates.push_back(candidate);
            }
        }
    }

    std::ranges::stable_sort(candidates, std::greater{}, &Detection::confidence);
    std::vector<Detection> detections;
    for (const auto& candidate : candidates) {
        if (std::ranges::none_of(detections, [&](const auto& selected) {
                return overlap(candidate, selected) > iou_threshold;
            })) {
            detections.push_back(candidate);
        }
    }
    return detections;
}
