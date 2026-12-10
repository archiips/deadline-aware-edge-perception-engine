#include "nanodet.hpp"
#include "paced.hpp"
#include "video.hpp"

#include <charconv>
#include <chrono>
#include <iostream>
#include <limits>
#include <stdexcept>
#include <string_view>

namespace {
using Clock = std::chrono::steady_clock;

void usage(std::ostream& out) {
    out << "Options before the command: [--backend cpu|cuda] [--ort-profile PREFIX]\n"
        << "Usage: edge_perception MODEL.onnx VIDEO [MAX_FRAMES]\n"
        << "       edge_perception --paced POLICY MODEL.onnx VIDEO FPS MAX_FRAMES"
        << " [CAPACITY [DEADLINE_MS [ESTIMATE_MS]]] [--warmup N] [--burst START COUNT FPS]\n";
}

std::size_t frame_limit(std::string_view value) {
    std::size_t limit{};
    const auto [end, ec] = std::from_chars(value.data(), value.data() + value.size(), limit);
    if (ec != std::errc{} || end != value.data() + value.size() || limit == 0) {
        throw std::runtime_error("MAX_FRAMES must be a positive integer");
    }
    return limit;
}
}

int main(int argc, char** argv) {
    if (argc == 2 && std::string_view(argv[1]) == "--help") {
        usage(std::cout);
        return 0;
    }
    try {
        std::cout.exceptions(std::ios::badbit | std::ios::failbit);
        InferenceOptions inference;
        bool backend_set = false;
        int index = 1;
        while (index < argc && std::string_view(argv[index]) != "--paced" &&
               std::string_view(argv[index]).starts_with("--")) {
            const std::string_view option = argv[index++];
            if (index == argc) {
                throw std::invalid_argument("Missing value for " + std::string(option));
            }
            const std::string_view value = argv[index++];
            if (option == "--backend" && !backend_set) {
                if (value != "cpu" && value != "cuda") {
                    throw std::invalid_argument("BACKEND must be cpu or cuda");
                }
                inference.backend = value == "cuda" ? InferenceBackend::cuda : InferenceBackend::cpu;
                backend_set = true;
            } else if (option == "--ort-profile" && inference.profile_prefix.empty() && !value.empty()) {
                inference.profile_prefix = value;
            } else {
                throw std::invalid_argument("Invalid or repeated option: " + std::string(option));
            }
        }
        if (index < argc && std::string_view(argv[index]) == "--paced") {
            ++index;
            return run_paced(std::span(argv + index, static_cast<std::size_t>(argc - index)), inference);
        }
        const auto remaining = argc - index;
        if (remaining < 2 || remaining > 3) {
            usage(std::cerr);
            return 2;
        }
        const auto limit = remaining == 3 ? frame_limit(argv[index + 2]) : std::numeric_limits<std::size_t>::max();
        VideoReader reader(argv[index + 1]);
        NanoDet detector(argv[index], inference);
        std::cout << "type,frame_id,decode_ms,processing_ms,total_ms,class_id,confidence,x1,y1,x2,y2\n";
        std::size_t id = 0;
        while (id < limit) {
            const auto start = Clock::now();
            const auto* frame = reader.next();
            if (!frame) {
                break;
            }
            const auto decoded = Clock::now();
            const auto detections = detector.detect(*frame);
            const auto finished = Clock::now();
            using Milliseconds = std::chrono::duration<double, std::milli>;
            std::cout << "frame," << id << ',' << Milliseconds(decoded - start).count() << ','
                      << Milliseconds(finished - decoded).count() << ','
                      << Milliseconds(finished - start).count() << ",,,,,,\n";
            for (const auto& detection : detections) {
                std::cout << "detection," << id << ",,,," << detection.class_id << ','
                          << detection.confidence << ',' << detection.x1 << ',' << detection.y1 << ','
                          << detection.x2 << ',' << detection.y2 << '\n';
            }
            ++id;
        }
        if (id == 0) {
            throw std::runtime_error("Video contained no decodable frames");
        }
        detector.finish_profiling();
        std::cout.flush();
    } catch (const std::exception& error) {
        std::cerr << "edge_perception: " << error.what() << '\n';
        return 1;
    }
}
