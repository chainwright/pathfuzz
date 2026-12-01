/*
 * Pathfuzz reproducer: pf_launch_sensor_bin coverage-guided finding (truncated 80->16 bytes)
 * format: unknown   mutation: coverage-guided finding (truncated 80->16 bytes)
 * Sends exactly ONE devctl message (16 bytes) to the given path, then one valid
 * request from a fresh connection to see whether the driver still answers.
 * build: qcc -Vgcc_ntox86_64 -o repro repro.c      run: ./repro [path]   (default /dev/sensor)
 * exit:  0 reply EOK, 10 error reply, 20 timeout or never answered, 30 server gone,
 *        40 open failed; 50 the request was answered but the valid request after
 *        it was NOT answered; 51 the valid request after it failed
 * Every request is made by a child process: on QNX a client whose request was
 * received and not answered stays blocked whatever its timeout says, and this
 * program must still be able to report that and exit.
 */
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include <devctl.h>
#include <sys/mman.h>
#include <sys/neutrino.h>
#include <sys/wait.h>

struct step { char kind; int slot; unsigned dcmd, off, nbytes; const unsigned char *data;
              unsigned len; const char *path; };
static const unsigned char d0[] = { 0x43, 0x53, 0x01, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01, 0x08, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00 };
static const struct step steps[] = {
    { 'D', 0, 0x80500551u, 0u, 0u, d0, 16u, "" },
};
#define NSTEPS (sizeof(steps) / sizeof(steps[0]))
#define PAYLOAD_BYTES 16u
#define PROBE_KIND 'D'
#define PROBE_DCMD 0x80500551u
#define PROBE_READ 0u
static const unsigned char probe[] = { 0x43, 0x53, 0x01, 0x00, 0x00, 0x00, 0x00, 0x00, 0x04, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01, 0x02, 0x03, 0x04, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00 };
#define PROBE_LEN 80u
#define TIMEOUT_NS 500000000ull
#define SLOTS 4

struct shared { volatile int state, rc, open_errno; volatile uint64_t t0; };
static struct shared *sh;

static uint64_t now_ns(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000000000ull + ts.tv_nsec;
}

static void arm(void) {
    uint64_t t = TIMEOUT_NS;
    TimerTimeout(CLOCK_MONOTONIC, _NTO_TIMEOUT_SEND | _NTO_TIMEOUT_REPLY, NULL, &t, NULL);
}

static int request(int fd, char kind, unsigned dcmd, unsigned off, unsigned nbytes,
                   const unsigned char *data, unsigned len) {
    static unsigned char buf[65536];
    if (len > sizeof(buf)) len = sizeof(buf);
    if (nbytes > sizeof(buf)) nbytes = sizeof(buf);
    memcpy(buf, data, len);
    if (kind == 'D') { arm(); return devctl(fd, (int)dcmd, buf, len, NULL); }
    arm();
    lseek(fd, off, SEEK_SET);
    arm();
    if (kind == 'W') return write(fd, buf, len) < 0 ? errno : EOK;
    return read(fd, buf, nbytes) < 0 ? errno : EOK;
}

/* child: the recorded requests, in order; the result is that of the last one */
static void run_steps(const char *path) {
    int fd[SLOTS], rc = EOK;
    for (int i = 0; i < SLOTS; i++) fd[i] = -1;
    for (unsigned i = 0; i < NSTEPS; i++) {
        const struct step *s = &steps[i];
        int k = s->slot >= 0 && s->slot < SLOTS ? s->slot : 0;
        if (s->kind == 'C') { if (fd[k] >= 0) { arm(); close(fd[k]); fd[k] = -1; } continue; }
        if (fd[k] < 0 || s->kind == 'O') {
            if (fd[k] >= 0) { arm(); close(fd[k]); }
            arm();
            fd[k] = open(path, O_RDWR);
            if (fd[k] < 0) { sh->open_errno = errno; sh->state = 1; _exit(0); }
            if (s->kind == 'O') continue;
        }
        if (i == NSTEPS - 1) { sh->t0 = now_ns(); sh->state = 2; }
        rc = request(fd[k], s->kind, s->dcmd, s->off, s->nbytes, s->data, s->len);
    }
    sh->rc = rc;
    sh->state = 3;
    _exit(0);            /* no close(): a close on a stuck driver would block as well */
}

/* child: one valid request on a fresh connection */
static void run_probe(const char *path) {
    arm();
    int fd = open(path, O_RDWR);
    if (fd < 0) { sh->open_errno = errno; sh->state = 1; _exit(0); }
    sh->state = 2;
    sh->rc = request(fd, PROBE_KIND, PROBE_DCMD, 0, PROBE_READ, probe, PROBE_LEN);
    sh->state = 3;
    _exit(0);
}

/* parent: wait for the child, but never longer than `budget_ns` */
static void bounded(void (*fn)(const char *), const char *path, uint64_t budget_ns) {
    memset(sh, 0, sizeof(*sh));
    pid_t child = fork();
    if (child == 0) fn(path);
    uint64_t until = now_ns() + budget_ns;
    while (sh->state != 1 && sh->state != 3 && now_ns() < until) {
        struct timespec ts = { 0, 5000000L };
        nanosleep(&ts, NULL);
    }
    if (child > 0) { kill(child, SIGKILL); waitpid(child, NULL, WNOHANG); }
}

static int gone(int rc) {
    return rc == ESRCH || rc == EBADF || rc == ENOTCONN || rc == EINTR || rc == EFAULT;
}

int main(int argc, char **argv) {
    const char *path = argc > 1 ? argv[1] : "/dev/sensor";
    sh = mmap(NULL, sizeof(*sh), PROT_READ | PROT_WRITE, MAP_SHARED | MAP_ANON, -1, 0);
    if (sh == MAP_FAILED) { perror("mmap"); return 2; }

    bounded(run_steps, path, NSTEPS * (2 * TIMEOUT_NS + 100000000ull) + 150000000ull);
    int state = sh->state, rc = sh->rc, oerr = sh->open_errno;
    uint64_t t0 = sh->t0 ? sh->t0 : now_ns();
    const char *r; int code;
    if (state == 1)      { r = "open_failed"; code = 40; rc = oerr; }
    else if (state != 3) { r = "timeout"; code = 20; rc = ETIMEDOUT; }
    else if (rc == EOK)  { r = "ok"; code = 0; }
    else if (rc == ETIMEDOUT) { r = "timeout"; code = 20; }
    else if (gone(rc))   { r = "server_gone"; code = 30; }
    else                 { r = "error_reply"; code = 10; }
    int blocked = state != 1 && state != 3;

    const char *after = "not_checked";
    if (PROBE_KIND && code != 40) {
        struct timespec ts = { 0, 300000000L };      /* let a deferred fault show */
        nanosleep(&ts, NULL);
        bounded(run_probe, path, 2 * TIMEOUT_NS + 200000000ull);
        if (sh->state == 1) after = "gone";
        else if (sh->state != 3 || sh->rc == ETIMEDOUT) after = "not_answered";
        else if (sh->rc == EOK) after = "answered";
        else if (gone(sh->rc)) after = "gone";
        else after = "error_reply";
    }
    printf("{\"result\":\"%s\",\"errno\":%d,\"bytes\":%u,\"t0_ns\":%llu,\"blocked\":%s,"
           "\"after\":\"%s\"}\n", r, rc, PAYLOAD_BYTES, (unsigned long long)t0,
           blocked ? "true" : "false", after);
    fprintf(stderr, "request: %s (errno %d)%s\nvalid request afterwards: %s\n", r, rc,
            blocked ? ", never answered" : "", after);
    if (code == 0 || code == 10) {
        if (!strcmp(after, "not_answered")) return 50;
        if (!strcmp(after, "gone") || !strcmp(after, "error_reply")) return 51;
    }
    return code;
}
