/*
 * Pathfuzz one-message reproducer: logbuf_rm_p2_noasan coverage-guided finding (truncated 48->20 bytes)
 * format: logbuf_put   mutation: coverage-guided finding (truncated 48->20 bytes)
 * Sends exactly ONE devctl message (20 bytes) to the given path.
 * build: qcc -Vgcc_ntox86_64 -o repro repro.c      run: ./repro /dev/sensor
 * exit:  0 reply EOK, 10 error reply, 20 timeout, 30 server gone, 40 open failed
 */
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <unistd.h>
#include <devctl.h>
#include <sys/neutrino.h>

static unsigned char msg[] = { 0x4c, 0x50, 0x01, 0x00, 0xff, 0xff, 0xff, 0xff, 0x04, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01, 0x02, 0x03, 0x04 };
#define MSG_LEN 20u
#define DCMD    0x80300561u

int main(int argc, char **argv) {
    const char *path = argc > 1 ? argv[1] : "/dev/sensor";
    int fd = open(path, O_RDWR);
    if (fd < 0) { printf("{\"result\":\"open_failed\",\"errno\":%d}\n", errno); return 40; }
    uint64_t timeout = 500000000ull;
    TimerTimeout(CLOCK_MONOTONIC, _NTO_TIMEOUT_SEND | _NTO_TIMEOUT_REPLY, NULL, &timeout, NULL);
    int rc = devctl(fd, (int)DCMD, msg, MSG_LEN, NULL);
    const char *r = rc == EOK ? "ok" : rc == ETIMEDOUT ? "timeout" :
        (rc == ESRCH || rc == EBADF || rc == ENOTCONN || rc == EINTR || rc == EFAULT) ? "server_gone" : "error_reply";
    printf("{\"result\":\"%s\",\"errno\":%d,\"bytes\":%u}\n", r, rc, MSG_LEN);
    return rc == EOK ? 0 : rc == ETIMEDOUT ? 20 : r[0] == 's' ? 30 : 10;
}
