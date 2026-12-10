#pragma once

#include <span>

struct InferenceOptions;

int run_paced(std::span<char*> arguments, const InferenceOptions& inference);
