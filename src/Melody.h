#pragma once

#include "AudioFrames.h"
#include <cmath>
#include <numbers>
#include <string_view>

namespace twinkle {
// One beat per character. A dash sustains the preceding note.
inline constexpr std::string_view score = "1155665-4433221-5544332-5544332-1155665-4433221-";
inline constexpr double hz[] = {0, 130.81, 146.83, 164.81, 174.61, 196, 220};
inline constexpr int rate = ds5_audio::usb_sample_rate / ds5_audio::haptics_ratio;
inline constexpr int beat = 14 * 64;  // Whole double-frame packets, ~299 ms.
inline constexpr int length = beat * score.size();

enum class Grip { left, right, both };
inline constexpr double amplitude = 85.0 * 1.5;

inline int sample(int position) {
    if (position < 0 || position >= length) return 0;
    auto index = position / beat;
    if (score[index] == '-') --index;
    const int offset = position - index * beat;
    const int duration = index + 1 < static_cast<int>(score.size()) && score[index + 1] == '-'
        ? beat * 2 : beat;
    // Separate repeated notes and fade both edges to avoid clicks.
    const int remaining = duration - offset - 102;
    if (remaining <= 0) return 0;
    const double gain = std::min({1.0, offset / 38.0, remaining / 55.0});
    const double phase = 2 * std::numbers::pi * hz[score[index] - '0'] * offset / rate;
    // Bound both polarities before packing signed 8-bit haptics.
    return static_cast<int>(std::clamp(std::lround(amplitude * gain * std::sin(phase)), -127L, 127L));
}

inline ds5_audio::HapticsFrame frame(int position, Grip grip) {
    ds5_audio::HapticsFrame result{};
    for (int i = 0; i < static_cast<int>(result.size()) / 2; ++i) {
        const auto value = static_cast<std::uint8_t>(sample(position + i));
        if (grip != Grip::right) result[2 * i] = value;
        if (grip != Grip::left) result[2 * i + 1] = value;
    }
    return result;
}
}  // namespace twinkle
