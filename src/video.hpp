#pragma once

extern "C" {
#include <libavformat/avformat.h>
#include <libavcodec/avcodec.h>
}

#include <memory>

class VideoReader {
public:
    explicit VideoReader(const char* path);
    const AVFrame* next();

private:
    struct CloseInput {
        void operator()(AVFormatContext* value) const { avformat_close_input(&value); }
    };
    struct FreeDecoder {
        void operator()(AVCodecContext* value) const { avcodec_free_context(&value); }
    };
    struct FreePacket {
        void operator()(AVPacket* value) const { av_packet_free(&value); }
    };
    struct FreeFrame {
        void operator()(AVFrame* value) const { av_frame_free(&value); }
    };

    std::unique_ptr<AVFormatContext, CloseInput> input_;
    std::unique_ptr<AVCodecContext, FreeDecoder> decoder_;
    std::unique_ptr<AVPacket, FreePacket> packet_{av_packet_alloc()};
    std::unique_ptr<AVFrame, FreeFrame> frame_{av_frame_alloc()};
    int stream_{};
};
