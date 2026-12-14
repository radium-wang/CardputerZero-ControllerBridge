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
        if (peak < 84 || peak > 85 || twinkle::sample(twinkle::length - 1) != 0) return 1;
        static_assert(twinkle::length == 672 * 64);
        // FNV-1a over the left-grip sequence verified on a real Edge,
        // before the transport adds its rolling sequence nibble and CRC.
        std::uint32_t digest = 2166136261u;
        for (int pos = 0; pos < twinkle::length; pos += 64) {
            const auto data = ds5_audio::haptics_report(twinkle::frame(pos, side),
                                                       twinkle::frame(pos + 32, side), pos / 32);
            for (auto byte : data) digest = (digest ^ byte) * 16777619u;
            if (data.size() != 142 || data[0] != 0x32 || data[2] != 0x91 || data[3] != 4 ||
                data[4] != 0x66 || data[5] != 48 || data[6] != 48 || data[7] != (pos / 32 % 256) ||
                data[8] != 0xd2 || data[9] != 64) return 1;
            for (int i = 0; i < 64; ++i) {
                if (static_cast<int8_t>(data[10 + 2 * i + side]) != twinkle::sample(pos + i) ||
                    data[10 + 2 * i + 1 - side]) return 1;
            }
        }
        if (side == 0 && digest != 0x35617c05u) {
            std::cerr << "Melody no longer matches the tested haptics sequence.\n";
            return 1;
        }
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
