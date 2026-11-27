/*
 * pf_send — deliver exactly one devctl message to a resource manager.
 *
 * The transport end of the Pathfuzz campaign on the QNX target: the host builds
 * the message bytes from the header-derived format and this tool sends them
 * once, with a kernel timeout on the send+reply, and prints one JSON line.
 *
 * usage: pf_send <path> <dcmd-hex> <payload-hex> [timeout_ms=500]
 * exit:  0 reply EOK, 10 error reply from the driver (e.g. EINVAL),
 *        20 timeout, 30 server gone (ESRCH/EBADF/...), 40 open failed, 2 usage
 */
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include <devctl.h>
#include <sys/neutrino.h>

static uint64_t now_ns(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000000000ull + ts.tv_nsec;
}

static int unhex(const char *s, unsigned char *out, size_t cap) {
    size_t n = strlen(s);
    if (n % 2 || n / 2 > cap) return -1;
    for (size_t i = 0; i < n / 2; i++) {
        unsigned v;
        if (sscanf(s + 2 * i, "%2x", &v) != 1) return -1;
        out[i] = (unsigned char)v;
    }
    return (int)(n / 2);
}

int main(int argc, char **argv) {
    if (argc < 4) {
        fprintf(stderr, "usage: %s <path> <dcmd-hex> <payload-hex> [timeout_ms]\n", argv[0]);
        return 2;
    }
    static unsigned char buf[4096];
    int len = unhex(argv[3], buf, sizeof(buf));
    if (len < 0) { fprintf(stderr, "bad hex\n"); return 2; }
    int dcmd = (int)strtoul(argv[2], NULL, 16);
    uint64_t timeout_ns = (argc > 4 ? strtoull(argv[4], NULL, 10) : 500) * 1000000ull;

    int fd = open(argv[1], O_RDWR);
    if (fd < 0) {
        printf("{\"result\":\"open_failed\",\"errno\":%d}\n", errno);
        return 40;
    }
    int ret_val = 0;
    TimerTimeout(CLOCK_MONOTONIC, _NTO_TIMEOUT_SEND | _NTO_TIMEOUT_REPLY,
                 NULL, &timeout_ns, NULL);
    uint64_t t0 = now_ns();
    int rc = devctl(fd, dcmd, buf, (size_t)len, &ret_val);
    uint64_t dt = (now_ns() - t0) / 1000;

    const char *res; int code;
    switch (rc) {
    case EOK:        res = "ok";          code = 0;  break;
    case ETIMEDOUT:  res = "timeout";     code = 20; break;
    case ESRCH: case EBADF: case ENOTCONN: case EINTR: case EFAULT:
                     res = "server_gone"; code = 30; break;
    default:         res = "error_reply"; code = 10; break;
    }
    /* t0_ns: CLOCK_MONOTONIC at the send, so the host can place this message on
     * the same clock as rt_client's per-tick log. */
    printf("{\"result\":\"%s\",\"errno\":%d,\"ret_val\":%d,\"bytes\":%d,"
           "\"elapsed_us\":%llu,\"t0_ns\":%llu}\n", res, rc, ret_val, len,
           (unsigned long long)dt, (unsigned long long)t0);
    close(fd);
    return code;
}
