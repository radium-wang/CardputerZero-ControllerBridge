// Based on the Bluetooth bridge in awalol/DS5Dongle_linux.
#include "BTHID.h"

#include <algorithm>
#include <cerrno>
#include <cstring>
#include <filesystem>
#include <iostream>

#include <fcntl.h>
#include <linux/hidraw.h>
#include <linux/input.h>
#include <sys/ioctl.h>
#include <unistd.h>

namespace {
constexpr std::uint16_t sony_vendor = 0x054c;
constexpr std::uint16_t dualsense_product = 0x0ce6;
constexpr std::uint16_t edge_product = 0x0df2;
constexpr std::size_t bluetooth_input_size = 78;
constexpr std::size_t usb_state_size = 47;
constexpr std::size_t headphone_status_offset = 55;

std::uint32_t report_crc(std::uint8_t header, std::span<const std::uint8_t> body) {
    const auto update = [](std::uint32_t crc, std::uint8_t byte) {
        crc ^= byte;
        for (int bit = 0; bit < 8; ++bit) {
            crc = (crc >> 1) ^ (0xEDB88320u & (0u - (crc & 1u)));
        }
        return crc;
    };
    std::uint32_t crc = update(0xffffffffu, header);
    for (const auto byte : body) {
        crc = update(crc, byte);
    }
    return ~crc;
}

std::array<std::uint8_t, 4> checksum(std::uint8_t header,
                                     std::span<const std::uint8_t> report) {
    const auto crc = report_crc(header, report.first(report.size() - 4));
    return {
        static_cast<std::uint8_t>(crc),
        static_cast<std::uint8_t>(crc >> 8),
        static_cast<std::uint8_t>(crc >> 16),
        static_cast<std::uint8_t>(crc >> 24)
    };
}

int open_dualsense(const std::string& path, bool& found_edge) {
    const int candidate = open(path.c_str(), O_RDWR | O_NONBLOCK | O_CLOEXEC);
    if (candidate < 0) {
        return -errno;
    }

    hidraw_devinfo info{};
    int error = 0;
    if (ioctl(candidate, HIDIOCGRAWINFO, &info) < 0) {
        error = errno;
    } else if (info.bustype != BUS_BLUETOOTH || info.vendor != sony_vendor ||
               info.product != dualsense_product) {
        if (info.bustype == BUS_BLUETOOTH && info.vendor == sony_vendor &&
            info.product == edge_product) {
            found_edge = true;
        }
        error = ENODEV;
    }

    if (error != 0) {
        close(candidate);
        return -error;
    }
    return candidate;
}
} // namespace

BTHID::~BTHID() {
    if (fd >= 0) {
        close(fd);
    }
}

bool BTHID::init(const std::string& requested_path) {
    bool found_edge = false;
    std::string selected;
    if (!requested_path.empty()) {
        fd = open_dualsense(requested_path, found_edge);
        if (fd < 0 && !found_edge) {
            std::cerr << requested_path << " is not an accessible Bluetooth DualSense (054c:0ce6): "
                      << std::strerror(-fd) << '\n';
            return false;
        }
        selected = requested_path;
    } else {
        std::error_code error;
        std::filesystem::directory_iterator device("/sys/class/hidraw", error);
        const std::filesystem::directory_iterator end;
        for (; !error && device != end; device.increment(error)) {
            const auto path = (std::filesystem::path("/dev") / device->path().filename()).string();
            const int candidate = open_dualsense(path, found_edge);
            if (candidate < 0) {
                continue;
            }
            if (fd >= 0) {
                close(candidate);
                std::cerr << "Multiple Bluetooth DualSense controllers found (" << selected
                          << ", " << path << "). Select one with --hidraw PATH.\n";
                return false;
            }
            fd = candidate;
            selected = path;
        }
    }

    if (fd < 0) {
        if (found_edge) {
            std::cerr << "DualSense Edge detected. This bridge supports the standard DualSense only.\n";
        } else {
            std::cerr << "No Bluetooth DualSense (054c:0ce6) found. Pair and connect it to Linux first.\n";
        }
        return false;
    }
    std::cout << "Bluetooth DualSense opened at " << selected << '\n';
    return true;
}

int BTHID::receive(InputReport& report) {
    // Read beyond the size of the full input report to reject longer reports
    // rather than accidentally treating a truncated one as a valid 0x31.
    std::array<std::uint8_t, 1024> packet;
    const auto count = read(fd, packet.data(), packet.size());
    if (count < 0) {
        return -errno;
    }
    if (count == 0) {
        return -ENODEV;
    }
    if (count != bluetooth_input_size || packet.front() != 0x31) {
        return 0;
    }

    const auto full_report = std::span(packet).first(bluetooth_input_size);
    const auto expected_crc = checksum(0xa1, full_report);
    if (!std::equal(expected_crc.begin(), expected_crc.end(), full_report.end() - 4)) {
        return 0;
    }

    report.front() = 0x01;
    std::copy_n(packet.begin() + 2, report.size() - 1, report.begin() + 1);
    headphones_connected.store((packet[headphone_status_offset] & 0x01) != 0,
                               std::memory_order_relaxed);
    return 1;
}

int BTHID::send_output(std::span<std::uint8_t> report) {
    std::lock_guard lock(output_mutex);
    report[1] = static_cast<std::uint8_t>(report_sequence << 4);
    const auto crc = checksum(0xa2, report);
    std::copy(crc.begin(), crc.end(), report.end() - 4);
    const auto count = write(fd, report.data(), report.size());
    if (count < 0) {
        return -errno;
    }
    if (static_cast<std::size_t>(count) != report.size()) {
        return -EIO;
    }
    report_sequence = (report_sequence + 1) & 0x0f;
    return 0;
}

int BTHID::send_state(std::span<const std::uint8_t> data) {
    if (data.empty()) {
        return -EINVAL;
    }

    std::array<std::uint8_t, 78> packet{};
    packet[0] = 0x31;
    packet[2] = 0x10;
    std::copy_n(data.begin(), std::min(data.size(), usb_state_size), packet.begin() + 3);
    // Preserve the controller's speaker gain when the host updates AudioControl.
    if (packet[3] & 0x80) {
        packet[10] |= 0x08;
    }
    return send_output(packet);
}

int BTHID::send_audio(const ds5_audio::HapticsFrame& haptics, const ds5_audio::SpeakerFrame& speaker) {
    auto packet = ds5_audio::audio_report(haptics, speaker,
                                        headphones_connected.load(std::memory_order_relaxed),
                                        audio_sequence++);
    return send_output(packet);
}

int BTHID::send_feature_report(std::span<std::uint8_t> report) const {
    if (report.size() < 5 || report.size() > 64) {
        return -EINVAL;
    }
    const auto crc = checksum(0x53, report);
    std::copy(crc.begin(), crc.end(), report.end() - 4);
    const auto count = ioctl(fd, HIDIOCSFEATURE(report.size()), report.data());
    return count < 0 ? -errno : 0;
}

std::vector<std::uint8_t> BTHID::get_feature_report(std::uint8_t report_id,
                                                    std::size_t length) const {
    std::vector<std::uint8_t> report(length);
    report.front() = report_id;
    const auto count = ioctl(fd, HIDIOCGFEATURE(length), report.data());
    if (count <= 0 || static_cast<std::size_t>(count) != length || report.front() != report_id) {
        return {};
    }
    return report;
}
