#include "../src/AudioFrames.h"
#include "../src/Melody.h"

#include <iostream>

int main() {
    for (int side : {0, 1}) {
        int peak = 0;
        for (int pos = 0; pos < twinkle::length; pos += 32) {
            const auto frame = twinkle::frame(pos, side);
            for (int i = 0; i < 32; ++i) {
                const auto value = static_cast<int8_t>(frame[2 * i + side]);
                if (frame[2 * i + 1 - side] || value != twinkle::sample(pos + i)) return 1;
                peak = std::max(peak, std::abs(value));
            }
        }
        if (peak != 55 || twinkle::sample(twinkle::length - 1) != 0) return 1;
    }
    using namespace ds5_audio;
    CaptureBlock input{};
    for (int frame = 0; frame < capture_frames; ++frame) {
        input[frame * input_channels] = static_cast<std::int16_t>(frame * 15);
        input[frame * input_channels + 1] = static_cast<std::int16_t>(-frame * 15);
        input[frame * input_channels + 2] = 32767;
        input[frame * input_channels + 3] = -32768;
    }
    input[(capture_frames - haptics_ratio) * input_channels + 2] = 128;
    input[(capture_frames - haptics_ratio) * input_channels + 3] = -128;

    const auto haptics = haptics_frame(input);
    const auto speaker = speaker_frame(input);
    if (haptics[0] != 127 || haptics[1] != 128 ||
        haptics[62] != 1 || haptics[63] != 255) {
        std::cerr << "Haptics channel split, clipping or decimation failed.\n";
        return 1;
    }
    if (speaker[0] != 0 || speaker[1] != 0 || speaker[2] != 16 || speaker[3] != -16 ||
        speaker[958] != 7664 || speaker[959] != -7664) {
        std::cerr << "Speaker channel split or interpolation failed.\n";
        return 1;
    }

    SpeakerFrame opus{};
    opus.front() = 0xa5;
    opus.back() = 0x5a;
    const auto packet = audio_report(haptics, opus, false, 0xe0);
    const auto headphone_packet = audio_report(haptics, opus, true, 0xe1);
    if (packet.size() != 398 || packet[0] != 0x36 || packet[4] != 0xfe ||
        packet[10] != 0xe0 || packet[11] != 0x92 || packet[12] != 64 ||
        !std::equal(haptics.begin(), haptics.end(), packet.begin() + 13) ||
        packet[77] != 0x93 || headphone_packet[77] != 0x96 || packet[78] != 200 ||
        !std::equal(opus.begin(), opus.end(), packet.begin() + 79) ||
        packet[394] != 0 || packet[397] != 0) {
        std::cerr << "Bluetooth audio frame layout failed.\n";
        return 1;
    }
}
