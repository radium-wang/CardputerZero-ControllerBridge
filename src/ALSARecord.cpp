// Based on the ALSA capture in awalol/DS5Dongle_linux.
#include "ALSARecord.h"

#include <cerrno>
#include <chrono>
#include <cstring>
#include <iostream>
#include <optional>
#include <thread>

namespace {
std::optional<std::string> find_gadget_pcm() {
    std::string device;
    int card = -1;
    while (snd_card_next(&card) >= 0 && card >= 0) {
        const std::string control_device = "hw:" + std::to_string(card);
        snd_ctl_t* control;
        if (snd_ctl_open(&control, control_device.c_str(), 0) < 0) {
            continue;
        }
        snd_ctl_card_info_t* info;
        snd_ctl_card_info_alloca(&info);
        const bool is_gadget = snd_ctl_card_info(control, info) >= 0 &&
                               std::strcmp(snd_ctl_card_info_get_driver(info), "UAC2_Gadget") == 0;
        snd_ctl_close(control);
        if (is_gadget) {
            if (!device.empty()) {
                std::cerr << "Multiple UAC2 gadget ALSA cards found. Select one with --alsa PCM.\n";
                return std::nullopt;
            }
            device = control_device + ",0";
        }
    }
    return device;
}

} // namespace

ALSARecord::~ALSARecord() {
    if (opus != nullptr) {
        opus_encoder_destroy(opus);
    }
    if (pcm != nullptr) {
        snd_pcm_close(pcm);
    }
}

bool ALSARecord::init(const std::string& device_override) {
    // The HID node can be ready before udev grants access to the UAC2
    // control and capture nodes. Retry discovery only for transient errors.
    std::string device = device_override;
    const auto deadline = std::chrono::steady_clock::now() + std::chrono::seconds(2);
    int status;
    for (;;) {
        if (device_override.empty()) {
            auto found = find_gadget_pcm();
            if (!found) return false;  // Multiple gadgets, never guess.
            device = *found;
        }
        status = device.empty() ? -ENOENT :
            snd_pcm_open(&pcm, device.c_str(), SND_PCM_STREAM_CAPTURE, SND_PCM_NONBLOCK);
        if (!device_override.empty() || (status != -ENOENT && status != -ENODEV && status != -EACCES) ||
            std::chrono::steady_clock::now() >= deadline) break;
        std::this_thread::sleep_for(std::chrono::milliseconds(40));
    }
    if (device.empty()) {
        std::cerr << "UAC2 capture card unavailable after 2 seconds. Check permissions or --alsa PCM.\n";
        return false;
    }
    if (status >= 0) {
        status = snd_pcm_set_params(pcm, SND_PCM_FORMAT_S16_LE, SND_PCM_ACCESS_RW_INTERLEAVED,
                                    ds5_audio::input_channels, ds5_audio::usb_sample_rate, 0, 40000);
    }
    if (status >= 0) {
        status = snd_pcm_start(pcm);
    }
    if (status < 0) {
        std::cerr << "Cannot start 4-channel, 48 kHz, 16-bit capture on " << device
                  << ": " << snd_strerror(status) << '\n';
        return false;
    }

    std::cout << "USB playback capture ready on " << device << '\n';
    return init_encoder();
}

bool ALSARecord::init_encoder() {
    int status;
    opus = opus_encoder_create(ds5_audio::usb_sample_rate, ds5_audio::speaker_channels, OPUS_APPLICATION_RESTRICTED_LOWDELAY,
                               &status);
    if (status == OPUS_OK) {
        status = opus_encoder_ctl(opus, OPUS_SET_BITRATE(200 * 8 * 100));
    }
    if (status == OPUS_OK) {
        status = opus_encoder_ctl(opus, OPUS_SET_VBR(0));
    }
    if (status != OPUS_OK) {
        std::cerr << "Cannot set up the Opus audio encoder: " << opus_strerror(status) << '\n';
        return false;
    }
    return true;
}

bool ALSARecord::encode(const ds5_audio::SpeakerPcm& speaker, ds5_audio::SpeakerFrame& encoded) {
    return opus_encode(opus, speaker.data(), ds5_audio::opus_frames, encoded.data(), encoded.size())
           == static_cast<int>(encoded.size());
}

int ALSARecord::run(std::stop_token stop) {
    ds5_audio::CaptureBlock input;
    std::size_t frames = 0;
    while (!stop.stop_requested()) {
        int status = snd_pcm_wait(pcm, 50);
        if (status == 0) {
            frames = 0;
            continue;
        }
        if (status > 0) {
            status = static_cast<int>(snd_pcm_readi(pcm, input.data() + frames * ds5_audio::input_channels,
                                                    ds5_audio::capture_frames - frames));
        }
        if (status == -EAGAIN || status == -EINTR || status == 0) {
            continue;
        }
        if (status == -EPIPE || status == -ESTRPIPE) {
            frames = 0;
            status = snd_pcm_prepare(pcm);
            if (status >= 0) {
                status = snd_pcm_start(pcm);
            }
            if (status >= 0) {
                continue;
            }
        }
        if (status < 0) {
            std::cerr << "USB playback capture failed: " << snd_strerror(status) << '\n';
            return status;
        }

        frames += status;
        if (frames != ds5_audio::capture_frames) {
            continue;
        }
        frames = 0;

        const auto speaker = ds5_audio::speaker_frame(input);
        ds5_audio::SpeakerFrame encoded{};
        if (!encode(speaker, encoded)) {
            std::cerr << "Cannot encode a complete Opus audio frame.\n";
            return -EIO;
        }

        status = bt.send_audio(ds5_audio::haptics_frame(input), encoded);
        if (status < 0 && status != -EAGAIN && status != -EINTR && status != -ENOBUFS) {
            std::cerr << "Bluetooth audio output failed: " << std::strerror(-status) << '\n';
            return status;
        }
    }
    return 0;
}
