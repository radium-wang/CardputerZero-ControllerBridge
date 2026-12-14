#pragma once

#include <cstdint>
#include <string>
#include <sys/types.h>
#include <vector>

class USBHID {
public:
    USBHID() = default;
    ~USBHID();
    USBHID(const USBHID&) = delete;
    USBHID& operator=(const USBHID&) = delete;

    int init(const std::string& path);
    int get_fd() const { return fd; }
    ssize_t send(const uint8_t* data, size_t size) const;
    std::vector<uint8_t> recv() const;
    int pending_report_id() const;
    ssize_t set_get_report(uint8_t report_id, const std::vector<uint8_t>& data) const;

private:
    int fd = -1;
};
