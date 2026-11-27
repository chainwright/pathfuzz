/*
 * A header the way a supplier would deliver it: it includes SDP headers
 * unconditionally and was not written for this tool. Our own invention, for
 * the live extract check (build/extract_check.sh); it copies no vendor header.
 */
#ifndef AMP_MSG_H
#define AMP_MSG_H

#include <stdint.h>
#include <sys/types.h>
#include <devctl.h>

#define AMP_CHANNELS 4

enum amp_mode { AMP_MUTE, AMP_STEREO, AMP_BRIDGE };

struct amp_gain {
    uint16_t channel;
    int16_t  db_tenths;
};

struct amp_set_filter {
    pid_t    owner;                    /* a system typedef */
    uint16_t extent;                   /* bytes of `u` that are meant */
    enum amp_mode mode;
    union {
        uint8_t raw[24];
        struct { uint32_t freq_hz; uint32_t q_milli; uint64_t stamp; } biquad;
    } u;
    struct amp_gain gains[AMP_CHANNELS];
    off_t    position;
};

struct amp_status {
    uint32_t flags;
    union { uint32_t word; uint8_t bytes[4]; };
    uint64_t uptime_ns;
};

#define DCMD_AMP_SET_FILTER  __DIOT(_DCMD_MISC, 0x61, struct amp_set_filter)
#define DCMD_AMP_STATUS      __DIOF(_DCMD_MISC, 0x62, struct amp_status)

#endif
