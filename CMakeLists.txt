cmake_minimum_required(VERSION 3.20)
project(edge_perception LANGUAGES CXX)

set(ONNXRUNTIME_ROOT "" CACHE PATH "ONNX Runtime C++ distribution")
set(FFMPEG_ROOT "" CACHE PATH "FFmpeg development installation")
find_path(ORT_INCLUDE onnxruntime_cxx_api.h HINTS "${ONNXRUNTIME_ROOT}/include" PATH_SUFFIXES onnxruntime REQUIRED)
find_library(ORT_LIBRARY onnxruntime HINTS "${ONNXRUNTIME_ROOT}/lib" REQUIRED)
find_path(FFMPEG_INCLUDE libavformat/avformat.h HINTS "${FFMPEG_ROOT}/include" REQUIRED)
foreach(component avformat avcodec avutil swscale)
    find_library(FFMPEG_${component} ${component} HINTS "${FFMPEG_ROOT}/lib" REQUIRED)
endforeach()

find_package(Threads REQUIRED)
add_library(replay STATIC src/scheduler.cpp src/replay.cpp)
target_compile_features(replay PUBLIC cxx_std_20)
target_include_directories(replay PUBLIC src)
target_link_libraries(replay PUBLIC Threads::Threads)

add_executable(edge_perception src/main.cpp src/video.cpp src/nanodet.cpp src/paced.cpp)
target_compile_features(edge_perception PRIVATE cxx_std_20)
target_include_directories(edge_perception SYSTEM PRIVATE "${ORT_INCLUDE}" "${FFMPEG_INCLUDE}")
target_link_libraries(edge_perception PRIVATE replay "${ORT_LIBRARY}" "${FFMPEG_avformat}"
    "${FFMPEG_avcodec}" "${FFMPEG_avutil}" "${FFMPEG_swscale}")
if(CMAKE_CXX_COMPILER_ID MATCHES "Clang|GNU")
    target_compile_options(replay PRIVATE -Wall -Wextra -Wpedantic)
    target_compile_options(edge_perception PRIVATE -Wall -Wextra -Wpedantic)
endif()

include(CTest)
set(SAMPLE_MODEL "${CMAKE_SOURCE_DIR}/.local/assets/nanodet.onnx" CACHE FILEPATH "NanoDet fixture")
set(SAMPLE_VIDEO "${CMAKE_SOURCE_DIR}/.local/assets/rush-hour.webm" CACHE FILEPATH "Traffic fixture")
if(BUILD_TESTING)
    find_package(Python3 3.11 REQUIRED COMPONENTS Interpreter)
    add_executable(arrival_schedule_test tests/arrival_schedule.cpp)
    target_link_libraries(arrival_schedule_test PRIVATE replay)
    add_test(NAME arrival_schedule COMMAND arrival_schedule_test)
    add_executable(scheduler_test tests/scheduler.cpp)
    target_link_libraries(scheduler_test PRIVATE replay)
    foreach(policy fifo latest deadline)
        add_test(NAME scheduler_${policy} COMMAND scheduler_test ${policy})
    endforeach()
    add_executable(replay_test tests/replay.cpp)
    target_link_libraries(replay_test PRIVATE replay)
    foreach(scenario drain source_miss source_error backend_error cancel)
        add_test(NAME replay_${scenario} COMMAND replay_test ${scenario})
        set_tests_properties(replay_${scenario} PROPERTIES TIMEOUT 10)
    endforeach()
    add_test(NAME benchmark_reducer COMMAND "${CMAKE_COMMAND}" -E env
        "PYTHONPATH=${CMAKE_SOURCE_DIR}/benchmarks" "PYTHONDONTWRITEBYTECODE=1"
        "${Python3_EXECUTABLE}" "${CMAKE_SOURCE_DIR}/tests/benchmark_test.py")
    add_test(NAME backend_comparison_validation COMMAND "${CMAKE_COMMAND}" -E env
        "PYTHONPATH=${CMAKE_SOURCE_DIR}/benchmarks" "PYTHONDONTWRITEBYTECODE=1"
        "${Python3_EXECUTABLE}" "${CMAKE_SOURCE_DIR}/tests/compare_backends_test.py")
    add_test(NAME cli_usage COMMAND edge_perception --help)
    if(EXISTS "${SAMPLE_MODEL}" AND EXISTS "${SAMPLE_VIDEO}")
        if(SAMPLE_MODEL STREQUAL "${CMAKE_SOURCE_DIR}/.local/assets/nanodet.onnx")
            add_test(NAME local_video_workflow COMMAND "${Python3_EXECUTABLE}"
                "${CMAKE_SOURCE_DIR}/tests/local_workflow.py" "${CMAKE_SOURCE_DIR}/run_perception.py"
                "$<TARGET_FILE:edge_perception>" "${SAMPLE_VIDEO}")
            set_tests_properties(local_video_workflow PROPERTIES TIMEOUT 25 RUN_SERIAL TRUE)
        endif()
        add_test(NAME backend_selection COMMAND "${Python3_EXECUTABLE}"
            "${CMAKE_SOURCE_DIR}/tests/backend.py" "$<TARGET_FILE:edge_perception>" "${SAMPLE_MODEL}" "${SAMPLE_VIDEO}")
        foreach(policy fifo latest deadline)
            add_test(NAME paced_${policy} COMMAND "${Python3_EXECUTABLE}" "${CMAKE_SOURCE_DIR}/tests/paced.py"
                "$<TARGET_FILE:edge_perception>" "${SAMPLE_MODEL}" "${SAMPLE_VIDEO}" "${policy}"
                "${CMAKE_CURRENT_BINARY_DIR}/paced-${policy}.csv")
            set_tests_properties(paced_${policy} PROPERTIES TIMEOUT 25 RUN_SERIAL TRUE)
        endforeach()
        foreach(test traffic_smoke invalid_video malformed_video invalid_model invalid_limit clean_eof)
            add_test(NAME ${test} COMMAND "${Python3_EXECUTABLE}" "${CMAKE_SOURCE_DIR}/tests/smoke.py"
                "$<TARGET_FILE:edge_perception>" "${SAMPLE_MODEL}" "${SAMPLE_VIDEO}" "${test}")
        endforeach()
    else()
        message(STATUS "Traffic tests require the pinned sample assets")
    endif()
endif()
