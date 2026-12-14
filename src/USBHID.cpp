#include "USBHID.h"

#include <algorithm>
#include <cerrno>
#include <cstring>
#include <fcntl.h>
#include <iostream>
#include <sys/ioctl.h>
#include <unistd.h>
#if __has_include(<linux/usb/g_hid.h>)
#include <linux/usb/g_hid.h>
#endif

#ifndef GADGET_HID_WRITE_GET_REPORT
// Linux UAPI linux/usb/g_hid.h. Older build sysroots omit this ABI even
// when the target's running f_hid driver supports cached feature reports.
struct usb_hidg_report {
    uint8_t report_id;
    uint8_t userspace_req;
    uint16_t length;
    uint8_t data[64];
    uint8_t padding[4];
};
#define GADGET_HID_WRITE_GET_REPORT _IOW('g', 0x42, struct usb_hidg_report)
#endif
#ifndef GADGET_HID_READ_GET_REPORT_ID
#define GADGET_HID_READ_GET_REPORT_ID _IOR('g', 0x41, uint8_t)
#endif
static_assert(sizeof(usb_hidg_report) == 72);

USBHID::~USBHID() {
    if (fd >= 0) close(fd);
}

int USBHID::init(const std::string& path) {
    if (fd >= 0) close(fd);
    fd = open(path.c_str(), O_RDWR | O_CLOEXEC | O_NONBLOCK);
    if (fd < 0)
        std::cerr << "Cannot open gadget HID endpoint " << path << ": " << std::strerror(errno) << '\n';
    return fd < 0 ? -1 : 0;
}

ssize_t USBHID::send(const uint8_t* data, size_t size) const {
    ssize_t result;
    do {
        result = write(fd, data, size);
    } while (result < 0 && errno == EINTR);
    return result;
}

std::vector<uint8_t> USBHID::recv() const {
    std::vector<uint8_t> data(64);
    ssize_t size;
    do {
        size = read(fd, data.data(), data.size());
    } while (size < 0 && errno == EINTR);
    if (size <= 0) return {};
    data.resize(static_cast<size_t>(size));
    return data;
}

int USBHID::pending_report_id() const {
    uint8_t id{};
    int rc;
    do {
        rc = ioctl(fd, GADGET_HID_READ_GET_REPORT_ID, &id);
    } while (rc < 0 && errno == EINTR);
    return rc < 0 ? -errno : id;
}

ssize_t USBHID::set_get_report(uint8_t report_id, const std::vector<uint8_t>& data) const {
    usb_hidg_report report{};
    if (data.empty() || data.size() > sizeof(report.data) || data.front() != report_id) {
        errno = EINVAL;
        return -1;
    }
    report.report_id = report_id;
    report.length = static_cast<uint16_t>(data.size());
    std::copy(data.begin(), data.end(), report.data);
    int result;
    do {
        result = ioctl(fd, GADGET_HID_WRITE_GET_REPORT, &report);
    } while (result < 0 && errno == EINTR);
    return result;
}
