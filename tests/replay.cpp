#include "replay.hpp"

#include <array>
#include <atomic>
#include <chrono>
#include <iostream>
#include <stdexcept>
#include <string_view>
#include <thread>

using namespace edge;
using namespace std::chrono_literals;

namespace {
void check(bool condition, const char* detail) {
    if (!condition) {
        throw std::runtime_error(detail);
    }
}

void verify(std::string_view scenario) {
    std::array<std::atomic<bool>, 3> occupied{};
    std::size_t decoded = 0;
    std::size_t inferred = 0;
    std::atomic<bool> ownership_error = false;
    std::stop_source stop;
    const ReplayCallbacks callbacks{
        [&](std::size_t slot) {
            if (scenario == "source_error" && decoded == 2) {
                throw std::runtime_error("Scripted source failure");
            }
            if (decoded == 4) {
                return false;
            }
            if (occupied[slot].exchange(true)) {
                ownership_error = true;
            }
            ++decoded;
            if (scenario == "source_miss") {
                // Exceed the initial 50 ms predecode lead plus a 50 ms offer window.
                std::this_thread::sleep_for(110ms);
            }
            return true;
        },
        [&](std::size_t slot) {
            if (!occupied[slot]) {
                ownership_error = true;
            }
            ++inferred;
            if (scenario == "backend_error") {
                throw std::runtime_error("Scripted backend failure");
            }
            if (scenario == "cancel") {
                stop.request_stop();
            }
            return 1;
        },
        [&](std::size_t slot) { occupied[slot] = false; },
    };

    const auto result = run_replay({{Policy::fifo, 1, 200ms, 20ms}, 12, 20}, callbacks, stop.get_token());
    check(!ownership_error, "Reused owned slot");
    check(!occupied[0] && !occupied[1] && !occupied[2], "Payload held after shutdown");
    check(result.queue_peak <= 1 && result.slot_peak <= 3, "Slot or queue limit exceeded");
    check(result.records.size() == decoded + (scenario == "source_error"), "Frame cohort mismatch");
    std::size_t on_time = 0;
    std::size_t late = 0;
    std::size_t source_errors = 0;
    std::size_t backend_errors = 0;
    std::size_t source_misses = 0;
    for (const auto& record : result.records) {
        check(record.terminal.has_value() && record.outcome != Outcome::pending, "Unaccounted frame");
        on_time += record.outcome == Outcome::on_time;
        late += record.outcome == Outcome::late;
        source_errors += record.outcome == Outcome::source_error;
        backend_errors += record.outcome == Outcome::backend_error;
        source_misses += record.outcome == Outcome::source_miss;
    }
    check(inferred == on_time + late + backend_errors, "Inference calls do not match terminal outcomes");
    if (scenario == "source_error") {
        check(result.error && source_errors == 1, "Source error missing");
    } else if (scenario == "backend_error") {
        check(result.error && backend_errors == 1, "Backend error missing");
    } else {
        check(!result.error, "Unexpected replay error");
    }
    check(result.cancelled == (scenario == "cancel"), "Unexpected cancellation status");
    if (scenario == "cancel") {
        check(inferred == 1 && decoded < 4, "Cancellation did not stop further work");
    }
    if (scenario == "source_miss") {
        check(source_misses == decoded && inferred == 0, "Late source frames should skip admission");
    }
    if (scenario == "drain") {
        check(on_time + late == 4, "EOF failed to drain remaining frames");
    }
}
}

int main(int argc, char** argv) {
    try {
        if (argc != 2) {
            throw std::runtime_error("Expected replay scenario");
        }
        verify(argv[1]);
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
