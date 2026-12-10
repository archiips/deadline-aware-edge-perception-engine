#include "paced.hpp"

#include "nanodet.hpp"
#include "replay.hpp"
#include "video.hpp"

#include <charconv>
#include <iomanip>
#include <iostream>
#include <memory>
#include <stdexcept>
#include <string>
#include <string_view>
#include <sys/resource.h>

namespace {
using namespace edge;
using namespace std::chrono_literals;

void free_frame(AVFrame* frame) {
    av_frame_free(&frame);
}

unsigned parse(std::string_view value, const char* name, unsigned minimum, unsigned maximum) {
    unsigned result{};
    const auto [end, error] = std::from_chars(value.data(), value.data() + value.size(), result);
    if (error != std::errc{} || end != value.data() + value.size() ||
        result < minimum || result > maximum) {
        throw std::invalid_argument(std::string(name) + " must be an integer in [" +
                                    std::to_string(minimum) + "," + std::to_string(maximum) + "]");
    }
    return result;
}

Policy policy_for(std::string_view name) {
    if (name == "fifo") {
        return Policy::fifo;
    }
    if (name == "latest") {
        return Policy::latest;
    }
    if (name == "deadline") {
        return Policy::deadline;
    }
    throw std::invalid_argument("POLICY must be fifo, latest, or deadline");
}

void write_trace(const ReplayResult& result) {
    const auto offset = [&](std::optional<TimePoint> time) {
        if (time) {
            std::cout << std::chrono::duration<double, std::milli>(*time - result.first_release).count();
        }
    };
    std::cout << std::fixed << std::setprecision(6)
              << "frame_id,release_ms,deadline_ms,admission_ms,dispatch_ms,terminal_ms,outcome,detections\n";
    for (std::size_t id = 0; id < result.records.size(); ++id) {
        const auto& record = result.records[id];
        std::cout << id << ',';
        offset(record.release);
        std::cout << ',';
        offset(record.deadline);
        std::cout << ',';
        offset(record.admission);
        std::cout << ',';
        offset(record.dispatch);
        std::cout << ',';
        offset(record.terminal);
        std::cout << ',' << outcome_name(record.outcome) << ',';
        if (record.outcome == Outcome::on_time || record.outcome == Outcome::late) {
            std::cout << record.detections;
        }
        std::cout << '\n';
    }
    std::cout.flush();
    rusage usage{};
    if (getrusage(RUSAGE_SELF, &usage) != 0) {
        throw std::runtime_error("Cannot read peak process RSS");
    }
#ifdef __APPLE__
    const auto rss_bytes = usage.ru_maxrss;
#else
    const auto rss_bytes = usage.ru_maxrss * 1024LL;
#endif
    std::cerr << "frames=" << result.records.size() << " queue_peak=" << result.queue_peak
              << " slot_peak=" << result.slot_peak << " peak_rss_bytes=" << rss_bytes << '\n';
}
}

int run_paced(std::span<char*> arguments, const InferenceOptions& inference) {
    if (arguments.size() < 5 || arguments.size() > 14) {
        throw std::invalid_argument("Expected POLICY MODEL VIDEO FPS MAX_FRAMES [CAPACITY [DEADLINE_MS [ESTIMATE_MS]]] [--warmup N] [--burst START COUNT FPS]");
    }
    const auto policy = policy_for(arguments[0]);
    const auto fps = parse(arguments[3], "FPS", 1, 1000);
    const auto limit = parse(arguments[4], "MAX_FRAMES", 1, 100'000);
    std::size_t index = 5;
    const auto next_or_default = [&](const char* name, unsigned minimum, unsigned maximum, unsigned fallback) {
        if (index < arguments.size() && !std::string_view(arguments[index]).starts_with("--")) {
            return parse(arguments[index++], name, minimum, maximum);
        }
        return fallback;
    };
    const auto capacity = next_or_default("CAPACITY", 1, 1024, 4);
    const auto budget = next_or_default("DEADLINE_MS", 1, 60'000, 100);
    const auto estimate = next_or_default("ESTIMATE_MS", 0, 60'000, 25);
    std::optional<unsigned> warmup;
    std::optional<Burst> burst;
    while (index < arguments.size()) {
        const std::string_view option = arguments[index++];
        const auto remaining = arguments.size() - index;
        if (option == "--warmup" && remaining >= 1 && !warmup) {
            warmup = parse(arguments[index++], "WARMUP", 0, 1000);
        } else if (option == "--burst" && remaining >= 3 && !burst) {
            burst = Burst{parse(arguments[index], "BURST_START", 1, limit),
                          parse(arguments[index + 1], "BURST_COUNT", 1, limit),
                          parse(arguments[index + 2], "BURST_FPS", 1, 1000)};
            index += 3;
        } else {
            throw std::invalid_argument("Invalid or repeated paced option: " + std::string(option));
        }
    }

    VideoReader reader(arguments[2]);
    NanoDet detector(arguments[1], inference);
    if (warmup.value_or(0) > 0) {
        VideoReader warmup_reader(arguments[2]);
        for (unsigned frame = 0; frame < *warmup; ++frame) {
            const auto* decoded = warmup_reader.next();
            if (!decoded) {
                throw std::runtime_error("Video ended before all warm-up frames were decoded");
            }
            detector.detect(*decoded);
        }
    }
    std::vector<std::unique_ptr<AVFrame, decltype(&free_frame)>> slots;
    const auto slots_needed = Scheduler::slot_count(capacity);
    slots.reserve(slots_needed);
    for (std::size_t index = 0; index < slots_needed; ++index) {
        slots.emplace_back(av_frame_alloc(), free_frame);
        if (!slots.back()) {
            throw std::bad_alloc();
        }
    }

    const ReplayCallbacks callbacks{
        [&](std::size_t slot) {
            const auto* frame = reader.next();
            if (!frame) {
                return false;
            }
            if (av_frame_ref(slots[slot].get(), frame) < 0) {
                throw std::runtime_error("Cannot retain decoded frame");
            }
            return true;
        },
        [&](std::size_t slot) { return detector.detect(*slots[slot]).size(); },
        [&](std::size_t slot) { av_frame_unref(slots[slot].get()); },
    };
    const auto result = run_replay({{policy, capacity, budget * 1ms, estimate * 1ms}, limit, fps, burst}, callbacks);
    detector.finish_profiling();
    write_trace(result);
    if (result.error) {
        std::rethrow_exception(result.error);
    }
    if (result.records.empty()) {
        throw std::runtime_error("Video contained no decodable frames");
    }
    return result.cancelled ? 1 : 0;
}
