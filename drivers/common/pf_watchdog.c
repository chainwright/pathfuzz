/*
 * pf_watchdog — the harness supervisor: restart on exit, and hang recovery.
 *
 * Runs one resource manager as a child and keeps it serving:
 *
 *   - the child exits (a fault, or any other reason): it is started again at
 *     once;
 *   - the child is alive but no longer serves: a heartbeat thread sends the
 *     target's own valid probe message every <period_ms> with a kernel timeout
 *     of <deadline_ms> on the send and the reply. When <max_miss> heartbeats in
 *     a row fail (timed out, or answered with an error), the child is declared
 *     stuck, killed with SIGKILL and started again. A heartbeat call that does
 *     not return at all (blocked past its own timeout) counts the same, once
 *     the same call has been seen pending on two checks a deadline apart; a
 *     pause of the whole guest therefore cannot trigger a restart by itself.
 *
 * Every step is recorded with a CLOCK_MONOTONIC timestamp (the clock rt_client
 * and pf_send use) in memory and written to <eventlog> on SIGTERM, so logging
 * adds no file I/O while a measurement runs. Host parser: src/pathfuzz/watchdog.py.
 *
 * This is a test fixture standing in for a system health monitor. QNX's own
 * PLMS monitors a heartbeat the supervised process must send through libplms;
 * a driver delivered as a binary does not, so this one probes from outside.
 * QNX pieces used: TimerTimeout() on the heartbeat's send/reply, posix_spawn(),
 * sigtimedwait() for child exit.
 *
 * usage: pf_watchdog <path> <probe-dcmd-hex> <probe-hex> <period_ms> <deadline_ms>
 *                    <max_miss> <eventlog|-> <driver> [driver args...]
 * Stop it with SIGTERM: it kills the child, writes the log and exits 0.
 */
#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <sched.h>
#include <signal.h>
#include <spawn.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>
#include <devctl.h>
#include <sys/neutrino.h>

#define MAX_PAYLOAD 1024
#define MAX_EVENTS  2048
#define START_TIMEOUT_NS (3000ull * 1000000ull)   /* a spawned driver must attach within 3 s */
#define CHILD_PRIO 10                             /* the priority a shell-started driver has */

extern char **environ;

struct event { uint64_t ns; char text[56]; };
static struct event events[MAX_EVENTS];
static unsigned n_events;

static pthread_mutex_t mu = PTHREAD_MUTEX_INITIALIZER;
static const char *g_path;
static int g_dcmd, g_plen;
static unsigned char g_probe[MAX_PAYLOAD];
static uint64_t g_period_ns, g_deadline_ns;
static unsigned g_max_miss;

/* shared between the heartbeat thread and main, under mu */
static unsigned g_epoch;          /* bumped on every spawn; stale results are dropped */
static int g_up;                  /* first good heartbeat seen since the spawn */
static unsigned g_misses;         /* consecutive failed heartbeats while up */
static uint64_t g_last_ok_ns;
static unsigned g_attempt;        /* sequence number of the heartbeat call */
static int g_pending;             /* that call has not returned yet */
static uint64_t g_attempt_ns;     /* when it was issued */

static uint64_t now_ns(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000000000ull + ts.tv_nsec;
}

/* caller holds mu */
static void log_event(uint64_t ns, const char *fmt, ...) {
    if (n_events >= MAX_EVENTS) return;
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(events[n_events].text, sizeof(events[n_events].text), fmt, ap);
    va_end(ap);
    events[n_events++].ns = ns;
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

static void sleep_ns(uint64_t ns) {
    struct timespec ts = { (time_t)(ns / 1000000000ull), (long)(ns % 1000000000ull) };
    nanosleep(&ts, NULL);
}

/* One heartbeat: the valid probe, bounded by the kernel. Returns an errno. */
static int heartbeat(int *fd) {
    static unsigned char buf[MAX_PAYLOAD];
    if (*fd < 0) {
        *fd = open(g_path, O_RDWR);
        if (*fd < 0) return errno ? errno : ENOENT;
    }
    memcpy(buf, g_probe, (size_t)g_plen);
    uint64_t t = g_deadline_ns;
    TimerTimeout(CLOCK_MONOTONIC, _NTO_TIMEOUT_SEND | _NTO_TIMEOUT_REPLY, NULL, &t, NULL);
    int rc = devctl(*fd, g_dcmd, buf, (size_t)g_plen, NULL);
    if (rc != EOK && rc != ETIMEDOUT) { close(*fd); *fd = -1; }
    return rc;
}

static void *hb_thread(void *arg) {
    (void)arg;
    int fd = -1;
    unsigned epoch = 0;
    for (;;) {
        pthread_mutex_lock(&mu);
        if (epoch != g_epoch) {           /* a new child: start from a fresh connection */
            epoch = g_epoch;
            pthread_mutex_unlock(&mu);
            if (fd >= 0) { close(fd); fd = -1; }
        } else {
            pthread_mutex_unlock(&mu);
        }
        pthread_mutex_lock(&mu);
        g_attempt++;
        g_pending = 1;
        g_attempt_ns = now_ns();
        pthread_mutex_unlock(&mu);
        int rc = heartbeat(&fd);
        uint64_t t = now_ns();
        int up;
        pthread_mutex_lock(&mu);
        if (epoch == g_epoch) {
            if (rc == EOK) {
                if (!g_up) { g_up = 1; log_event(t, "up"); }
                g_misses = 0;
                g_last_ok_ns = t;
            } else if (g_up) {
                g_misses++;
                log_event(t, "miss n=%u rc=%d", g_misses, rc);
            }
        }
        g_pending = 0;
        up = g_up;
        pthread_mutex_unlock(&mu);
        /* while the driver is starting, poll every millisecond so "up" is timed well */
        sleep_ns(up ? g_period_ns : 1000000ull);
    }
    return NULL;
}

static pid_t spawn_child(char **argv) {
    posix_spawnattr_t at;
    sigset_t none;
    struct sched_param sp = { .sched_priority = CHILD_PRIO };
    pid_t pid = -1;
    sigemptyset(&none);
    posix_spawnattr_init(&at);
    posix_spawnattr_setsigmask(&at, &none);
    posix_spawnattr_setschedpolicy(&at, SCHED_RR);
    posix_spawnattr_setschedparam(&at, &sp);
    posix_spawnattr_setflags(&at, POSIX_SPAWN_SETSIGMASK | POSIX_SPAWN_SETSCHEDULER |
                                  POSIX_SPAWN_SETSCHEDPARAM);
    int rc = posix_spawn(&pid, argv[0], NULL, &at, argv, environ);
    posix_spawnattr_destroy(&at);
    if (rc != 0) { fprintf(stderr, "pf_watchdog: spawn %s: %s\n", argv[0], strerror(rc)); return -1; }
    uint64_t t = now_ns();
    pthread_mutex_lock(&mu);
    g_epoch++;
    g_pending = 0;
    g_up = 0;
    g_misses = 0;
    g_last_ok_ns = t;
    log_event(t, "spawn pid=%d", (int)pid);
    pthread_mutex_unlock(&mu);
    return pid;
}

static void write_log(const char *path, int period_ms, int deadline_ms) {
    if (!path) return;
    FILE *fh = fopen(path, "w");
    if (!fh) return;
    fprintf(fh, "# pf-wdog v1 path=%s period_ms=%d deadline_ms=%d max_miss=%u\n",
            g_path, period_ms, deadline_ms, g_max_miss);
    for (unsigned i = 0; i < n_events; i++)
        fprintf(fh, "%llu %s\n", (unsigned long long)events[i].ns, events[i].text);
    fclose(fh);
}

/* shell-style status: 128+signal for a signalled child, else its exit code */
static int shell_status(int st) {
    return WIFSIGNALED(st) ? 128 + WTERMSIG(st) : WEXITSTATUS(st);
}

int main(int argc, char **argv) {
    if (argc < 9) {
        fprintf(stderr, "usage: %s <path> <probe-dcmd-hex> <probe-hex> <period_ms> "
                        "<deadline_ms> <max_miss> <eventlog|-> <driver> [args...]\n", argv[0]);
        return 2;
    }
    g_path = argv[1];
    g_dcmd = (int)strtoul(argv[2], NULL, 16);
    g_plen = unhex(argv[3], g_probe, sizeof(g_probe));
    int period_ms = atoi(argv[4]), deadline_ms = atoi(argv[5]);
    g_max_miss = (unsigned)atoi(argv[6]);
    const char *logpath = strcmp(argv[7], "-") ? argv[7] : NULL;
    char **child_argv = &argv[8];
    if (g_plen < 0 || period_ms <= 0 || deadline_ms <= 0 || g_max_miss == 0) {
        fprintf(stderr, "pf_watchdog: bad probe or timing arguments\n");
        return 2;
    }
    g_period_ns = (uint64_t)period_ms * 1000000ull;
    g_deadline_ns = (uint64_t)deadline_ms * 1000000ull;
    /* a heartbeat call still pending this long after it was issued is blocked
     * past its own kernel timeout */
    uint64_t blocked_ns = (uint64_t)g_max_miss * (g_period_ns + g_deadline_ns);
    unsigned suspect = 0;                       /* attempt number under suspicion */
    uint64_t suspect_ns = 0;

    sigset_t set;
    sigemptyset(&set);
    sigaddset(&set, SIGCHLD);
    sigaddset(&set, SIGTERM);
    sigaddset(&set, SIGINT);
    pthread_sigmask(SIG_BLOCK, &set, NULL);     /* inherited by the heartbeat thread */

    pid_t child = spawn_child(child_argv);
    if (child < 0) return 1;
    pthread_t th;
    if (pthread_create(&th, NULL, hb_thread, NULL) != 0) { perror("pthread_create"); return 1; }

    int killed = 0;                             /* the current child was killed by us */
    for (;;) {
        struct timespec to = { 0, 1000000L };   /* decisions are taken every millisecond */
        int sig = sigtimedwait(&set, NULL, &to);
        if (sig == SIGTERM || sig == SIGINT)
            break;

        int st;
        pid_t r = waitpid(child, &st, WNOHANG);
        if (r == child) {
            pthread_mutex_lock(&mu);
            if (killed)
                log_event(now_ns(), "exit pid=%d status=%d cause=watchdog", (int)child,
                          shell_status(st));
            else
                log_event(now_ns(), "exit pid=%d status=%d cause=exit", (int)child,
                          shell_status(st));
            pthread_mutex_unlock(&mu);
            killed = 0;
            child = spawn_child(child_argv);
            if (child < 0) break;
            continue;
        }
        if (killed)
            continue;                           /* waiting for the killed child to be reaped */

        uint64_t t = now_ns();
        pthread_mutex_lock(&mu);
        unsigned misses = g_misses;
        int up = g_up;
        uint64_t quiet = t - g_last_ok_ns;
        int blocked = 0;
        if (up && g_pending && t - g_attempt_ns > blocked_ns) {
            if (suspect != g_attempt) {         /* first sighting: look again later */
                suspect = g_attempt;
                suspect_ns = t;
            } else if (t - suspect_ns > g_deadline_ns) {
                blocked = 1;                    /* the same call, still not back */
            }
        }
        int stuck = up ? (misses >= g_max_miss || blocked) : (quiet > START_TIMEOUT_NS);
        if (stuck) {
            if (up) log_event(t, "hang_detected misses=%u blocked=%d", misses, blocked);
            else    log_event(t, "start_timeout");
            log_event(now_ns(), "kill pid=%d", (int)child);
            g_misses = 0;
            g_last_ok_ns = t;
            g_up = 0;                           /* no more "miss" lines for a dying child */
        }
        pthread_mutex_unlock(&mu);
        if (stuck) {
            kill(child, SIGKILL);
            killed = 1;
        }
    }

    if (child > 0) {
        kill(child, SIGKILL);
        waitpid(child, NULL, 0);
    }
    pthread_mutex_lock(&mu);
    write_log(logpath, period_ms, deadline_ms);
    pthread_mutex_unlock(&mu);
    return 0;
}
