/*
 * pf_agent — on-target execution engine for the coverage-guided loop (QNX 8.0).
 *
 * The host (Python) owns the corpus, the mutation and the coverage bookkeeping
 * (clean-room, unit-tested). This agent owns execution and raw edge counting on
 * the target, so the per-input cost is a message round-trip plus a shared-memory
 * scan rather than an ssh hop. It:
 *
 *   1. spawns a FRESH instance of the instrumented driver (ASLR off, via `on
 *      -ad`, so the cov_rt.c PC hash is stable) and waits for its device path;
 *   2. reads a batch of input "sequences" (the wire form of src/pathfuzz/
 *      sequence.py) from a file, and for each sequence: zeroes the edge map,
 *      runs the ops against the driver, then reads the map back — reporting the
 *      verdict (ok/crash/hang) and how many edge buckets were new vs the agent's
 *      cumulative map;
 *   3. respawns the driver after a crash so the batch continues.
 *
 * Output: one "R <idx> verdict=<v> new=<n> total=<t> raw=<r> [exit=<s>]
 * replies=<list> probe=<status>" line per sequence, then "DONE total=<t>". A
 * verdict is decided purely by execution (did the driver exit; does a valid
 * probe still get a timely reply), never by any field label. Build: qcc ... -o
 * pf_agent pf_agent.c   (NOT instrumented; only the driver is instrumented and
 * writes the shared map).
 *
 * Reply status. The verdict classes (ok / crash / hang / held) say what
 * happened to the driver. They do not say whether the driver took a request
 * or turned it down: a request answered with an error (EINVAL and the like)
 * leaves the driver "ok", the same as one it accepted. So each request of a
 * sequence (devctl, write, read) also has its reply status recorded, in the
 * order sent, and so has the valid probe:
 *
 *   a          accepted: the call returned EOK
 *   e<errno>   error reply: the driver answered with that errno
 *   t          no reply in time (kernel timeout, or the call was held)
 *   g<errno>   the server went away during the call
 *   -          nothing was sent (probe not run; a sequence with no request)
 *
 * `replies=` is a comma-separated list (at most MAX_REPLIES entries, then "+");
 * `probe=` is one status. The verdict classes are unchanged by this.
 *
 * A driver that goes silent: a request the driver has received and does not
 * answer keeps its sender REPLY-blocked whatever the sender's kernel timeout
 * says (the resource-manager channel has _NTO_CHF_UNBLOCK; see
 * docs/SILENT_DRIVER_2026-11-27.md), and open()/close() on such a driver block
 * as well. The agent owns the driver, so a second thread watches every call
 * into it: one that is still outstanding after STUCK_NS gets the driver
 * killed, which releases the call. The sequence is then reported as a hang.
 *
 * usage: pf_agent <driver> <path> <batch|-> [probe-dcmd-hex probe-hex [respawn_every]]
 *
 * respawn_every: force a fresh driver every N sequences (default 1). A planted
 * length/offset defect corrupts process state without always faulting at once,
 * so accumulated state across many messages can mask it; a fresh instance per
 * sequence makes the verdict deterministic (as a vendor would reproduce it).
 * Set it higher to trade determinism for throughput on pure coverage sweeps.
 */
#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <signal.h>
#include <spawn.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>
#include <devctl.h>
#include <sys/neutrino.h>

#include "pf_probe.h"

#ifndef PF_COV_BITS
#define PF_COV_BITS 16
#endif
#define PF_COV_SIZE (1u << PF_COV_BITS)
#define MAX_SLOTS 4
#define MAX_LINE  (16 * 1024)

extern char **environ;

static uint8_t *cov_map;             /* shared with the driver's cov_rt.c */
static uint8_t cov_cumulative[PF_COV_SIZE];

static const char *g_driver, *g_path;
static pid_t g_pid = -1;
static int g_fd[MAX_SLOTS];

static uint64_t now_ns(void) {
    struct timespec ts; clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000000000ull + ts.tv_nsec;
}

/* Every call into the driver is bracketed by call_begin()/call_end(). */
#define STUCK_NS (800ull * 1000000ull)     /* past the 500 ms kernel timeout */
static volatile uint64_t g_call_since;     /* 0 = no call into the driver in flight */
static volatile int g_stuck;               /* the driver was killed to release a call */
static volatile pid_t g_watch_pid = -1;    /* the driver the watcher may kill */
static volatile int g_held_serving;        /* ...while it still answered a new client */
static const char *g_probe_dcmd_hex = NULL, *g_probe_hex = NULL;

/* Reply status of every request of the sequence in flight, and of the probe. */
#define MAX_REPLIES 32
static char g_replies[MAX_REPLIES * 8 + 8];
static int g_nreplies;
static char g_probe_reply[16] = "-";

/* a / e<errno> / t / g<errno>: what came back for one call (see the header) */
static void reply_status(int rc, int held, char *out, size_t cap) {
    if (held || rc == ETIMEDOUT) snprintf(out, cap, "t");
    else if (rc == EOK) snprintf(out, cap, "a");
    else if (rc == ESRCH || rc == EBADF || rc == ENOTCONN || rc == EFAULT)
        snprintf(out, cap, "g%d", rc);
    else snprintf(out, cap, "e%d", rc);
}

static void note_reply(int rc) {
    char one[16];
    size_t used = strlen(g_replies);
    if (g_nreplies == MAX_REPLIES) {
        snprintf(g_replies + used, sizeof(g_replies) - used, "+");
        g_nreplies++;
    }
    if (g_nreplies > MAX_REPLIES) return;
    reply_status(rc, 0, one, sizeof(one));
    snprintf(g_replies + used, sizeof(g_replies) - used, "%s%s", g_nreplies ? "," : "", one);
    g_nreplies++;
}

static void replies_reset(void) {
    g_replies[0] = 0; g_nreplies = 0;
    snprintf(g_probe_reply, sizeof(g_probe_reply), "-");
}

/* A call is held. Is the driver stuck, or does it only keep this one client
 * waiting (a read with nothing to read is answered when there is something)?
 * A helper process answers that: it sends the valid probe on a fresh
 * connection and says whether it was answered. The helper is forked when the
 * agent starts, before the agent has any connection to the driver, and is
 * asked through a shared mapping. It cannot be started at the moment of need:
 * on the guest, starting a process from one that holds a connection to a
 * silent driver was itself held (seen 27 Nov 2026). */
struct helper_shm { volatile unsigned req, done; volatile int ok; volatile int child_done, child_rc; };
static struct helper_shm *g_help;

static pid_t g_agent_pid;

static void helper_loop(void) {
    static unsigned char buf[MAX_LINE];
    unsigned seen = 0;
    for (;;) {
        struct timespec ts = { 0, 10000000L };
        nanosleep(&ts, NULL);
        while (waitpid(-1, NULL, WNOHANG) > 0) {}
        if (kill(g_agent_pid, 0) != 0) _exit(0);   /* the agent is gone */
        unsigned req = g_help->req;
        if (req == seen) continue;
        seen = req;
        g_help->child_done = 0;
        pid_t c = fork();
        if (c == 0) {
            int len = pf_unhex(g_probe_hex, buf, sizeof(buf));
            uint64_t to = 300000000ull;
            TimerTimeout(CLOCK_MONOTONIC, _NTO_TIMEOUT_SEND | _NTO_TIMEOUT_REPLY, NULL, &to, NULL);
            int fd = open(g_path, O_RDWR);
            int rc = fd < 0 ? errno : EOK;
            if (fd >= 0) {
                TimerTimeout(CLOCK_MONOTONIC, _NTO_TIMEOUT_SEND | _NTO_TIMEOUT_REPLY, NULL, &to, NULL);
                rc = pf_request(fd, g_probe_dcmd_hex, buf, len < 0 ? 0 : (size_t)len, sizeof(buf), NULL);
            }
            g_help->child_rc = rc;
            g_help->child_done = 1;
            _exit(0);          /* no close(): it would be held by a stuck driver */
        }
        for (int i = 0; i < 45 && !g_help->child_done; i++) {
            struct timespec t2 = { 0, 10000000L };
            nanosleep(&t2, NULL);
        }
        g_help->ok = g_help->child_done && g_help->child_rc == EOK;
        if (c > 0 && !g_help->child_done) kill(c, SIGKILL);   /* takes effect once it is let go */
        g_help->done = req;
    }
}

static void helper_start(void) {
    if (!g_probe_dcmd_hex) return;
    g_help = mmap(NULL, sizeof(*g_help), PROT_READ | PROT_WRITE, MAP_SHARED | MAP_ANON, -1, 0);
    if (g_help == MAP_FAILED) { g_help = NULL; return; }
    memset(g_help, 0, sizeof(*g_help));
    g_agent_pid = getpid();
    pid_t h = fork();
    if (h == 0) { helper_loop(); _exit(0); }
    if (h < 0) g_help = NULL;
}

/* 1 = a new client's valid probe was answered while the call was held */
static int serving_elsewhere(void) {
    if (!g_help) return 0;
    unsigned req = g_help->req + 1;
    g_help->req = req;
    for (int i = 0; i < 70; i++) {                 /* the helper answers within ~470 ms */
        if (g_help->done == req) return g_help->ok;
        struct timespec ts = { 0, 10000000L };
        nanosleep(&ts, NULL);
    }
    return 0;
}

static void call_begin(void) { g_call_since = now_ns(); }
static void call_end(void)   { g_call_since = 0; }

static void *stuck_watch(void *arg) {
    (void)arg;
    for (;;) {
        struct timespec ts = { 0, 50000000L };
        nanosleep(&ts, NULL);
        uint64_t since = g_call_since;
        pid_t pid = g_watch_pid;
        if (since && pid > 0 && now_ns() - since > STUCK_NS) {
            g_held_serving = serving_elsewhere();
            g_stuck = 1;
            g_call_since = 0;              /* one kill per stuck call */
            kill(pid, SIGKILL);
        }
    }
    return NULL;
}

static int map_cov(void) {
    const char *name = getenv("PF_COV_SHM"); if (!name) name = "/pf_cov";
    for (int i = 0; i < 50 && cov_map == NULL; i++) {   /* wait for the driver to create it */
        int fd = shm_open(name, O_RDWR, 0600);
        if (fd >= 0) {
            void *p = mmap(NULL, PF_COV_SIZE, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
            close(fd);
            if (p != MAP_FAILED) { cov_map = p; break; }
        }
        usleep(20000);
    }
    return cov_map ? 0 : -1;
}

static void cov_reset(void) { if (cov_map) memset(cov_map, 0, PF_COV_SIZE); }

/* fold this input's hit map into the cumulative map; return newly-set buckets.
 * *raw_out = buckets this input hit; *total_out = cumulative distinct buckets. */
static unsigned cov_harvest(unsigned *total_out, unsigned *raw_out) {
    unsigned neu = 0, total = 0, raw = 0;
    for (uint32_t i = 0; i < PF_COV_SIZE; i++) {
        if (cov_map && cov_map[i]) {
            raw++;
            if (!cov_cumulative[i]) { cov_cumulative[i] = 1; neu++; }
        }
        if (cov_cumulative[i]) total++;
    }
    *total_out = total;
    *raw_out = raw;
    return neu;
}

static int dev_open(const char *path) {
    call_begin();
    /* close-on-exec: a process started from here (the "is it still serving"
     * check) must not inherit this descriptor. Inheriting it sends the driver
     * a message, and a driver that has gone silent never answers that either:
     * the spawn itself would be held. */
    int fd = open(path, O_RDWR | O_CLOEXEC);
    call_end();
    return fd;
}

static void dev_close(int fd) {
    call_begin();
    close(fd);
    call_end();
}

static int dev_open_wait(const char *path, int tries) {
    for (int i = 0; i < tries; i++) {
        int fd = dev_open(path);
        if (fd >= 0) return fd;
        usleep(50000);
    }
    return -1;
}

static void close_slots(void) {
    for (int i = 0; i < MAX_SLOTS; i++) { if (g_fd[i] >= 0) dev_close(g_fd[i]); g_fd[i] = -1; }
}

static int spawn_driver(void) {
    close_slots();
    /* Redirect the driver's stdout/stderr to a log file so it never holds the
     * agent's ssh channel open (which would stall the host after DONE). */
    posix_spawn_file_actions_t fa;
    posix_spawn_file_actions_init(&fa);
    posix_spawn_file_actions_addopen(&fa, 1, "drv.log", O_WRONLY | O_CREAT | O_APPEND, 0644);
    posix_spawn_file_actions_adddup2(&fa, 1, 2);
    /* `on -ad` switches ASLR off so the coverage runtime's PC hash is stable.
     * PF_PLAIN_SPAWN=1 starts the driver as it is (a binary-only target that
     * is not instrumented has no use for it). */
    char *argv_on[] = { "on", "-ad", (char *)g_driver, (char *)g_path, NULL };
    char *argv_plain[] = { (char *)g_driver, (char *)g_path, NULL };
    int rc = getenv("PF_PLAIN_SPAWN")
        ? posix_spawn(&g_pid, g_driver, &fa, NULL, argv_plain, environ)
        : posix_spawnp(&g_pid, "on", &fa, NULL, argv_on, environ);
    posix_spawn_file_actions_destroy(&fa);
    if (rc != 0) { g_pid = -1; g_watch_pid = -1; return -1; }
    g_stuck = 0;
    g_held_serving = 0;
    g_watch_pid = g_pid;
    int fd = dev_open_wait(g_path, 200);     /* up to ~10 s */
    if (fd < 0) return -1;
    dev_close(fd);
    return 0;
}

/* true if the driver process is still alive; fills *sig with the term signal */
static int driver_alive(int *sig) {
    if (g_pid <= 0) return 0;
    int st; pid_t r = waitpid(g_pid, &st, WNOHANG);
    if (r == 0) return 1;
    if (r == g_pid) { *sig = WIFSIGNALED(st) ? WTERMSIG(st) : 0; g_pid = -1; g_watch_pid = -1; return 0; }
    return 0;
}

static int from_hex(const char *s, unsigned char *out, int cap) {
    if (!strcmp(s, "-")) return 0;
    int n = strlen(s); if (n % 2 || n / 2 > cap) return -1;
    for (int i = 0; i < n / 2; i++) { unsigned v; if (sscanf(s + 2 * i, "%2x", &v) != 1) return -1; out[i] = v; }
    return n / 2;
}

/* run one op line; return 0 ok, negative on a transport error we ignore */
static void run_op(char *line) {
    static unsigned char buf[MAX_LINE];
    char k; int slot = 0;
    if (sscanf(line, " %c %d", &k, &slot) < 1) return;
    if (slot < 0 || slot >= MAX_SLOTS) slot = 0;
    uint64_t to = 500000000ull;
    if (k == 'O') {
        char path[256] = {0};
        if (sscanf(line, " O %d %255s", &slot, path) == 2) {
            if (g_fd[slot] >= 0) dev_close(g_fd[slot]);
            g_fd[slot] = dev_open(path[0] ? path : g_path);
        }
    } else if (k == 'C') {
        if (g_fd[slot] >= 0) { dev_close(g_fd[slot]); g_fd[slot] = -1; }
    } else if (k == 'D') {
        unsigned dcmd; char hex[MAX_LINE];
        if (sscanf(line, " D %d %x %s", &slot, &dcmd, hex) == 3) {
            int len = from_hex(hex, buf, sizeof(buf)); if (len < 0) return;
            if (g_fd[slot] < 0) g_fd[slot] = dev_open(g_path);
            if (g_fd[slot] >= 0) {
                call_begin();
                TimerTimeout(CLOCK_MONOTONIC, _NTO_TIMEOUT_SEND | _NTO_TIMEOUT_REPLY, NULL, &to, NULL);
                int rc = devctl(g_fd[slot], (int)dcmd, buf, len, NULL);
                call_end();
                note_reply(g_stuck ? ETIMEDOUT : rc);
            }
        }
    } else if (k == 'W') {
        unsigned off; char hex[MAX_LINE];
        if (sscanf(line, " W %d %u %s", &slot, &off, hex) == 3) {
            int len = from_hex(hex, buf, sizeof(buf)); if (len < 0) return;
            if (g_fd[slot] < 0) g_fd[slot] = dev_open(g_path);
            if (g_fd[slot] >= 0) {
                call_begin();
                lseek(g_fd[slot], off, SEEK_SET);
                int rc = write(g_fd[slot], buf, len) < 0 ? errno : EOK;
                call_end();
                note_reply(g_stuck ? ETIMEDOUT : rc);
            }
        }
    } else if (k == 'R') {
        unsigned nb, off;
        if (sscanf(line, " R %d %u %u", &slot, &nb, &off) == 3) {
            if (nb > sizeof(buf)) nb = sizeof(buf);
            if (g_fd[slot] < 0) g_fd[slot] = dev_open(g_path);
            if (g_fd[slot] >= 0) {
                call_begin();
                lseek(g_fd[slot], off, SEEK_SET);
                int rc = read(g_fd[slot], buf, nb) < 0 ? errno : EOK;
                call_end();
                note_reply(g_stuck ? ETIMEDOUT : rc);
            }
        }
    }
}

/* ok / hang: a valid probe message must still get a timely reply. The reply
 * status of the probe goes to g_probe_reply: an error reply to the valid
 * probe keeps the verdict "ok" (the driver is alive and answering), and is
 * reported as "e<errno>" next to it instead of being folded into "accepted". */
static const char *probe_verdict(void) {
    if (!g_probe_dcmd_hex) return "ok";
    static unsigned char buf[MAX_LINE];
    int len = from_hex(g_probe_hex, buf, sizeof(buf));
    int fd = dev_open(g_path);
    if (g_stuck) return "hang";          /* the open itself was held by the driver */
    if (fd < 0) return "crash";          /* device gone: server died servicing the path */
    uint64_t to = 500000000ull;
    call_begin();
    TimerTimeout(CLOCK_MONOTONIC, _NTO_TIMEOUT_SEND | _NTO_TIMEOUT_REPLY, NULL, &to, NULL);
    int rc = pf_request(fd, g_probe_dcmd_hex, buf, len < 0 ? 0 : (size_t)len, sizeof(buf), NULL);
    call_end();
    reply_status(rc, g_stuck, g_probe_reply, sizeof(g_probe_reply));
    dev_close(fd);
    if (g_stuck) return "hang";          /* received and never answered */
    if (rc == EOK) return "ok";
    if (rc == ETIMEDOUT) return "hang";
    /* ESRCH/EBADF/ENOTCONN/EFAULT: the server died while replying (e.g. a
     * corrupted-state fault that only triggers on the next use). */
    if (rc == ESRCH || rc == EBADF || rc == ENOTCONN || rc == EFAULT)
        return "crash";
    return "ok";                         /* an error reply (EINVAL etc.): alive; probe=e<errno> */
}

int main(int argc, char **argv) {
    if (argc < 4) {
        fprintf(stderr, "usage: %s <driver> <path> <batch> [probe-dcmd-hex probe-hex]\n", argv[0]);
        return 2;
    }
    g_driver = argv[1]; g_path = argv[2];
    const char *batch = argv[3];
    if (argc >= 6) { g_probe_dcmd_hex = argv[4]; g_probe_hex = argv[5]; }
    int respawn_every = (argc >= 7) ? atoi(argv[6]) : 1;
    for (int i = 0; i < MAX_SLOTS; i++) g_fd[i] = -1;

    helper_start();            /* before any thread and any connection to the driver */
    pthread_t watcher;
    if (pthread_create(&watcher, NULL, stuck_watch, NULL) != 0) {
        printf("AGENT_ERROR no watcher thread\n"); return 1;
    }
    if (spawn_driver() != 0) { printf("AGENT_ERROR spawn/attach failed\n"); return 1; }
    /* Coverage map is optional: an instrumented driver creates it and we report
     * new/total edges; a non-instrumented driver has none, so we run without
     * coverage feedback (new=total=0) and still deliver verdicts. */
    if (map_cov() != 0) fprintf(stderr, "pf_agent: no coverage map (uninstrumented driver)\n");

    /* "-" streams sequences from stdin so one long-lived agent serves a whole
     * coverage-guided run with a persistent cumulative map; a path reads a
     * fixed batch file (used by the quick on-target checks). */
    FILE *f = strcmp(batch, "-") == 0 ? stdin : fopen(batch, "r");
    if (!f) { printf("AGENT_ERROR no batch file\n"); return 1; }

    char line[MAX_LINE];
    int idx = 0;
    unsigned total = 0;
    cov_reset();
    while (fgets(line, sizeof(line), f)) {
        if (line[0] == '.' ) {                 /* end of one sequence */
            int sig = 0;
            const char *verdict;
            /* an op of the sequence was held: a hang, unless the driver went
             * on answering a new client the whole time ("held": that client
             * waits by design; counted, not a finding) */
            if (g_stuck) verdict = g_held_serving ? "held" : "hang";
            else if (!driver_alive(&sig)) verdict = "crash";
            else {
                verdict = probe_verdict();         /* may trip a deferred fault */
                if (g_stuck && g_held_serving) verdict = "held";
                else if (!driver_alive(&sig) && strcmp(verdict, "hang") != 0) verdict = "crash";
            }
            int was_stuck = g_stuck;
            unsigned raw = 0;
            unsigned neu = cov_harvest(&total, &raw);
            const char *replies = g_nreplies ? g_replies : "-";
            if (!strcmp(verdict, "crash"))
                printf("R %d verdict=crash new=%u total=%u raw=%u exit=%d replies=%s probe=%s\n",
                       idx, neu, total, raw, sig, replies, g_probe_reply);
            else
                printf("R %d verdict=%s new=%u total=%u raw=%u replies=%s probe=%s\n",
                       idx, verdict, neu, total, raw, replies, g_probe_reply);
            fflush(stdout);
            replies_reset();
            close_slots();                         /* fresh connections per sequence */
            idx++;
            int need_fresh = !strcmp(verdict, "crash") || was_stuck
                || (respawn_every > 0 && idx % respawn_every == 0);
            if (need_fresh) {
                if (g_pid > 0) { kill(g_pid, SIGKILL); waitpid(g_pid, NULL, 0); g_pid = -1; }
                if (spawn_driver() != 0) { printf("AGENT_ERROR respawn failed\n"); break; }
            }
            cov_reset();
            continue;
        }
        run_op(line);
    }
    fclose(f);
    close_slots();
    if (g_pid > 0) { kill(g_pid, SIGKILL); waitpid(g_pid, NULL, 0); }
    printf("DONE total=%u\n", total);
    return 0;
}
