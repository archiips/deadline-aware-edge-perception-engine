#include "scheduler.hpp"

#include <chrono>
#include <iostream>
#include <stdexcept>
#include <string_view>

using namespace std::chrono_literals;
using namespace edge;

namespace {
void check(bool value, const char* message) {
    if (!value) {
        throw std::runtime_error(message);
    }
}

TimePoint at(std::chrono::milliseconds time) {
    return TimePoint{} + time;
}

void offer(Scheduler& state, std::chrono::milliseconds release, std::chrono::milliseconds admit) {
    state.offer(state.reserve(), at(release), at(admit));
}

void verify_fifo() {
    Scheduler s({Policy::fifo, 2, 100ms, 30ms}, 5);
    offer(s, 0ms, 0ms);
    offer(s, 10ms, 10ms);
    offer(s, 20ms, 20ms);
    check(s.records()[2].outcome == Outcome::queue_full, "FIFO drops the incoming frame");
    const auto first = s.dispatch(at(30ms)).value();
    check(first.id == 0, "FIFO dispatches the oldest");
    s.complete(first, at(100ms), 2);
    check(s.records()[0].outcome == Outcome::on_time, "Deadline equality is on time");
    const auto second = s.dispatch(at(105ms)).value();
    s.complete(second, at(111ms), 0);
    check(s.records()[1].outcome == Outcome::late, "Late completion is recorded");
    check(!s.dispatch(at(115ms)) && s.in_use() == 0, "Drained FIFO releases slots");
}

void verify_latest() {
    Scheduler s({Policy::latest, 2, 100ms, 30ms}, 5);
    offer(s, 0ms, 0ms);
    offer(s, 10ms, 10ms);
    offer(s, 10ms, 10ms);
    check(s.records()[0].outcome == Outcome::evicted, "Latest evicts oldest on overflow");
    const auto frame = s.dispatch(at(11ms)).value();
    check(frame.id == 2, "Latest breaks equal release ties by newest ID");
    check(s.records()[1].outcome == Outcome::superseded, "Latest supersedes pending older frames");
    s.complete(frame, at(40ms), 0);
    offer(s, 50ms, 50ms);
    s.cancel_pending(at(51ms));
    check(s.records()[3].outcome == Outcome::cancelled && s.in_use() == 0, "Cancellation retires pending slots");
    check(s.queue_peak() == 2 && s.slot_peak() == 3, "Latest high-water marks include staging");
}

void verify_deadline() {
    Scheduler s({Policy::deadline, 2, 100ms, 30ms}, 6);
    offer(s, 0ms, 0ms);
    offer(s, 90ms, 90ms);
    offer(s, 101ms, 101ms);
    check(s.records()[0].outcome == Outcome::expired, "Expired admission victim retired");
    offer(s, 120ms, 120ms);
    check(s.records()[1].outcome == Outcome::evicted, "Full deadline queue evicts oldest remaining");
    const auto first = s.dispatch(at(180ms)).value();
    check(s.records()[2].outcome == Outcome::infeasible, "Dispatch prunes insufficient slack");
    check(first.id == 3, "Earliest feasible deadline wins");
    s.complete(first, at(210ms), 0);
    offer(s, 220ms, 220ms);
    const auto boundary = s.dispatch(at(290ms)).value();
    check(boundary.id == 4, "Slack equal to estimate is feasible");
    s.fail(boundary, at(295ms));
    check(s.records()[4].outcome == Outcome::backend_error && s.in_use() == 0, "Failed inference retires slot");

    Scheduler conservative({Policy::deadline, 1, 100ms, 30ms}, 1);
    Scheduler fifo({Policy::fifo, 1, 100ms, 30ms}, 1);
    offer(conservative, 0ms, 0ms);
    offer(fifo, 0ms, 0ms);
    check(!conservative.dispatch(at(80ms)), "Estimate rejects a frame with 20 ms slack");
    const auto feasible_in_practice = fifo.dispatch(at(80ms)).value();
    fifo.complete(feasible_in_practice, at(95ms), 0);
    check(fifo.records()[0].outcome == Outcome::on_time, "Actual 15 ms service can beat the estimate");
}
}

int main(int argc, char** argv) {
    try {
        const std::string_view policy = argc == 2 ? argv[1] : "";
        if (policy == "fifo") {
            verify_fifo();
        } else if (policy == "latest") {
            verify_latest();
        } else if (policy == "deadline") {
            verify_deadline();
        } else {
            throw std::runtime_error("Unknown test policy");
        }
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
