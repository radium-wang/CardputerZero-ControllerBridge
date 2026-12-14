#include "USBGadget.h"

#include <cerrno>
#include <chrono>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <string_view>
#include <thread>

#include <fcntl.h>
#include <sys/file.h>
#include <sys/stat.h>
#include <sys/sysmacros.h>
#include <unistd.h>

namespace {
namespace fs = std::filesystem;
const fs::path gadgets = "/sys/kernel/config/usb_gadget";
const fs::path bridge = gadgets / "cardputerzero_ds5";
const fs::path config = bridge / "configs/c.1";
const fs::path language = bridge / "strings/0x409";
const fs::path hid = bridge / "functions/hid.usb0";
const fs::path audio = bridge / "functions/uac2.gs0";
constexpr char lock_path[] = "/run/cardputerzero-controllerbridge.lock";

bool error(const char* action, const fs::path& path) {
    const int saved = errno;
    std::cerr << action << " " << path << ": " << std::strerror(saved) << '\n';
    return false;
}

bool mkdir_one(const fs::path& path) {
    return mkdir(path.c_str(), 0755) == 0 || error("Cannot create", path);
}

bool write_attr(const fs::path& path, std::string_view bytes) {
    // configfs processes a complete attribute in a single write, including binary HID descriptors.
    const int fd = open(path.c_str(), O_WRONLY | O_CLOEXEC);
    if (fd < 0) return error("Cannot open", path);
    ssize_t n;
    do {
        n = write(fd, bytes.data(), bytes.size());
    } while (n < 0 && errno == EINTR);
    const int write_error = n < 0 ? errno : EIO;
    const int close_result = close(fd);
    if (n != static_cast<ssize_t>(bytes.size())) {
        errno = write_error;
        return error("Cannot write", path);
    }
    return close_result == 0 || error("Cannot close", path);
}

std::string read_attr(const fs::path& path) {
    std::ifstream file(path);
    std::string value;
    std::getline(file, value);
    return value;
}

bool link_function(const fs::path& function) {
    const auto link = config / function.filename();
    return symlink(function.c_str(), link.c_str()) == 0 || error("Cannot link", link);
}

bool remove_entry(const fs::path& path, bool directory) {
    const int result = directory ? rmdir(path.c_str()) : unlink(path.c_str());
    return result == 0 || errno == ENOENT || error("Cannot remove", path);
}

// The kernel creates the standard configfs groups and attributes. Only remove
// directories and function links our own gadget created. Other gadgets are never detached.
bool remove_bridge() {
    if (!read_attr(bridge / "UDC").empty() && !write_attr(bridge / "UDC", "\n")) return false;
    bool ok = true;
    for (const auto& function : {hid, audio}) {
        if (!remove_entry(config / function.filename(), false)) ok = false;
    }
    for (const auto& directory : {hid, audio, config, language, bridge}) {
        if (!remove_entry(directory, true)) ok = false;
    }
    return ok;
}

std::string choose_udc(const std::string& requested) {
    const fs::path udcs = "/sys/class/udc";
    if (!fs::is_directory(udcs) || fs::is_empty(udcs)) {
        std::cerr << "No USB device controller. Select Slave mode for USB-C2 and enable dwc2 peripheral mode.\n";
        return {};
    }
    for (const auto& entry : fs::directory_iterator(udcs)) {
        const std::string name = entry.path().filename();
        if (!requested.empty() && name != requested) continue;
        const auto driver = read_attr(entry.path() / "function");
        if (!driver.empty()) {
            std::cerr << "USB controller " << name << " is in use by " << driver
                      << ". Release it first. For factory ADB, pause the ADB services from the device or Wi-Fi SSH; see the USB-C2 section of the README.\n";
            continue;
        }
        return name;
    }
    std::cerr << "No available USB device controller matching "
              << (requested.empty() ? "(any)" : requested) << ".\n";
    return {};
}

std::string bridge_identity(const struct stat& st) {
    return std::to_string(st.st_dev) + ":" + std::to_string(st.st_ino);
}

bool register_owner(int lock_fd) {
    struct stat st{};
    if (stat(bridge.c_str(), &st) != 0) return error("Cannot identify", bridge);
    const auto marker = bridge_identity(st);
    return (ftruncate(lock_fd, 0) == 0 &&
            pwrite(lock_fd, marker.data(), marker.size(), 0) == static_cast<ssize_t>(marker.size()))
           || error("Cannot record gadget ownership in", lock_path);
}

enum class ExistingGadget { Attach, Recover };

bool handle_existing(int lock_fd, ExistingGadget action) {
    const bool recover = action == ExistingGadget::Recover;
    struct stat st{};
    if (lstat(bridge.c_str(), &st) != 0)
        return (recover && errno == ENOENT) || error("Cannot inspect", bridge);
    char marker[96];
    const auto n = pread(lock_fd, marker, sizeof(marker), 0);
    if (n < 0) return error("Cannot read", lock_path);
    if (!S_ISDIR(st.st_mode) || std::string_view(marker, static_cast<size_t>(n)) != bridge_identity(st)) {
        std::cerr << "A gadget already exists at " << bridge
                  << " without this bridge's ownership record. It has been left in place.\n";
        return false;
    }
    return !recover || remove_bridge();
}

std::string find_hid_device() {
    std::ifstream dev(hid / "dev");
    unsigned int dev_major, dev_minor;
    char separator;
    if (!(dev >> dev_major >> separator >> dev_minor) || separator != ':') {
        std::cerr << "Cannot resolve HID device number from " << hid / "dev" << ".\n";
        return {};
    }
    const auto device = "/dev/hidg" + std::to_string(dev_minor);
    struct stat st{};
    for (int attempt = 0; attempt < 100; ++attempt) {
        if (lstat(device.c_str(), &st) == 0 && S_ISCHR(st.st_mode) &&
            st.st_rdev == makedev(dev_major, dev_minor)) return device;
        std::this_thread::sleep_for(std::chrono::milliseconds(10));
    }
    std::cerr << "Timed out waiting for " << device << " (" << dev_major << ":" << dev_minor << ").\n";
    return {};
}
}  // namespace

USBGadget::~USBGadget() { destroy(); }

bool USBGadget::lock(bool read_only) {
    if (lock_fd >= 0) return false;
    const int flags = read_only ? O_RDONLY : O_CREAT | O_RDWR;
    lock_fd = open(lock_path, flags | O_NOFOLLOW | O_CLOEXEC, 0600);
    if (lock_fd < 0) return error("Cannot open", lock_path);
    if (flock(lock_fd, LOCK_EX | LOCK_NB) != 0) {
        error("Cannot lock", lock_path);
        destroy();
        return false;
    }
    return true;
}

// The short setup hook grants access only to the new gadget endpoint.
// configfs and the ownership record remain writable only by root.
bool USBGadget::prepare(uid_t user, const std::string& requested) {
    if (!user || user == static_cast<uid_t>(-1) || !create(requested)) return false;
    int fd = open(hid_path.c_str(), O_RDWR | O_NONBLOCK | O_NOFOLLOW | O_CLOEXEC);
    if (fd < 0) return error("Cannot open", hid_path);
    const bool ok = (fchown(fd, user, -1) == 0 || error("Cannot assign", hid_path)) &&
                    (fchmod(lock_fd, 0644) == 0 || error("Cannot grant read access to", lock_path));
    close(fd);
    if (ok) owns_gadget = false;  // ExecStopPost releases it even on startup failure.
    return ok;
}

bool USBGadget::attach() {
    if (!lock(true) || !handle_existing(lock_fd, ExistingGadget::Attach)) return false;
    hid_path = find_hid_device();
    return !hid_path.empty();
}

bool USBGadget::cleanup() {
    return lock(false) && handle_existing(lock_fd, ExistingGadget::Recover) && ftruncate(lock_fd, 0) == 0;
}

bool USBGadget::create(const std::string& requested) {
    if (owns_gadget) return true;
    if (!fs::is_directory(gadgets)) {
        std::cerr << "USB gadget configfs is unavailable at " << gadgets
                  << ". Check configfs and the libcomposite driver.\n";
        return false;
    }
    if (!lock(false)) return false;

    try {
        if (handle_existing(lock_fd, ExistingGadget::Recover)) {
            auto controller = choose_udc(requested);
            if (!controller.empty() && mkdir_one(bridge)) {
                owns_gadget = true;
                if (register_owner(lock_fd) && configure(controller)) {
                    hid_path = find_hid_device();
                    if (!hid_path.empty()) return true;
                }
            }
        }
    } catch (const fs::filesystem_error& e) {
        std::cerr << e.what() << '\n';
    }
    destroy();
    return false;
}

bool USBGadget::configure(const std::string& controller) {
    if (!write_attr(bridge / "idVendor", "0x054c") || !write_attr(bridge / "idProduct", "0x0ce6") ||
        !write_attr(bridge / "bcdDevice", "0x0100") || !write_attr(bridge / "bcdUSB", "0x0200") ||
        !mkdir_one(language) || !write_attr(language / "manufacturer", "Sony Interactive Entertainment") ||
        !write_attr(language / "product", "DualSense Wireless Controller") || !mkdir_one(config) ||
        !write_attr(config / "MaxPower", "500") || !write_attr(config / "bmAttributes", "0xC0"))
        return false;

    // From the gadget's perspective the host's four-channel speaker/haptic
    // stream is capture. There is no microphone return stream in this bridge.
    if (!mkdir_one(audio) || !write_attr(audio / "p_chmask", "0") ||
        !write_attr(audio / "c_chmask", "0x33") || !write_attr(audio / "c_ssize", "2") ||
        !write_attr(audio / "c_srate", "48000") ||
        !write_attr(audio / "function_name", "DualSense Wireless Controller"))
        return false;

    const std::string_view descriptor(reinterpret_cast<const char*>(desc_hid_report), sizeof(desc_hid_report));
    if (!mkdir_one(hid) || !write_attr(hid / "protocol", "0") || !write_attr(hid / "subclass", "0") ||
        // Linux f_hid stalls SET_REPORT if an interrupt OUT endpoint is enabled.
        !write_attr(hid / "report_length", "64") || !write_attr(hid / "no_out_endpoint", "1") ||
        !write_attr(hid / "report_desc", descriptor))
        return false;

    return link_function(audio) && link_function(hid) && write_attr(bridge / "UDC", controller);
}

void USBGadget::destroy() {
    if (owns_gadget) {
        if (remove_bridge()) {
            if (ftruncate(lock_fd, 0) != 0) error("Cannot clear", lock_path);
        }
        owns_gadget = false;
        hid_path.clear();
    }
    if (lock_fd >= 0) {
        close(lock_fd);
        lock_fd = -1;
    }
}
