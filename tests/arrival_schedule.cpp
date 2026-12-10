#include "arrival_schedule.hpp"

#include <chrono>
#include <iostream>

int main() {
    using namespace std::chrono_literals;
    const edge::ArrivalSchedule steady{20, {}};
    const edge::ArrivalSchedule burst{20, edge::Burst{2, 3, 100}};
    if (steady.offset(4) != 200ms || burst.offset(0) != 0ms ||
        burst.offset(2) != 100ms || burst.offset(3) != 110ms ||
        burst.offset(5) != 130ms || burst.offset(6) != 180ms) {
        std::cerr << "Burst schedule must preserve both boundaries and the recovery cadence\n";
        return 1;
    }
}
