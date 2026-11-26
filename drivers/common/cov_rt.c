/*
 * cov_rt.c — Pathfuzz edge-coverage runtime for QNX 8.0 (qcc / GCC 12.2).
 *
 * Clean-room implementation from the public GCC / Clang SanitizerCoverage
 * documentation. qcc's GCC 12.2 offers -fsanitize-coverage=trace-pc (NOT the
 * Clang-only trace-pc-guard), which inserts a call to
 *
 *     void __sanitizer_cov_trace_pc(void);
 *
 * at every edge. We identify the edge by the caller's return address (the PC of
 * the instrumented site) and fold it, AFL-style, into a fixed 64 KiB hit map:
 * the recorded bucket is (hash(cur) ^ prev>>1), which distinguishes A->B from
 * B->A. The map lives in a POSIX shared-memory object so a separate reader
 * process (the host-driven agent) can snapshot and reset it between executions,
 * and so it survives the instrumented process being killed.
 *
 * Link it into the target under test:
 *     qcc -Vgcc_ntox86_64 -fsanitize-coverage=trace-pc -c target.c
 *     qcc -Vgcc_ntox86_64 -o target target.o cov_rt.o
 * Run with ASLR off (`on -ad ./target ...`) so the PC hash is stable across
 * respawns; otherwise the base address moves and edges look "new" every run.
 *
 * Map name: PF_COV_SHM env var, else "/pf_cov". Size: 1 << PF_COV_BITS buckets.
 */
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

#ifndef PF_COV_BITS
#define PF_COV_BITS 16
#endif
#define PF_COV_SIZE (1u << PF_COV_BITS)
#define PF_COV_MASK (PF_COV_SIZE - 1u)

/* Hit counters (one byte per bucket, saturating), in a POSIX shared object so a
 * reader process can snapshot them. Deliberately NOT a large static array: a
 * 64 KiB static here would land in the instrumented target's .bss next to its
 * own buffers and could absorb an out-of-bounds write under test, masking the
 * very defect we are looking for. So the map is mmap'd (off the target's .bss),
 * and the few edges executed before the constructor maps it are simply not
 * counted (negligible: only early C-runtime constructor edges). */
static uint8_t *pf_map;

/* Previous location, AFL-style. Thread-local so concurrent dispatch threads do
 * not corrupt each other's edge chain (they still share the hit map). */
static __thread uint32_t pf_prev;

void __sanitizer_cov_trace_pc(void) {
    uint8_t *map = pf_map;
    if (!map) return;                      /* shm not mapped yet (pre-constructor) */
    uintptr_t pc = (uintptr_t)__builtin_return_address(0);
    uint32_t cur = (uint32_t)((pc >> 4) ^ (pc << 8)) & PF_COV_MASK;
    uint8_t *cell = &map[(cur ^ pf_prev) & PF_COV_MASK];
    if (*cell != 0xff) (*cell)++;          /* saturate, so a hot loop != new edge */
    pf_prev = cur >> 1;
}

/* trace-cmp is compiled in by -fsanitize-coverage=trace-cmp (optional). We
 * accept the callbacks so such a build links; comparison logging is a planned
 * cmplog step, not used by the edge map, so these are no-ops today. */
void __sanitizer_cov_trace_cmp1(uint8_t a, uint8_t b) { (void)a; (void)b; }
void __sanitizer_cov_trace_cmp2(uint16_t a, uint16_t b) { (void)a; (void)b; }
void __sanitizer_cov_trace_cmp4(uint32_t a, uint32_t b) { (void)a; (void)b; }
void __sanitizer_cov_trace_cmp8(uint64_t a, uint64_t b) { (void)a; (void)b; }
void __sanitizer_cov_trace_const_cmp1(uint8_t a, uint8_t b) { (void)a; (void)b; }
void __sanitizer_cov_trace_const_cmp2(uint16_t a, uint16_t b) { (void)a; (void)b; }
void __sanitizer_cov_trace_const_cmp4(uint32_t a, uint32_t b) { (void)a; (void)b; }
void __sanitizer_cov_trace_const_cmp8(uint64_t a, uint64_t b) { (void)a; (void)b; }
void __sanitizer_cov_trace_switch(uint64_t v, uint64_t *c) { (void)v; (void)c; }

__attribute__((constructor))
static void pf_cov_init(void) {
    const char *name = getenv("PF_COV_SHM");
    if (!name) name = "/pf_cov";
    int fd = shm_open(name, O_CREAT | O_RDWR, 0600);
    if (fd < 0) return;                    /* keep the fallback map */
    if (ftruncate(fd, PF_COV_SIZE) == 0) {
        void *p = mmap(NULL, PF_COV_SIZE, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
        if (p != MAP_FAILED) pf_map = (uint8_t *)p;
    }
    close(fd);
}
