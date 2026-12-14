#pragma once

#include <algorithm>
#include <array>
#include <cstdint>

namespace ds5_audio {
inline constexpr unsigned usb_sample_rate = 48000;
inline constexpr int input_channels = 4;
inline constexpr int speaker_channels = 2;
inline constexpr int capture_frames = 512;
inline constexpr int opus_frames = 480;
inline constexpr int haptics_ratio = 16;
inline constexpr int haptics_gain = 2;

using CaptureBlock = std::array<std::int16_t, capture_frames * input_channels>;
using HapticsFrame = std::array<std::uint8_t, 64>;
using SpeakerFrame = std::array<std::uint8_t, 200>;
using SpeakerPcm = std::array<std::int16_t, opus_frames * speaker_channels>;
using AudioReport = std::array<std::uint8_t, 398>;
using HapticsReport = std::array<std::uint8_t, 142>;

// DS5Dongle's haptics-only transport. Two 32-sample stereo frames per
// report, no Opus stream. send_output fills the sequence nibble and CRC.
inline HapticsReport haptics_report(const HapticsFrame& first, const HapticsFrame& second,
                                   std::uint8_t frame_counter) {
    HapticsReport packet{0x32, 0, 0x91, 4, 0x66, 48, 48, frame_counter, 0xd2, 64};
    std::copy(first.begin(), first.end(), packet.begin() + 10);
    std::copy(second.begin(), second.end(), packet.begin() + 10 + first.size());
    return packet;
}

inline HapticsFrame haptics_frame(const CaptureBlock& input) {
    HapticsFrame haptics;
    // The wired DualSense samples the two haptics channels at 3 kHz.
    for (std::size_t sample = 0; sample < haptics.size(); ++sample) {
        const auto frame = sample / 2 * haptics_ratio;
        const auto channel = sample % 2 + 2;
        const int amplitude = input[frame * input_channels + channel] * haptics_gain / 256;
        haptics[sample] = static_cast<std::uint8_t>(std::clamp(amplitude, -128, 127));
    }
    return haptics;
}

inline SpeakerPcm speaker_frame(const CaptureBlock& input) {
    SpeakerPcm speaker;
    // The controller expects a 10 ms Opus frame alongside each 512 USB PCM
    // frames. Resample the speaker channels to 480 samples per frame.
    for (int frame = 0; frame < opus_frames; ++frame) {
        const int position = frame * capture_frames;
        const int base = position / opus_frames;
        const int fraction = position % opus_frames;
        for (int channel = 0; channel < speaker_channels; ++channel) {
            const int left = input[base * input_channels + channel];
            const int right = input[(base + 1) * input_channels + channel];
            speaker[frame * speaker_channels + channel] = static_cast<std::int16_t>(
                left + (right - left) * fraction / opus_frames);
        }
    }
    return speaker;
}

inline AudioReport audio_report(const HapticsFrame& haptics, const SpeakerFrame& speaker,
                                bool headphones, std::uint8_t audio_sequence) {
    // Single-frame layout from DS5Dongle v0.8.0. Byte 1 and the CRC are set
    // when writing. The clear low bit of byte 4 keeps the microphone inactive.
    AudioReport packet{};
    packet[0] = 0x36;
    packet[2] = 0x91;
    packet[3] = 7;
    packet[4] = 0xfe;
    std::fill_n(packet.begin() + 5, 5, 48);
    packet[10] = audio_sequence;
    packet[11] = 0x92;
    packet[12] = haptics.size();
    std::copy(haptics.begin(), haptics.end(), packet.begin() + 13);
    packet[77] = headphones ? 0x96 : 0x93;
    packet[78] = speaker.size();
    std::copy(speaker.begin(), speaker.end(), packet.begin() + 79);
    return packet;
}
} // namespace ds5_audio
