/*
 * Synthetic header for Pathfuzz unit tests.
 *
 * It mimics the shape of QNX resource-manager message structs (an `_IO_*`-style
 * devctl message and a couple of io_* payload-carrying messages) WITHOUT copying
 * any QNX header. All type names are plain fixed-width integers so the file is
 * self-contained and preprocessor-free: pycparser can read it directly once the
 * extractor prepends its typedef prelude.
 *
 * The intent is to exercise the field-role heuristics: length, offset, count,
 * command/subtype, payload, reserved and plain scalar fields all appear.
 */

/* A devctl-style message: fixed header + a trailing variable data region whose
 * size the handler is tempted to read from `nbytes` without re-checking it. */
struct _sensor_devctl {
    uint16_t type;          /* message discriminator -> SUBTYPE */
    uint16_t combine_len;   /* -> LENGTH */
    uint32_t dcmd;          /* device command -> SUBTYPE */
    uint32_t nbytes;        /* claimed data length -> LENGTH */
    uint32_t zero;          /* must be 0 -> RESERVED */
    uint8_t  data[64];      /* variable region -> PAYLOAD, governed by nbytes */
};

/* An io_write-style message: a byte count plus an offset into a region. */
struct _sensor_write {
    uint32_t nbytes;        /* -> LENGTH */
    uint32_t xoffset;       /* -> OFFSET */
    uint32_t reserved;      /* -> RESERVED */
    uint8_t  payload[128];  /* -> PAYLOAD, governed by nbytes */
};

/* A read-table message carrying a repeat count and a sample buffer. */
typedef struct {
    uint32_t sample_count;  /* -> COUNT */
    uint32_t sample_size;   /* -> LENGTH */
    int32_t  gain;          /* plain -> SCALAR */
    uint16_t samples[256];  /* -> PAYLOAD, governed by sample_count/size */
} sensor_read_t;

/* A message that carries a pointer (shared-memory handoff). */
struct _sensor_map {
    uint32_t flags;         /* plain -> SCALAR */
    uint64_t length;        /* -> LENGTH */
    uint8_t *base;          /* -> POINTER */
};
