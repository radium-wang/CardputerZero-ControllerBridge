#pragma once

#include "BTHID.h"

#include <alsa/asoundlib.h>
#include <opus.h>

#include <stop_token>
#include <string>

class ALSARecord {
public:
    explicit ALSARecord(BTHID& bt) : bt(bt) {}
    ~ALSARecord();
    ALSARecord(const ALSARecord&) = delete;
    ALSARecord& operator=(const ALSARecord&) = delete;

    bool init(const std::string& device_override);
    int run(std::stop_token stop);

private:
    bool init_encoder();
    bool encode(const ds5_audio::SpeakerPcm& speaker, ds5_audio::SpeakerFrame& encoded);
    snd_pcm_t* pcm = nullptr;
    OpusEncoder* opus = nullptr;
    BTHID& bt;
};
