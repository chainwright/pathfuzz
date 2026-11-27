/*
 * Message layout for the /dev/ring test resource manager (third demo driver).
 *
 * A sample ring: a producer inside the driver buffers up to RING_CAPACITY
 * samples, and a read is answered once at least `min_count` of them are
 * buffered. The interesting contract is "min_count <= RING_CAPACITY". It is an
 * upper bound on one field against a constant that lives in the driver, so the
 * struct layout does not show it; targets/ring_rm.json names it once.
 *
 * Read by the host extractor through `qcc -E`. The PATHFUZZ_HOST_EXTRACT
 * guard is only for the host unit tests, which compile the generated guards
 * without the SDP headers. Written for this project; it copies no QNX header.
 */
#ifndef RING_MSG_H
#define RING_MSG_H

#ifndef PATHFUZZ_HOST_EXTRACT
#include <stdint.h>
#include <devctl.h>
#define DCMD_RING_CONFIG  __DIOT(_DCMD_MISC, 0x71, struct ring_config)
#define DCMD_RING_READ    __DIOTF(_DCMD_MISC, 0x72, struct ring_read)
#endif

#define RING_CAPACITY        16u       /* samples the ring can hold */
#define RING_CONFIG_TYPE     0x5243u   /* bytes 'C','R' on the wire */
#define RING_CONFIG_VERSION  1u

/* Set how many buffered samples a read waits for. */
struct ring_config {
    uint16_t type;        /* message discriminator */
    uint16_t version;     /* plain scalar */
    uint32_t min_count;   /* a read is answered once this many samples are buffered */
    uint32_t zero;        /* reserved, must be 0 */
    uint32_t flags;       /* must be 0 */
};

/* Read the ring's state: how many samples are buffered, and the newest one. */
struct ring_read {
    uint32_t level;       /* reply: samples buffered now */
    uint32_t last_seq;    /* reply: sequence number of the newest sample */
    uint32_t reserved;    /* must be 0 */
    uint32_t flags;       /* must be 0 */
};

#endif /* RING_MSG_H */
