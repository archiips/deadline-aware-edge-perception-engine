#include "video.hpp"

#include <stdexcept>
#include <string>

namespace {
void check(int result, const char* operation) {
    if (result < 0) {
        char error[AV_ERROR_MAX_STRING_SIZE]{};
        av_strerror(result, error, sizeof(error));
        throw std::runtime_error(std::string(operation) + ": " + error);
    }
}
}

VideoReader::VideoReader(const char* path) {
    if (!packet_ || !frame_) {
        throw std::bad_alloc();
    }
    AVFormatContext* input = nullptr;
    check(avformat_open_input(&input, path, nullptr, nullptr), "Cannot open video");
    input_.reset(input);
    check(avformat_find_stream_info(input, nullptr), "Cannot read video stream metadata");
    const AVCodec* codec = nullptr;
    stream_ = av_find_best_stream(input, AVMEDIA_TYPE_VIDEO, -1, -1, &codec, 0);
    check(stream_, "No supported video stream");
    decoder_.reset(avcodec_alloc_context3(codec));
    if (!decoder_) {
        throw std::bad_alloc();
    }
    check(avcodec_parameters_to_context(decoder_.get(), input->streams[stream_]->codecpar),
          "Cannot configure video decoder");
    decoder_->err_recognition = AV_EF_EXPLODE;
    check(avcodec_open2(decoder_.get(), codec, nullptr), "Cannot start video decoder");
}

const AVFrame* VideoReader::next() {
    for (;;) {
        const int received = avcodec_receive_frame(decoder_.get(), frame_.get());
        if (received == 0) {
            return frame_.get();
        }
        if (received == AVERROR_EOF) {
            return nullptr;
        }
        if (received != AVERROR(EAGAIN)) {
            check(received, "Cannot decode video frame");
        }

        int read;
        do {
            av_packet_unref(packet_.get());
            read = av_read_frame(input_.get(), packet_.get());
        } while (read >= 0 && packet_->stream_index != stream_);

        if (read == AVERROR_EOF) {
            check(avcodec_send_packet(decoder_.get(), nullptr), "Cannot drain video decoder");
        } else {
            check(read, "Cannot read video packet");
            check(avcodec_send_packet(decoder_.get(), packet_.get()), "Cannot submit video packet");
        }
    }
}
