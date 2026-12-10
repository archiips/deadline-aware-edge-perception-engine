#pragma once

#include "arrival_schedule.hpp"
#include "scheduler.hpp"

#include <exception>
#include <stop_token>

namespace edge {
struct ReplayConfig {
    SchedulingConfig scheduling;
    std::size_t max_frames;
    unsigned fps;
    std::optional<Burst> burst = std::nullopt;
};

struct ReplayResult {
    TimePoint first_release;
    std::vector<FrameRecord> records;
    std::size_t queue_peak;
    std::size_t slot_peak;
    std::exception_ptr error;
    bool cancelled;
};

// Decode writes into a staging slot and returns false at EOF. Infer reads an
// exclusively owned slot. Release clears its payload and must not throw.
struct ReplayCallbacks {
    std::function<bool(std::size_t)> decode;
    std::function<std::size_t(std::size_t)> infer;
    Scheduler::Release release;
};

ReplayResult run_replay(ReplayConfig config, const ReplayCallbacks& callbacks,
                        std::stop_token stop = {});
}
