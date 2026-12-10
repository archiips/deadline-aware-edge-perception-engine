#include "replay.hpp"

#include <condition_variable>
#include <mutex>
#include <stdexcept>
#include <thread>
#include <utility>

namespace edge {
ReplayResult run_replay(ReplayConfig config, const ReplayCallbacks& callbacks, std::stop_token stop) {
    if (config.fps == 0 || config.fps > 1000) {
        throw std::invalid_argument("Replay FPS must be in [1,1000]");
    }
    if (config.burst && (config.burst->fps == 0 || config.burst->fps > 1000 ||
                         config.burst->start == 0 || config.burst->start >= config.max_frames ||
                         config.burst->count == 0 || config.burst->count >= config.max_frames - config.burst->start)) {
        throw std::invalid_argument("Burst must leave a pre-burst and recovery interval within the frame limit");
    }
    Scheduler scheduler(config.scheduling, config.max_frames, callbacks.release);
    std::mutex mutex;
    std::condition_variable changed;
    bool closed = false;
    bool stopping = false;
    std::exception_ptr error;

    // Called with the state lock held. Work in flight retires on its own.
    const auto abort = [&] {
        stopping = true;
        scheduler.cancel_pending(Clock::now());
        changed.notify_all();
    };
    std::stop_callback cancel(stop, [&] {
        const std::lock_guard lock(mutex);
        abort();
    });

    std::jthread worker([&] {
        std::unique_lock lock(mutex);
        while (true) {
            changed.wait(lock, [&] { return stopping || closed || !scheduler.empty(); });
            if (stopping || (closed && scheduler.empty())) {
                return;
            }
            const auto job = scheduler.dispatch(Clock::now());
            if (!job) {
                continue;
            }
            lock.unlock();
            std::size_t detections = 0;
            std::exception_ptr failure;
            try {
                detections = callbacks.infer(job->slot);
            } catch (...) {
                failure = std::current_exception();
            }
            const auto finished = Clock::now();
            lock.lock();
            if (failure) {
                scheduler.fail(*job, finished);
                if (!error) {
                    error = failure;
                }
                abort();
                return;
            }
            scheduler.complete(*job, finished, detections);
        }
    });

    const ArrivalSchedule schedule{config.fps, config.burst};
    const auto first_release = Clock::now() + schedule.offset(1);
    for (std::size_t id = 0; id < config.max_frames; ++id) {
        const auto release = first_release + schedule.offset(id);
        const auto next_release = first_release + schedule.offset(id + 1);
        std::unique_lock lock(mutex);
        if (stopping) {
            break;
        }
        const auto slot = scheduler.reserve();
        lock.unlock();
        bool decoded = false;
        std::exception_ptr failure;
        try {
            decoded = callbacks.decode(slot);
        } catch (...) {
            failure = std::current_exception();
        }
        lock.lock();

        if (failure) {
            scheduler.reject(slot, release, Clock::now(), Outcome::source_error);
            if (!error) {
                error = failure;
            }
            abort();
            break;
        }
        if (!decoded) {
            scheduler.abandon(slot);
            break;
        }
        changed.wait_until(lock, release, [&] { return stopping; });
        const auto now = Clock::now();
        if (stopping) {
            scheduler.reject(slot, release, now, Outcome::cancelled);
            break;
        }
        if (now >= next_release) {
            scheduler.reject(slot, release, now, Outcome::source_miss);
        } else {
            scheduler.offer(slot, release, now);
            changed.notify_one();
        }
    }

    {
        const std::lock_guard lock(mutex);
        closed = true;
        changed.notify_all();
    }
    worker.join();
    return {first_release, std::move(scheduler).take_records(), scheduler.queue_peak(),
            scheduler.slot_peak(), error, stop.stop_requested()};
}
}
