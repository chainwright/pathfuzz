/*
 * pf_send — deliver exactly one devctl message to a resource manager.
 *
 * The transport end of the Pathfuzz campaign on the QNX target: the host builds
 * the message bytes from the header-derived format and this tool sends them
 * once, with a kernel timeout on the send+reply, and prints one JSON line.
 *
 * Bounded by construction: the kernel timeout releases a SEND-blocked request,
 * but not one the driver has already received (the resource-manager channel
 * has _NTO_CHF_UNBLOCK, so the client stays REPLY-blocked until the server
 * replies; docs/SILENT_DRIVER_2026-11-27.md). A child process therefore opens
 * the path and sends; the parent holds no connection, waits for the child at
 * most the timeout plus a margin, and then reports "timeout" with
 * "blocked":true and exits. A child left blocked goes away when the driver is
 * killed or replies.
 *
 * usage: pf_send <path> <dcmd-hex> <payload-hex> [timeout_ms=500]
 * exit:  0 reply EOK, 10 error reply from the driver (e.g. EINVAL),
 *        20 timeout (incl. a request the driver received and never answered),
 *        30 server gone (ESRCH/EBADF/...), 40 open failed, 2 usage
 */
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include <signal.h>
#include <devctl.h>
#include <sys/mman.h>
#include <sys/neutrino.h>
#include <sys/wait.h>

#define BLOCK_MARGIN_NS (150ull * 1000000ull)   /* past the kernel timeout */

struct shared {
    volatile int state;          /* 0 started, 1 open failed, 2 request issued, 3 returned */
    volatile int rc, ret_val, open_errno;
    volatile uint64_t t0, dt_us;
};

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

    struct shared *sh = mmap(NULL, sizeof(*sh), PROT_READ | PROT_WRITE,
                             MAP_SHARED | MAP_ANON, -1, 0);
    if (sh == MAP_FAILED) { perror("mmap"); return 2; }
    memset(sh, 0, sizeof(*sh));
    sigset_t chld;
    sigemptyset(&chld);
    sigaddset(&chld, SIGCHLD);
    sigprocmask(SIG_BLOCK, &chld, NULL);

    pid_t child = fork();
    if (child < 0) { perror("fork"); return 2; }
    if (child == 0) {
        int fd = open(argv[1], O_RDWR);
        if (fd < 0) { sh->open_errno = errno; sh->state = 1; _exit(0); }
        int ret_val = 0;
        uint64_t to = timeout_ns;
        uint64_t t0 = now_ns();
        sh->t0 = t0;
        sh->state = 2;
        TimerTimeout(CLOCK_MONOTONIC, _NTO_TIMEOUT_SEND | _NTO_TIMEOUT_REPLY,
                     NULL, &to, NULL);
        int rc = devctl(fd, dcmd, buf, (size_t)len, &ret_val);
        sh->dt_us = (now_ns() - t0) / 1000;
        sh->rc = rc; sh->ret_val = ret_val;
        sh->state = 3;
        _exit(0);       /* no close(): a close on a stuck driver would block as well */
    }

    uint64_t t_start = now_ns(), wait_until = t_start + timeout_ns + BLOCK_MARGIN_NS;
    int reaped = 0;
    while (sh->state != 1 && sh->state != 3) {
        int st;
        if (waitpid(child, &st, WNOHANG) == child) { reaped = 1; break; }
        uint64_t t = now_ns();
        if (t >= wait_until) break;
        uint64_t left = wait_until - t;
        struct timespec ts = { (time_t)(left / 1000000000ull), (long)(left % 1000000000ull) };
        sigtimedwait(&chld, NULL, &ts);
    }
    if (sh->state == 1) {
        printf("{\"result\":\"open_failed\",\"errno\":%d}\n", sh->open_errno);
        return 40;
    }
    if (sh->state != 3) {
        /* The child is still opening the path or inside the request, past the kernel
         * timeout: the driver holds it. Report it and leave; SIGKILL takes
         * effect once the kernel lets go of the child. */
        if (!reaped) kill(child, SIGKILL);
        uint64_t t0 = sh->t0 ? sh->t0 : t_start;
        printf("{\"result\":\"timeout\",\"errno\":%d,\"ret_val\":0,\"bytes\":%d,"
               "\"elapsed_us\":%llu,\"t0_ns\":%llu,\"blocked\":true,\"blocked_in\":\"%s\"}\n",
               ETIMEDOUT, len, (unsigned long long)((now_ns() - t0) / 1000),
               (unsigned long long)t0, sh->state == 2 ? "request" : "open");
        return 20;
    }
    if (!reaped) {
        /* let the child finish closing its connection, but do not depend on it */
        struct timespec ts = { 0, 100000000L };
        sigtimedwait(&chld, NULL, &ts);
        if (waitpid(child, NULL, WNOHANG) != child) kill(child, SIGKILL);
    }
    int rc = sh->rc, ret_val = sh->ret_val;
    uint64_t dt = sh->dt_us, t0 = sh->t0;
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
    return code;
}
