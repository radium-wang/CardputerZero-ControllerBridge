#pragma once

#include "AudioFrames.h"

#include <array>
#include <atomic>
#include <cstddef>
#include <cstdint>
#include <mutex>
#include <span>
#include <string>
#include <vector>

class BTHID {
public:
    using InputReport = std::array<std::uint8_t, 64>;

    BTHID() = default;
    ~BTHID();
    BTHID(const BTHID&) = delete;
    BTHID& operator=(const BTHID&) = delete;

    bool init(const std::string& requested_path);
    int get_fd() const { return fd; }

    // 1 for a new full report, 0 for an unused report, or negative errno.
    int receive(InputReport& report);
    int send_state(std::span<const std::uint8_t> data);
    int send_audio(const ds5_audio::HapticsFrame& haptics, const ds5_audio::SpeakerFrame& speaker);
    int send_haptics(const ds5_audio::HapticsFrame& first, const ds5_audio::HapticsFrame& second);
    int send_feature_report(std::span<std::uint8_t> report) const;
    std::vector<std::uint8_t> get_feature_report(std::uint8_t report_id,
                                                 std::size_t length) const;

private:
    int send_output(std::span<std::uint8_t> report);
    int fd = -1;
    std::atomic<bool> headphones_connected{false};
    std::mutex output_mutex;
    std::uint8_t report_sequence = 0;
    std::uint8_t audio_sequence = 0;
};
