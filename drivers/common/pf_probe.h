/*
 * pf_probe.h — one request to a resource manager, in the form every harness
 * tool takes it on its command line: <kind> <payload-hex>.
 *
 *   kind "<hex digits>"  devctl() with that command code; payload = the bytes
 *   kind "w"             write() of the payload; ok when every byte was taken
 *   kind "r<n>"          read() of n bytes (payload "-"); ok when it returns >= 0
 *
 * So a target that has no devctl interface at all (it is driven by read and
 * write) can still have a valid probe, a heartbeat and a 1 kHz bystander.
 * pf_request() returns EOK or an errno. The caller arms TimerTimeout() first
 * when it wants the kernel to bound the call.
 */
#ifndef PF_PROBE_H
#define PF_PROBE_H

#include <errno.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <devctl.h>

static inline int pf_request(int fd, const char *kind, unsigned char *buf, size_t len,
                             size_t cap, int *ret_val) {
    if (kind[0] == 'w') {
        ssize_t n = write(fd, buf, len);
        return n == (ssize_t)len ? EOK : (n < 0 ? errno : EIO);
    }
    if (kind[0] == 'r') {
        size_t n = (size_t)strtoul(kind + 1, NULL, 10);
        if (n > cap) n = cap;
        return read(fd, buf, n) >= 0 ? EOK : errno;
    }
    return devctl(fd, (int)strtoul(kind, NULL, 16), buf, len, ret_val);
}

/* payload hex -> bytes; "-" is an empty payload. Returns the length or -1. */
static inline int pf_unhex(const char *s, unsigned char *out, size_t cap) {
    if (!strcmp(s, "-")) return 0;
    size_t n = strlen(s);
    if (n % 2 || n / 2 > cap) return -1;
    for (size_t i = 0; i < n / 2; i++) {
        unsigned v;
        char two[3] = { s[2 * i], s[2 * i + 1], 0 };
        char *end;
        v = (unsigned)strtoul(two, &end, 16);
        if (*end) return -1;
        out[i] = (unsigned char)v;
    }
    return (int)(n / 2);
}

#endif
