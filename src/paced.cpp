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
    std::cerr << "frames=" << result.records.size() << " queue_peak=" << result.queue_peak
              << " slot_peak=" << result.slot_peak << '\n';
}
}

int run_paced(std::span<char*> arguments) {
    if (arguments.size() < 5 || arguments.size() > 8) {
        throw std::invalid_argument("Expected POLICY MODEL VIDEO FPS MAX_FRAMES [CAPACITY [DEADLINE_MS [ESTIMATE_MS]]]");
    }
    const auto policy = policy_for(arguments[0]);
    const auto fps = parse(arguments[3], "FPS", 1, 1000);
    const auto limit = parse(arguments[4], "MAX_FRAMES", 1, 100'000);
    const auto capacity = arguments.size() > 5 ? parse(arguments[5], "CAPACITY", 1, 1024) : 4;
    const auto budget = arguments.size() > 6 ? parse(arguments[6], "DEADLINE_MS", 1, 60'000) : 100;
    const auto estimate = arguments.size() > 7 ? parse(arguments[7], "ESTIMATE_MS", 0, 60'000) : 25;

    VideoReader reader(arguments[2]);
    NanoDet detector(arguments[1]);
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
    const auto result = run_replay({{policy, capacity, budget * 1ms, estimate * 1ms}, limit, fps}, callbacks);
    write_trace(result);
    if (result.error) {
        std::rethrow_exception(result.error);
    }
    if (result.records.empty()) {
        throw std::runtime_error("Video contained no decodable frames");
    }
    return result.cancelled ? 1 : 0;
}
