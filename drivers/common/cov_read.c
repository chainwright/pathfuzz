/*
 * cov_read.c — snapshot / reset the Pathfuzz edge-coverage map (QNX 8.0).
 *
 * Opens the POSIX shared-memory hit map written by cov_rt.c and reports how
 * many distinct edge buckets were hit, or resets it. A separate process from
 * the instrumented target, so it can be run between executions.
 *
 *   cov_read count [name]   -> prints "EDGES=<n>" (distinct buckets hit)
 *   cov_read reset [name]   -> zeroes the map, prints "RESET"
 *   cov_read sum   [name]   -> prints "EDGES=<n> HITS=<total>"
 *
 * name defaults to $PF_COV_SHM or "/pf_cov". Matches cov_rt.c's PF_COV_BITS.
 */
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

#ifndef PF_COV_BITS
#define PF_COV_BITS 16
#endif
#define PF_COV_SIZE (1u << PF_COV_BITS)

int main(int argc, char **argv) {
    if (argc < 2) { fprintf(stderr, "usage: %s count|reset|sum [name]\n", argv[0]); return 2; }
    const char *name = argc > 2 ? argv[2] : (getenv("PF_COV_SHM") ? getenv("PF_COV_SHM") : "/pf_cov");
    int fd = shm_open(name, O_RDWR, 0600);
    if (fd < 0) { printf("EDGES=0 (no map %s)\n", name); return 1; }
    void *p = mmap(NULL, PF_COV_SIZE, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    close(fd);
    if (p == MAP_FAILED) { perror("mmap"); return 1; }
    uint8_t *m = (uint8_t *)p;

    if (strcmp(argv[1], "reset") == 0) {
        memset(m, 0, PF_COV_SIZE);
        printf("RESET\n");
        return 0;
    }
    uint32_t edges = 0;
    unsigned long hits = 0;
    for (uint32_t i = 0; i < PF_COV_SIZE; i++)
        if (m[i]) { edges++; hits += m[i]; }
    if (strcmp(argv[1], "sum") == 0) printf("EDGES=%u HITS=%lu\n", edges, hits);
    else printf("EDGES=%u\n", edges);
    return 0;
}
