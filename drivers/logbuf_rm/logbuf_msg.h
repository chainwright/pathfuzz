/*
 * Message layout for the /dev/logbuf test resource manager (second demo driver).
 *
 * A small record store: a client puts a record of `nbytes` bytes at `offset`
 * inside a fixed-size store. The interesting contract is the window
 * "offset + nbytes <= LOGBUF_CAPACITY". It is not visible in the struct layout
 * (the store lives in the driver), so targets/logbuf_rm.json names it once.
 *
 * Read by the host extractor through `qcc -E`. The PATHFUZZ_HOST_EXTRACT
 * guard is only for the host unit tests, which compile the generated guards
 * without the SDP headers. Written for this project; it copies no QNX header.
 */
#ifndef LOGBUF_MSG_H
#define LOGBUF_MSG_H

#ifndef PATHFUZZ_HOST_EXTRACT
#include <stdint.h>
#include <devctl.h>
#define DCMD_LOGBUF_PUT   __DIOT(_DCMD_MISC, 0x61, struct logbuf_put)
#define DCMD_LOGBUF_STAT  __DIOTF(_DCMD_MISC, 0x62, struct logbuf_stat)
#endif

#define LOGBUF_CAPACITY     256u      /* bytes in the driver's record store */
#define LOGBUF_PUT_TYPE     0x504cu   /* 'LP' */
#define LOGBUF_PUT_VERSION  1u

/* Put one record into the store. */
struct logbuf_put {
    uint16_t type;        /* message discriminator */
    uint16_t version;     /* plain scalar */
    uint32_t offset;      /* where in the store the record starts */
    uint32_t nbytes;      /* length of data[] */
    uint32_t zero;        /* reserved, must be 0 */
    uint8_t  data[32];    /* the record, governed by nbytes */
};

/* Query the store: how many bytes are in use and how many records were put. */
struct logbuf_stat {
    uint32_t used_bytes;     /* reply: highest byte written so far */
    uint32_t record_count;   /* reply: number of accepted puts */
    uint32_t reserved;       /* must be 0 */
    uint32_t flags;          /* must be 0 */
};

#endif /* LOGBUF_MSG_H */
