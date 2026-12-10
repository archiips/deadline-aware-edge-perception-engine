#pragma once

#include <chrono>
#include <cstddef>
#include <functional>
#include <optional>
#include <string_view>
#include <vector>

namespace edge {
using Clock = std::chrono::steady_clock;
using TimePoint = Clock::time_point;

enum class Policy { fifo, latest, deadline };
enum class Outcome {
    pending, on_time, late, queue_full, evicted, superseded, expired, infeasible,
    source_miss, source_error, backend_error, cancelled,
};

std::string_view outcome_name(Outcome outcome);

struct SchedulingConfig {
    Policy policy;
    std::size_t capacity;
    Clock::duration budget;
    Clock::duration estimate;
};

struct FrameRecord {
    TimePoint release;
    TimePoint deadline;
    std::optional<TimePoint> admission;
    std::optional<TimePoint> dispatch;
    std::optional<TimePoint> terminal;
    Outcome outcome = Outcome::pending;
    std::size_t detections = 0;
};

struct Job {
    std::size_t id;
    std::size_t slot;
};

// The replay driver serializes state transitions. The slot release hook must not throw.
class Scheduler {
public:
    using Release = std::function<void(std::size_t)>;

    Scheduler(SchedulingConfig config, std::size_t max_frames, Release release = {});
    static std::size_t slot_count(std::size_t capacity);

    std::size_t reserve();
    void abandon(std::size_t slot);
    void offer(std::size_t slot, TimePoint release, TimePoint admission);
    void reject(std::size_t slot, TimePoint release, TimePoint now, Outcome outcome);
    std::optional<Job> dispatch(TimePoint now);
    void complete(Job job, TimePoint now, std::size_t detections);
    void fail(Job job, TimePoint now);
    void cancel_pending(TimePoint now);

    bool empty() const { return ready_.empty(); }
    std::size_t in_use() const { return slot_count(config_.capacity) - free_.size(); }
    std::size_t queue_peak() const { return queue_peak_; }
    std::size_t slot_peak() const { return slot_peak_; }
    const std::vector<FrameRecord>& records() const { return records_; }
    std::vector<FrameRecord> take_records() &&;

private:
    void retire(Job job, TimePoint now, Outcome outcome);
    void prune(TimePoint now, Clock::duration estimate);
    void drop_front(TimePoint now, Outcome outcome);

    SchedulingConfig config_;
    Release release_;
    std::vector<Job> ready_;
    std::vector<std::size_t> free_;
    std::vector<FrameRecord> records_;
    std::size_t queue_peak_ = 0;
    std::size_t slot_peak_ = 0;
};
}
