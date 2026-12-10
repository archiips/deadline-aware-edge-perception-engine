#pragma once

#include <onnxruntime_cxx_api.h>

extern "C" {
#include <libavutil/frame.h>
#include <libswscale/swscale.h>
}

#include <array>
#include <cstdint>
#include <memory>
#include <string>
#include <vector>

struct Detection {
    int class_id;
    float confidence;
    float x1;
    float y1;
    float x2;
    float y2;
};

enum class InferenceBackend { cpu, cuda };

struct InferenceOptions {
    InferenceBackend backend = InferenceBackend::cpu;
    std::string profile_prefix;
};

class NanoDet {
public:
    explicit NanoDet(const char* model, const InferenceOptions& inference = {});
    void finish_profiling();
    std::vector<Detection> detect(const AVFrame& frame);

private:
    static constexpr int input_size = 416;
    struct Letterbox {
        int width;
        int height;
        int left;
        int top;
    };

    Letterbox prepare(const AVFrame& frame);
    std::vector<Detection> decode(const std::vector<Ort::Value>& outputs,
                                  const Letterbox& box, const AVFrame& frame) const;

    struct FreeScaler {
        void operator()(SwsContext* value) const { sws_freeContext(value); }
    };

    bool profiling_ = false;
    Ort::Env env_{ORT_LOGGING_LEVEL_ERROR, "edge_perception"};
    Ort::Session session_{nullptr};
    Ort::AllocatorWithDefaultOptions allocator_;
    std::string input_name_;
    std::vector<Ort::AllocatedStringPtr> output_names_;
    std::vector<const char*> output_name_views_;
    std::unique_ptr<SwsContext, FreeScaler> scaler_;
    std::vector<std::uint8_t> image_;
    std::vector<float> input_;
};
