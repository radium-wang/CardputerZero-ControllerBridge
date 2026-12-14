#pragma once

#include "AudioFrames.h"
#include <cmath>
#include <numbers>
#include <string_view>

namespace twinkle {
// One beat per character. A dash sustains the preceding note.
inline constexpr std::string_view score = "1155665-4433221-5544332-5544332-1155665-4433221-";
inline constexpr double hz[] = {0, 130.813, 146.832, 164.814, 174.614, 195.998, 220.0};
inline constexpr int rate = ds5_audio::usb_sample_rate / ds5_audio::haptics_ratio;
inline constexpr int beat = rate * 3 / 10;
inline constexpr int length = beat * score.size();

inline int sample(int position) {
    if (position < 0 || position >= length) return 0;
    auto index = position / beat;
    if (score[index] == '-') --index;
    const int offset = position - index * beat;
    const int duration = index + 1 < static_cast<int>(score.size()) && score[index + 1] == '-'
        ? beat * 2 : beat;
    // Separate repeated notes and fade both edges to avoid clicks.
    const int remaining = duration - offset - 95;
    if (remaining <= 0) return 0;
    const double gain = std::min({1.0, offset / 36.0, remaining / 72.0});
    return std::lround(55 * gain * std::sin(2 * std::numbers::pi * hz[score[index] - '0'] * offset / rate));
}

inline ds5_audio::HapticsFrame frame(int position, int side) {
    ds5_audio::HapticsFrame result{};
    for (int i = 0; i < static_cast<int>(result.size()) / 2; ++i)
        result[2 * i + side] = static_cast<std::uint8_t>(sample(position + i));
    return result;
}
}  // namespace twinkle
