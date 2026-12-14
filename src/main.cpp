#include "ALSARecord.h"
#include "BTHID.h"
#include "Melody.h"
#include "USBGadget.h"
#include "USBHID.h"

#include <algorithm>
#include <array>
#include <atomic>
#include <cerrno>
#include <charconv>
#include <chrono>
#include <csignal>
#include <cstddef>
#include <cstdlib>
#include <cstring>
#include <iostream>
#include <span>
#include <string>
#include <string_view>
#include <thread>
#include <vector>

#include <poll.h>
#include <sys/socket.h>
#include <sys/syscall.h>
#include <sys/un.h>
#include <unistd.h>

namespace {
struct Options {
    std::string hidraw;
    std::string alsa;
    std::string udc;
    std::string melody;
    bool probe = false;
};

using Clock = std::chrono::steady_clock;
constexpr auto input_period = std::chrono::milliseconds(4);
std::atomic<bool> stopping{false};
static_assert(std::atomic<bool>::is_always_lock_free);

void request_stop(int) {
    stopping.store(true, std::memory_order_relaxed);
}

void print_usage(std::ostream& output) {
    output << "Usage: controllerbridge [--probe | --melody left|right|both] [--hidraw PATH] [--alsa PCM] [--udc NAME]\n"
              "Connect a DualSense or DualSense Edge over Bluetooth. USB uses the standard DualSense profile.\n"
              "Without overrides, the bridge selects the controller, UAC2 capture PCM, "
              "and USB device controller automatically.\n"
              "Use ds5b start for the non-root relay.\n";
}

bool parse_options(int argc, char** argv, Options& options) {
    for (int i = 1; i < argc; ++i) {
        const std::string_view option = argv[i];
        std::string* value;
        if (option == "--probe") {
            options.probe = true;
            continue;
        }
        if (option == "--hidraw") {
            value = &options.hidraw;
        } else if (option == "--melody") {
            value = &options.melody;
        } else if (option == "--alsa") {
            value = &options.alsa;
        } else if (option == "--udc") {
            value = &options.udc;
        } else {
            std::cerr << "Unknown option: " << option << '\n';
            return false;
        }

        if (++i == argc || argv[i][0] == '\0' || std::string_view(argv[i]).starts_with("--")) {
            std::cerr << option << " requires a value.\n";
            return false;
        }
        *value = argv[i];
    }
    return options.melody.empty() || (!options.probe &&
           (options.melody == "left" || options.melody == "right" || options.melody == "both"));
}

bool notify_ready() {
    const auto* configured_socket = std::getenv("NOTIFY_SOCKET");
    if (configured_socket == nullptr || *configured_socket == '\0') {
        return true;
    }

    const std::string_view path(configured_socket);
    sockaddr_un address{};
    address.sun_family = AF_UNIX;
    const bool abstract = path.front() == '@';
    if ((!abstract && path.front() != '/') || path.size() >= sizeof(address.sun_path)) {
        std::cerr << "Invalid systemd notification socket address.\n";
        return false;
    }
    std::copy(path.begin(), path.end(), address.sun_path);
    if (abstract) {
        address.sun_path[0] = '\0';
    }

    const int fd = socket(AF_UNIX, SOCK_DGRAM | SOCK_CLOEXEC | SOCK_NONBLOCK, 0);
    if (fd < 0) {
        std::cerr << "Cannot open the systemd notification socket: " << std::strerror(errno) << '\n';
        return false;
    }
    constexpr std::string_view ready = "READY=1";
    const auto length = offsetof(sockaddr_un, sun_path) + path.size() + (abstract ? 0 : 1);
    const auto result = sendto(fd, ready.data(), ready.size(), MSG_NOSIGNAL,
                               reinterpret_cast<const sockaddr*>(&address), length);
    const int error = errno;
    close(fd);
    if (result < 0) {
        std::cerr << "Cannot notify systemd that the bridge is ready: " << std::strerror(error) << '\n';
        return false;
    }
    return true;
}

bool temporary_bluetooth_error(int status) {
    return status == -EAGAIN || status == -EINTR || status == -ENOBUFS;
}

bool forward_host_output(BTHID& bt, USBHID& usb, std::vector<std::uint8_t> report) {
    if (report.size() < 2) {
        return true;
    }
    if (report.front() == 0x02) {
        const int status = bt.send_state(std::span(report).subspan(1));
        if (status < 0 && !temporary_bluetooth_error(status)) {
            std::cerr << "Bluetooth controller output failed: " << std::strerror(-status) << '\n';
            return false;
        }
    } else if (report.front() == 0x80 && report.size() == 64) {
        const int status = bt.send_feature_report(report);
        if (status >= 0) {
            const auto reply = bt.get_feature_report(0x81, 64);
            if (!reply.empty() && usb.set_get_report(0x81, reply) < 0) {
                std::cerr << "Could not update USB feature report 0x81: " << std::strerror(errno) << '\n';
            }
        }
    }
    return true;
}

// The transient unit is launched by systemd, not by the UI directly. A pidfd
// stays bound to the original application even if Linux reuses its PID.
bool owner_exited(int fd) {
    if (fd < 0) return false;
    pollfd owner{fd, POLLIN, 0};
    return poll(&owner, 1, 0) != 0;
}

bool relay_reports(BTHID& bt, USBHID& usb, const std::atomic<int>& audio_status, int owner) {
    std::array<pollfd, 3> watched{{
        {bt.get_fd(), POLLIN, 0},
        {usb.get_fd(), POLLIN | POLLPRI, 0},
        {owner, POLLIN, 0}
    }};
    BTHID::InputReport latest{};
    latest[0] = 0x01;
    std::fill_n(latest.begin() + 1, 4, 0x80);
    latest[8] = 0x08;  // Neutral D-pad.
    latest[33] = latest[37] = 0x80;  // Both touch contacts inactive.
    auto next_input = Clock::now();

    while (!stopping.load(std::memory_order_relaxed) && audio_status.load() == 0) {
        const auto now = Clock::now();
        if (now >= next_input) {
            const auto count = usb.send(latest.data(), latest.size());
            if (count >= 0 && static_cast<std::size_t>(count) != latest.size()) {
                std::cerr << "Incomplete USB controller input report.\n";
                return false;
            }
            if (count < 0 && errno != EAGAIN && errno != ESHUTDOWN && errno != ENODEV &&
                errno != EPIPE && errno != ENOTCONN) {
                std::cerr << "USB controller input failed: " << std::strerror(errno) << '\n';
                return false;
            }
            // On a scheduling delay, send the latest state once and resume the
            // regular cadence without flooding USB with overdue reports.
            next_input += (1 + (now - next_input) / input_period) * input_period;
        }

        const auto wait = std::chrono::ceil<std::chrono::milliseconds>(next_input - Clock::now());
        if (poll(watched.data(), watched.size(), wait.count() > 0 ? wait.count() : 0) < 0) {
            if (errno == EINTR) {
                continue;
            }
            std::cerr << "Could not poll controller endpoints: " << std::strerror(errno) << '\n';
            return false;
        }

        if (watched[2].revents) return true;
        if (watched[0].revents & (POLLERR | POLLHUP | POLLNVAL)) {
            std::cerr << "Bluetooth controller disconnected. Reconnect it and restart the bridge.\n";
            return false;
        }
        if (watched[1].revents & (POLLERR | POLLHUP | POLLNVAL)) {
            std::cerr << "USB HID gadget endpoint is no longer available.\n";
            return false;
        }
        // f_hid signals a cache miss with POLLPRI, independently of OUT
        // reports. Never leave EP0 waiting for a Bluetooth round trip.
        if (watched[1].revents & POLLPRI) {
            const int id = usb.pending_report_id();
            if (id < 0 || usb.set_get_report(id, {static_cast<std::uint8_t>(id)}) < 0) {
                std::cerr << "Cannot complete USB GET_REPORT.\n";
                return false;
            }
            std::cerr << "USB GET_REPORT fallback for ID 0x" << std::hex << id << std::dec << '\n';
        }
        if (watched[2].revents) return true;
        if (watched[0].revents & POLLIN) {
            for (int reports = 0; reports < 32; ++reports) {
                const int status = bt.receive(latest);
                if (temporary_bluetooth_error(status)) {
                    break;
                }
                if (status < 0) {
                    std::cerr << "Bluetooth controller input ended: " << std::strerror(-status) << '\n';
                    return false;
                }
            }
        }
        if ((watched[1].revents & POLLIN) && !forward_host_output(bt, usb, usb.recv())) {
            return false;
        }
    }
    return audio_status.load() == 0;
}

struct FeatureReport {
    std::uint8_t id;
    std::size_t size;
    bool required;
};

constexpr std::array feature_reports{
    FeatureReport{0x09, 20, true},  // Pairing information/serial.
    FeatureReport{0x20, 64, true},  // Firmware version.
    FeatureReport{0x05, 41, true},  // Motion-sensor calibration.
    FeatureReport{0x22, 64, false}  // Hardware information.
};

// Send to the selected grip(s). Never bind USB or play through the speaker.
int play_melody(BTHID& bt, twinkle::Grip grip, int owner) {
    const std::array<std::uint8_t, 47> neutral{};
    if (bt.send_state(neutral) < 0) return 1;
    std::this_thread::sleep_for(std::chrono::milliseconds(100));
    auto origin = Clock::now();
    constexpr int samples = ds5_audio::HapticsFrame{}.size();
    static_assert(twinkle::length % samples == 0);
    int sent = 0;
    for (int pos = 0; !stopping && pos < twinkle::length; pos += samples) {
        const auto due = origin + std::chrono::microseconds(pos * 1000000LL / twinkle::rate);
        std::this_thread::sleep_until(due);
        if (Clock::now() - due > std::chrono::milliseconds(12)) origin += Clock::now() - due;
        if (owner_exited(owner)) { stopping.store(true); break; }
        const int status = bt.send_haptics(twinkle::frame(pos, grip),
                                           twinkle::frame(pos + samples / 2, grip));
        if (status < 0 && !temporary_bluetooth_error(status)) {
            std::cerr << "Haptics failed at sample " << pos << ": " << std::strerror(-status) << '\n';
            return 1;
        }
        if (status >= 0) ++sent;
    }
    if (!stopping) std::this_thread::sleep_until(origin +
        std::chrono::microseconds(twinkle::length * 1000000LL / twinkle::rate));
    const int result = bt.send_state(neutral);
    std::cout << "Haptics packets sent: " << sent << '\n';
    return result >= 0 && (stopping || sent == twinkle::length / samples) ? 0 : 1;
}

int run(const Options& options, int owner) {
    BTHID bt;
    if (!bt.init(options.hidraw)) {
        return 1;
    }

    if (options.melody == "both") return play_melody(bt, twinkle::Grip::both, owner);
    if (options.melody == "left") return play_melody(bt, twinkle::Grip::left, owner);
    if (options.melody == "right") return play_melody(bt, twinkle::Grip::right, owner);
    std::array<std::vector<std::uint8_t>, feature_reports.size()> cached_reports;
    for (std::size_t i = 0; i < feature_reports.size(); ++i) {
        const auto [id, size, required] = feature_reports[i];
        cached_reports[i] = bt.get_feature_report(id, size);
        if (stopping.load(std::memory_order_relaxed) || owner_exited(owner)) {
            return 0;
        }
        if (required && cached_reports[i].empty()) {
            std::cerr << "Could not read required DualSense feature report 0x" << std::hex
                      << static_cast<int>(id) << std::dec << ". Check the Bluetooth connection.\n";
            return 1;
        }
    }

    if (options.probe) {
        // Probe only the local input path. Do not create a gadget or send any effects.
        BTHID::InputReport input{};
        pollfd fd{bt.get_fd(), POLLIN, 0};
        const auto deadline = Clock::now() + std::chrono::seconds(3);
        while (!stopping && Clock::now() < deadline) {
            if (poll(&fd, 1, 100) <= 0) continue;
            const int status = bt.receive(input);
            if (status < 0) break;
            if (status == 1 && input.front() == 0x01) {
                std::cout << "Pairing, firmware, calibration and Bluetooth input validated. USB unchanged.\n";
                return 0;
            }
        }
        std::cerr << "No valid Bluetooth input report.\n";
        return 1;
    }

    // Close the PCM and HID handles before USBGadget unbinds the device.
    USBGadget gadget;
    USBHID usb;
    ALSARecord recorder(bt);
    const bool ready = geteuid() == 0 ? gadget.create(options.udc) : gadget.attach();
    if (!ready || usb.init(gadget.hid_device()) != 0) {
        return 1;
    }
    // macOS requests the 41-byte pairing features on a wired connection.
    // Pairing belongs to Zero. Return empty bodies, never the radio's keys.
    for (const std::uint8_t id : {0x0b, 0x0c}) {
        std::vector<std::uint8_t> reply(42);
        reply[0] = id;
        if (usb.set_get_report(id, reply) < 0) {
            std::cerr << "Cannot register USB pairing feature response.\n";
            return 1;
        }
    }
    for (const auto& report : cached_reports) {
        if (!report.empty() && usb.set_get_report(report.front(), report) < 0) {
            std::cerr << "Cannot register USB feature reports: " << std::strerror(errno) << ". "
                         "The running Linux f_hid driver must support GADGET_HID_WRITE_GET_REPORT.\n";
            return 1;
        }
    }
    if (!recorder.init(options.alsa)) {
        return 1;
    }

    if (stopping.load(std::memory_order_relaxed) || owner_exited(owner)) {
        return 0;
    }
    std::array<std::uint8_t, 47> initial_state{};
    initial_state[0] = 0xb0;  // Headphone volume, speaker volume and audio control.
    initial_state[4] = initial_state[5] = 0x7f;
    initial_state[7] = 0x08;  // Keep noise cancellation enabled.
    const int status = bt.send_state(initial_state);
    if (status < 0) {
        std::cerr << "Could not initialize DualSense audio controls: " << std::strerror(-status) << '\n';
        return 1;
    }

    std::atomic<int> audio_status{0};
    std::jthread audio([&](std::stop_token stop) { audio_status.store(recorder.run(stop)); });
    if (!notify_ready()) {
        return 1;
    }
    std::cout << "Controller Bridge running. Press Ctrl-C to stop." << std::endl;

    const bool success = relay_reports(bt, usb, audio_status, owner);
    audio.request_stop();
    audio.join();

    std::array<std::uint8_t, 47> neutral_output{};
    neutral_output[0] = 0x0f;  // Clear legacy rumble and both adaptive triggers.
    neutral_output[10] = neutral_output[21] = 0x05;  // Release both adaptive triggers explicitly.
    neutral_output[38] = 0x04;  // Clear rumble on firmware using the newer mode.
    bt.send_state(neutral_output);
    return success && audio_status.load() == 0 ? 0 : 1;
}
} // namespace

int main(int argc, char** argv) {
    // The two systemd hooks never open Bluetooth, parse reports or run the relay.
    if (geteuid() == 0 && argc == 2 && std::string_view(argv[1]) == "--release-usb") {
        return USBGadget{}.cleanup() ? 0 : 1;
    }
    if (geteuid() == 0 && (argc == 3 || argc == 4) && std::string_view(argv[1]) == "--prepare-usb") {
        uid_t uid{};
        const std::string_view value(argv[2]);
        const auto end = value.data() + value.size();
        const auto result = std::from_chars(value.data(), end, uid);
        if (result.ec != std::errc{} || result.ptr != end || uid == 0 || uid == static_cast<uid_t>(-1))
            return 2;
        return USBGadget{}.prepare(uid, argc == 4 ? argv[3] : "") ? 0 : 1;
    }
    if (argc == 2 && (std::string_view(argv[1]) == "--help" || std::string_view(argv[1]) == "-h")) {
        print_usage(std::cout);
        return 0;
    }
    Options options;
    if (!parse_options(argc, argv, options)) {
        print_usage(std::cerr);
        return 2;
    }

    // Do not restart a blocking Bluetooth feature ioctl after a stop signal.
    struct sigaction stop_action{};
    stop_action.sa_handler = request_stop;
    sigemptyset(&stop_action.sa_mask);
    for (const int signal : {SIGINT, SIGTERM, SIGHUP}) {
        if (sigaction(signal, &stop_action, nullptr) < 0) {
            std::cerr << "Cannot install signal handler: " << std::strerror(errno) << '\n';
            return 1;
        }
    }
    int owner = -1;
    if (const char* raw = std::getenv("DS5B_OWNER_PID")) {
        pid_t pid{};
        const auto end = raw + std::strlen(raw);
        const auto parsed = std::from_chars(raw, end, pid);
        if (parsed.ec != std::errc{} || parsed.ptr != end || pid <= 1 || pid == getpid()) return 2;
        owner = static_cast<int>(syscall(SYS_pidfd_open, pid, 0));
        if (owner < 0 || owner_exited(owner)) {
            std::cerr << "Controller Bridge session is no longer available.\n";
            return 1;
        }
    }
    const int result = run(options, owner);
    if (owner >= 0) close(owner);
    return result;
}
