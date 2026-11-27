/*
 * Synthetic header for Pathfuzz unit tests: the shapes a production driver
 * header has and the first three demo headers do not. Our own invention; it
 * copies no vendor header. Self-contained (fixed-width types only).
 */
typedef uint32_t can_id_t;

struct can_frame_hdr {
    can_id_t id;
    uint8_t  dlc;
    uint8_t  flags;
};

/* a nested struct, a named union with two arms, and a length called `extent` */
struct can_set_filter {
    struct can_frame_hdr hdr;       /* nested: hdr.id, hdr.dlc, hdr.flags */
    uint16_t extent;                /* bytes of `u` that are meant; no name hint */
    union {
        uint8_t  raw[16];
        struct { uint32_t mask; uint32_t match; uint64_t stamp; } std;
    } u;
    uint32_t reserved;
};

/* an anonymous union (C11) and an array of structs */
struct can_tx {
    uint32_t count;
    union { uint32_t word; uint8_t bytes[4]; };
    struct can_frame_hdr frames[3];
};

/* a top-level union reached through a typedef */
typedef union {
    uint64_t whole;
    struct { uint32_t lo; uint32_t hi; } half;
} can_stamp_t;

/* bit-fields are not laid out by the tool: reported, not guessed */
struct can_bits {
    uint32_t rtr : 1;
    uint32_t ide : 1;
    uint32_t id  : 29;
};
