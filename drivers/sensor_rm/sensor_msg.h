/*
 * Message layout for the /dev/sensor test resource manager.
 *
 * This header is what the host extractor reads to derive the message formats
 * and field roles (build/extract_header.sh runs `qcc -E` on it). The
 * PATHFUZZ_HOST_EXTRACT guard below is not needed for that: it lets the host
 * unit tests compile the generated guards without the SDP headers. It is
 * written in the resmgr devctl idiom but is our own; it copies no QNX header.
 */
#ifndef SENSOR_MSG_H
#define SENSOR_MSG_H

#ifndef PATHFUZZ_HOST_EXTRACT
#include <stdint.h>
#include <devctl.h>
/* devctl command codes: direction + size encoded by the platform macros. */
#define DCMD_SENSOR_CONFIG  __DIOT(_DCMD_MISC, 0x51, struct sensor_config)
#define DCMD_SENSOR_READ    __DIOTF(_DCMD_MISC, 0x52, struct sensor_read)
#endif

/* Config written to the sensor: a byte count plus a trailing data region. The
 * handler must re-check `nbytes` against the data actually received; the
 * platform guidance says the message-supplied count is not trustworthy. */
struct sensor_config {
    uint16_t type;        /* message discriminator */
    uint16_t version;     /* plain scalar */
    uint32_t dcmd;        /* device command */
    uint32_t nbytes;      /* claimed length of data[] */
    uint32_t zero;        /* reserved, must be 0 */
    uint8_t  data[64];    /* variable region governed by nbytes */
};

/* A windowed read: offset + count into a sample ring. */
struct sensor_read {
    uint32_t sample_offset;  /* index into the ring */
    uint32_t sample_count;   /* number of samples requested */
    uint32_t sample_size;    /* bytes per sample */
    uint32_t reserved;       /* must be 0 */
};

#define SENSOR_CONFIG_TYPE    0x5343u   /* 'SC' */
#define SENSOR_CONFIG_VERSION 1u
#define SENSOR_RING_SAMPLES   16u

#endif /* SENSOR_MSG_H */
