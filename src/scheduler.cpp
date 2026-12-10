#include "scheduler.hpp"

#include <algorithm>
#include <stdexcept>
#include <utility>

namespace edge {
std::string_view outcome_name(Outcome outcome) {
    switch (outcome) {
        case Outcome::pending: return "pending";
        case Outcome::on_time: return "on_time";
        case Outcome::late: return "late";
        case Outcome::queue_full: return "queue_full";
        case Outcome::evicted: return "evicted";
        case Outcome::superseded: return "superseded";
        case Outcome::expired: return "expired";
        case Outcome::infeasible: return "infeasible";
        case Outcome::source_miss: return "source_miss";
        case Outcome::source_error: return "source_error";
        case Outcome::backend_error: return "backend_error";
        case Outcome::cancelled: return "cancelled";
    }
    throw std::logic_error("Unknown outcome");
}

std::size_t Scheduler::slot_count(std::size_t capacity) {
    if (capacity == 0 || capacity > 1024) {
        throw std::invalid_argument("Queue capacity must be in [1,1024]");
    }
    return capacity + 2;
}

Scheduler::Scheduler(SchedulingConfig config, std::size_t max_frames, Release release)
    : config_(config), release_(std::move(release)) {
    const auto slots = slot_count(config.capacity);
    if (max_frames == 0 || max_frames > 100'000 ||
        config.budget <= Clock::duration::zero() || config.estimate < Clock::duration::zero()) {
        throw std::invalid_argument("Invalid frame limit, deadline budget, or service estimate");
    }
    ready_.reserve(config.capacity);
    free_.reserve(slots);
    records_.reserve(max_frames);
    for (auto slot = slots; slot > 0; --slot) {
        free_.push_back(slot - 1);
    }
}

std::size_t Scheduler::reserve() {
    if (free_.empty()) {
        throw std::logic_error("Frame pool exhausted");
    }
    const auto slot = free_.back();
    free_.pop_back();
    slot_peak_ = std::max(slot_peak_, in_use());
    return slot;
}

void Scheduler::abandon(std::size_t slot) {
    if (release_) {
        release_(slot);
    }
    free_.push_back(slot);
}

void Scheduler::retire(Job job, TimePoint now, Outcome outcome) {
    auto& record = records_[job.id];
    if (record.outcome != Outcome::pending) {
        throw std::logic_error("Frame already retired");
    }
    record.outcome = outcome;
    record.terminal = now;
    abandon(job.slot);
}

void Scheduler::drop_front(TimePoint now, Outcome outcome) {
    retire(ready_.front(), now, outcome);
    ready_.erase(ready_.begin());
}

void Scheduler::prune(TimePoint now, Clock::duration estimate) {
    // Release order is deadline order because every frame gets the same budget.
    while (!ready_.empty()) {
        const auto slack = records_[ready_.front().id].deadline - now;
        if (slack >= estimate) {
            break;
        }
        drop_front(now, slack < Clock::duration::zero() ? Outcome::expired : Outcome::infeasible);
    }
}

void Scheduler::offer(std::size_t slot, TimePoint release, TimePoint admission) {
    const Job incoming{records_.size(), slot};
    records_.push_back({release, release + config_.budget, admission, {}, {}});
    if (config_.policy == Policy::deadline) {
        prune(admission, Clock::duration::zero());
        if (admission > records_.back().deadline) {
            retire(incoming, admission, Outcome::expired);
            return;
        }
    }
    if (ready_.size() == config_.capacity) {
        if (config_.policy == Policy::fifo) {
            retire(incoming, admission, Outcome::queue_full);
            return;
        }
        drop_front(admission, Outcome::evicted);
    }
    ready_.push_back(incoming);
    queue_peak_ = std::max(queue_peak_, ready_.size());
}

void Scheduler::reject(std::size_t slot, TimePoint release, TimePoint now, Outcome outcome) {
    const Job rejected{records_.size(), slot};
    records_.push_back({release, release + config_.budget, {}, {}, {}});
    retire(rejected, now, outcome);
}

std::optional<Job> Scheduler::dispatch(TimePoint now) {
    if (config_.policy == Policy::deadline) {
        prune(now, config_.estimate);
    }
    if (ready_.empty()) {
        return std::nullopt;
    }
    if (config_.policy == Policy::latest) {
        while (ready_.size() > 1) {
            drop_front(now, Outcome::superseded);
        }
    }
    const auto job = ready_.front();
    ready_.erase(ready_.begin());
    records_[job.id].dispatch = now;
    return job;
}

void Scheduler::complete(Job job, TimePoint now, std::size_t detections) {
    auto& record = records_[job.id];
    record.detections = detections;
    retire(job, now, now <= record.deadline ? Outcome::on_time : Outcome::late);
}

void Scheduler::fail(Job job, TimePoint now) {
    retire(job, now, Outcome::backend_error);
}

void Scheduler::cancel_pending(TimePoint now) {
    while (!ready_.empty()) {
        drop_front(now, Outcome::cancelled);
    }
}

std::vector<FrameRecord> Scheduler::take_records() && {
    return std::move(records_);
}
}
