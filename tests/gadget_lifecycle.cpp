// Build on Linux from the repository root:
// c++ -std=c++20 -pthread -Isrc tests/gadget_lifecycle.cpp src/{USBGadget,USBHID}.cpp -o /tmp/test-ds5-gadget
// In a disposable VM: modprobe usbip-vudc && modprobe libcomposite && sudo /tmp/test-ds5-gadget usbip-vudc.0
// configfs must be mounted. This test needs a virtual UDC with isochronous endpoints.
#include "USBGadget.h"
#include "USBHID.h"

#include <algorithm>
#include <cctype>
#include <cerrno>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <string>
#include <sys/stat.h>
#include <sys/wait.h>
#include <unistd.h>

namespace fs = std::filesystem;
const fs::path root = "/sys/kernel/config/usb_gadget";
const fs::path bridge = root / "cardputerzero_ds5";

static void check(bool condition, const char* message) {
    if (!condition) throw std::runtime_error(message);
}

static std::string value(const fs::path& path) {
    std::ifstream file(path);
    check(file.is_open(), "could not open configfs/sysfs attribute");
    std::string result;
    std::getline(file, result);
    return result;
}

static void put(const fs::path& path, const std::string& contents) {
    std::ofstream out(path);
    out.write(contents.data(), static_cast<std::streamsize>(contents.size()));
    out.close();
    check(out.good(), "could not write configfs attribute");
}

// A HID gadget belonging to the test acts as an unrelated service. Its node
// exists before the bridge's, exercising both occupied UDC and dynamic numbering.
class Fixture {
public:
    Fixture() : path(root / ("cz_ds5_fixture_" + std::to_string(getpid()))) {
        check(fs::create_directory(path), "fixture path already in use");
    }
    ~Fixture() {
        std::error_code ec;
        if (!attached.empty()) {
            std::ifstream in(path / "UDC");
            std::string current;
            std::getline(in, current);
            if (current != attached) return;
            std::ofstream out(path / "UDC");
            out << '\n';
        }
        fs::remove(path / "configs/c.1/hid.test", ec);
        fs::remove(path / "configs/c.1", ec);
        fs::remove(path / "functions/hid.test", ec);
        fs::remove(path, ec);
    }
    void configure() {
        put(path / "idVendor", "0x1d6b");
        put(path / "idProduct", "0x0104");
        fs::create_directory(path / "configs/c.1");
        const auto function = path / "functions/hid.test";
        fs::create_directory(function);
        put(function / "report_length", "1");
        const unsigned char descriptor[] = {
            0x05, 0x01, 0x09, 0x05, 0xa1, 0x01, 0x05, 0x09, 0x19, 0x01,
            0x29, 0x08, 0x15, 0x00, 0x25, 0x01, 0x75, 0x01, 0x95, 0x08, 0x81, 0x02, 0xc0
        };
        put(function / "report_desc", {reinterpret_cast<const char*>(descriptor), sizeof(descriptor)});
        fs::create_symlink(function, path / "configs/c.1/hid.test");
    }
    void bind(const std::string& udc) {
        put(path / "UDC", udc);
        attached = udc;
    }
    void detach() {
        check(value(path / "UDC") == attached, "fixture binding changed unexpectedly");
        put(path / "UDC", "\n");
        attached.clear();
    }
    fs::path path;
    std::string attached;
};

static void run(const std::string& name) {
    const std::string prefix = "usbip-vudc.";
    check(name.starts_with(prefix) && name.size() > prefix.size() &&
          std::all_of(name.begin()+prefix.size(), name.end(), [](unsigned char c){ return std::isdigit(c); }),
          "only usbip-vudc.N accepted");
    const auto udc = fs::path("/sys/class/udc") / name;
    check(fs::canonical(udc / "device/driver").filename() == "usbip-vudc", "UDC is not the USB/IP virtual driver");
    check(value(udc / "function").empty(), "virtual UDC already occupied");
    check(!fs::exists(bridge), "reserved gadget path already exists; refusing to disturb it");

    Fixture fixture;
    fixture.configure();
    fixture.bind(name);
    {
        USBGadget gadget;
        check(!gadget.create(name), "occupied UDC unexpectedly accepted");
        check(value(fixture.path / "UDC") == name, "unrelated gadget was detached");
        check(!fs::exists(bridge), "partial configuration left behind");
    }
    fixture.detach();  // function still owns its HID minor
    const auto child = fork();
    check(child >= 0, "fork failed");
    if (child == 0) {
        USBGadget orphan;
        _exit(orphan.create(name) ? 0 : 1);  // simulate a crash, skipping destructors
    }
    int status = 0;
    check(waitpid(child, &status, 0) == child && WIFEXITED(status) && WEXITSTATUS(status) == 0,
          "could not create initial gadget");
    check(value(bridge / "UDC") == name, "missing simulated crash state");
    {
        USBGadget owner;
        check(owner.create(name), "could not recover the crashed instance");
        USBGadget other;
        check(!other.create(name), "two instances claimed the same gadget");
        check(value(bridge / "UDC") == name, "second instance detached the first");
        check(value(bridge / "functions/hid.usb0/dev") != value(fixture.path / "functions/hid.test/dev"),
              "the bridge resolved an unrelated HID function");
        check(std::stoul(value(bridge / "functions/uac2.gs0/c_chmask"), nullptr, 0) == 0x33,
              "incorrect USB audio channel mask");
        USBHID reports;
        check(reports.init(owner.hid_device()) == 0, "unable to open owned HID interface");
        check(reports.set_get_report(0x09, {0x09, 0, 0, 0}) == 0, "GET_REPORT ioctl unavailable");
        check(reports.set_get_report(0x09, std::vector<uint8_t>(65, 0x09)) < 0 && errno == EINVAL,
              "oversized cached report accepted");
    }
    check(!fs::exists(bridge), "owned gadget remained after clean shutdown");
    check(fs::exists(fixture.path / "functions/hid.test/dev"), "unrelated function disappeared");
}

int main(int argc, char** argv) {
    try {
        check(argc == 2, "pass the name of an idle USB/IP virtual UDC");
        run(argv[1]);
        std::cout << "USB gadget ownership, restart and HID ioctl checks passed\n";
        return 0;
    } catch (const std::exception& e) {
        std::cerr << "gadget lifecycle test: " << e.what() << '\n';
        return 1;
    }
}
