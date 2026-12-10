#pragma once

#include <algorithm>
#include <chrono>
#include <cstddef>
#include <cstdint>
#include <optional>

namespace edge {
struct Burst {
    std::size_t start;
    std::size_t count;
    unsigned fps;
};

struct ArrivalSchedule {
    unsigned fps;
    std::optional<Burst> burst;

    // Each frame's rate determines the interval following its release.
    std::chrono::nanoseconds offset(std::size_t id) const {
        const auto span = [](std::size_t frames, unsigned rate) {
            return std::chrono::nanoseconds(1'000'000'000LL * static_cast<std::int64_t>(frames) / rate);
        };
        if (!burst || id <= burst->start) {
            return span(id, fps);
        }
        const auto burst_frames = std::min(id - burst->start, burst->count);
        return span(burst->start, fps) + span(burst_frames, burst->fps) +
               span(id - burst->start - burst_frames, fps);
    }
};
}
