/*
 * rt_client — a healthy 1 kHz client (the real-time cost meter).
 *
 * While a test message is delivered to a target resource manager, this client
 * issues one well-formed DCMD_SENSOR_READ every period and records what the
 * target's fault costs it: missed deadlines, the longest blocked request, and
 * the outage (first failure -> next success, i.e. restart time when the target
 * runs under a supervisor). A request that fails, or takes longer than the
 * deadline from issue to reply, is a missed deadline. A period the client itself woke up too late
 * for is counted separately (late_wakeups); we did not isolate their cause in
 * our emulated setup, and they are reported so the baseline is visible.
 *
 * Per-tick log ("Deadline budget, live"): with a <ticklog> path the client also
 * records every tick (on time / late / failed, latency, how late it woke up).
 * Records are kept in a pre-touched array and written only after the loop, so
 * logging adds no I/O to the loop being measured. Format (host parser:
 * src/pathfuzz/timeline.py):
 *   # pf-ticks v1 lane=<name> path=<path> period_us=.. deadline_us=.. ticks=N start_ns=T
 *   <tick> <issue_time_us since start> <o|l|f> <latency_us> <wake_late_us>
 *
 * The request it sends each tick is the target's valid probe message, passed
 * as <dcmd-hex> <payload-hex> (from target.json's probe seed), so the client is
 * not tied to one driver's header.
 *
 * Bounded by construction ("a silent driver cannot hold the meter"). Per the
 * QNX documentation, a client whose request the server has received waits for
 * the reply: the resource-manager library creates its channel with
 * _NTO_CHF_UNBLOCK, so a timeout or a signal only sends the server an unblock
 * pulse (docs/SILENT_DRIVER_2026-11-27.md has the sources). Our iteration-3
 * meter, which made its requests from the process that reports the result,
 * stalled on a silent driver for exactly that reason. So the 1 kHz loop runs in a child process that owns the connection, and the
 * parent owns the result: both share one anonymous mapping. If the loop has
 * not come back when the run time is over, the parent counts every period
 * since the blocked request as a missed deadline, reports `blocked_at_end`,
 * prints the result and exits on time. The child is left to the kernel; it
 * disappears when the driver is killed or replies.
 *
 * A request that fails after being outstanding for more than one period
 * (a timeout while SEND-blocked, or a blocked request released because the
 * driver was killed) is charged for the periods it covered: each is a missed
 * deadline and an 'f' tick, and the loop resumes at the current period
 * (`blocked_ticks` in the result). Before iteration 4 such a request counted as one
 * miss and the loop ran late; no committed run of the first two drivers
 * contains one, because they fail fast.
 *
 * usage: rt_client <path> <seconds> <period_us> <deadline_us> <ticklog|-> <lane>
 *                  <dcmd-hex> <payload-hex>
 * output: one JSON object on stdout.
 */
#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <sched.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include <signal.h>
#include <devctl.h>
#include <sys/mman.h>
#include <sys/neutrino.h>

#include "pf_probe.h"
#include <sys/wait.h>

#define MAX_PAYLOAD 1024
#define REPLY_BUDGET_NS (50ull * 1000000ull)   /* kernel timeout on each request */
#define END_GRACE_NS    (100ull * 1000000ull)  /* parent waits this long past the run */

struct tick_rec { uint32_t t_us, lat_us, wake_us; char code; };

/* Written by the loop (child), read by the parent after the child has exited
 * or has been found blocked in a request. */
struct shared {
    volatile uint64_t start, end;
    volatile uint64_t call_t0;        /* issue time of the request in flight, 0 = none */
    volatile uint64_t call_tick;      /* its tick number */
    volatile int finished;            /* the loop ran to its last tick */
    volatile int abandoned;           /* the parent has taken over the result */
    uint64_t ok, missed, failed, late_wakeups, reopen, blocked_ticks;
    uint64_t max_block, sum_lat, first_fail, outage_start, max_outage, outages;
    int last_errno;
    struct tick_rec recs[];
};

static uint64_t now_ns(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000000000ull + ts.tv_nsec;
}

/* The 1 kHz loop. Runs in the child; every result goes to the shared mapping. */
static void run_loop(struct shared *sh, const char *path, uint64_t ticks, uint64_t period,
                     uint64_t deadline, const char *kind, const unsigned char *probe, int plen) {
    static unsigned char buf[MAX_PAYLOAD];
    struct tick_rec *recs = sh->recs;
    uint64_t reply_budget = REPLY_BUDGET_NS;      /* a stuck target shows as 50 ms blocks */
    struct sched_param sp = { .sched_priority = 30 };
    pthread_setschedparam(pthread_self(), SCHED_FIFO, &sp);

    int fd = open(path, O_RDWR);
    uint64_t start = now_ns();
    uint64_t next = start + period;
    sh->start = start;

    for (uint64_t i = 0; i < ticks; i++, next += period) {
        struct timespec ts = { (time_t)(next / 1000000000ull), (long)(next % 1000000000ull) };
        clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, &ts, NULL);
        uint64_t t0 = now_ns();
        if (t0 > next + deadline) { sh->late_wakeups++; }

        int rc;
        sh->call_tick = i;
        sh->call_t0 = t0;
        if (fd < 0) {
            fd = open(path, O_RDWR);
            sh->reopen++;
        }
        if (fd < 0) {
            rc = errno;
        } else {
            memcpy(buf, probe, (size_t)plen);   /* a reply may overwrite the buffer */
            TimerTimeout(CLOCK_MONOTONIC, _NTO_TIMEOUT_SEND | _NTO_TIMEOUT_REPLY,
                         NULL, &reply_budget, NULL);
            rc = pf_request(fd, kind, buf, (size_t)plen, sizeof(buf), NULL);
            if (rc != EOK && rc != ETIMEDOUT) { close(fd); fd = -1; }
        }
        uint64_t t1 = now_ns();
        if (sh->abandoned) _exit(0);            /* the parent already reported this run */
        sh->call_t0 = 0;
        uint64_t lat = t1 - t0;
        if (lat > sh->max_block) sh->max_block = lat;

        if (rc == EOK) {
            sh->ok++; sh->sum_lat += lat;
            if (sh->outage_start) {
                uint64_t o = t1 - sh->outage_start;
                if (o > sh->max_outage) sh->max_outage = o;
                sh->outage_start = 0;
            }
            /* Deadline is measured from the moment the request was issued, so
             * our client's own wake-up jitter (late_wakeups) is not charged to
             * the target. This describes our client in our emulated setup, not
             * QNX scheduling. */
            if (lat > deadline) sh->missed++;
            recs[i].code = lat > deadline ? 'l' : 'o';
        } else {
            recs[i].code = 'f';
            sh->failed++; sh->missed++; sh->last_errno = rc;
            /* a failure starts when its request was issued (for a fast error
             * reply that is the same instant; for a blocked request it is not) */
            if (!sh->first_fail) sh->first_fail = t0;
            if (!sh->outage_start) { sh->outage_start = t0; sh->outages++; }
        }
        recs[i].t_us = (uint32_t)((t0 - start) / 1000);
        recs[i].lat_us = (uint32_t)(lat / 1000);
        recs[i].wake_us = t0 > next ? (uint32_t)((t0 - next) / 1000) : 0;

        /* A request that was outstanding for more than a period: the periods
         * it covered had no request at all, so each is a missed deadline.
         * Charge them and resume at the current period instead of running the
         * backlog late. This holds whether the request finally failed (a
         * timeout or a killed driver) or finally succeeded late: a handler
         * that keeps every reply slow costs the client every period it blocks,
         * so the deadline budget sees it without needing the watchdog. The
         * covered periods are 'f' after a failure (no reply came) and 'l'
         * after a slow success (the reply came, just far too late). */
        if (lat > period) {
            uint64_t cur = (t1 - start) / period;         /* period we are in now */
            if (cur > ticks) cur = ticks;
            int req_failed = (rc != EOK);
            for (uint64_t j = i + 1; j < cur; j++) {
                recs[j].code = req_failed ? 'f' : 'l';
                recs[j].t_us = (uint32_t)(j * period / 1000);
                sh->missed++; sh->blocked_ticks++;
                if (req_failed) sh->failed++;
            }
            if (cur > i + 1) {
                next += (cur - 1 - i) * period;
                i = cur - 1;
            }
        }
    }
    sh->end = now_ns();
    sh->finished = 1;
}

int main(int argc, char **argv) {
    if (argc < 9) {
        fprintf(stderr, "usage: %s <path> <seconds> <period_us> <deadline_us> "
                        "<ticklog|-> <lane> <dcmd-hex|w|r<n>> <payload-hex|->\n", argv[0]);
        return 2;
    }
    const char *path = argv[1];
    double secs = atof(argv[2]);
    uint64_t period = strtoull(argv[3], NULL, 10) * 1000ull;
    uint64_t deadline = strtoull(argv[4], NULL, 10) * 1000ull;
    const char *ticklog = strcmp(argv[5], "-") ? argv[5] : NULL;
    const char *lane = argv[6];
    const char *kind = argv[7];
    static unsigned char probe[MAX_PAYLOAD];
    int plen = pf_unhex(argv[8], probe, sizeof(probe));
    if (plen < 0 || period == 0) { fprintf(stderr, "bad probe payload or period\n"); return 2; }
    uint64_t ticks = (uint64_t)(secs * 1e9 / (double)period);

    struct sched_param sp = { .sched_priority = 30 };
    pthread_setschedparam(pthread_self(), SCHED_FIFO, &sp);

    size_t map_len = sizeof(struct shared) + (size_t)ticks * sizeof(struct tick_rec);
    struct shared *sh = mmap(NULL, map_len, PROT_READ | PROT_WRITE, MAP_SHARED | MAP_ANON, -1, 0);
    if (sh == MAP_FAILED) { perror("mmap"); return 1; }
    memset(sh, 0, map_len);                           /* touch the pages now */
    struct tick_rec *recs = sh->recs;

    sigset_t chld;
    sigemptyset(&chld);
    sigaddset(&chld, SIGCHLD);
    sigprocmask(SIG_BLOCK, &chld, NULL);

    pid_t loop = fork();
    if (loop < 0) { perror("fork"); return 1; }
    if (loop == 0) {
        run_loop(sh, path, ticks, period, deadline, kind, probe, plen);
        _exit(0);
    }

    /* Parent: no connection to the driver, so nothing the driver does can hold
     * it. One sleep until the run must be over; SIGCHLD ends it early. */
    uint64_t wait_ns = (uint64_t)(secs * 1e9) + REPLY_BUDGET_NS + END_GRACE_NS;
    uint64_t wait_until = now_ns() + wait_ns;
    int reaped = 0;
    for (;;) {
        int st;
        if (waitpid(loop, &st, WNOHANG) == loop) { reaped = 1; break; }
        uint64_t t = now_ns();
        if (t >= wait_until) break;
        uint64_t left = wait_until - t;
        struct timespec to = { (time_t)(left / 1000000000ull), (long)(left % 1000000000ull) };
        sigtimedwait(&chld, NULL, &to);
    }

    int blocked_at_end = 0;
    if (!reaped || !sh->finished) {
        /* The loop is still inside a request (or died). Take over the result. */
        sh->abandoned = 1;
        uint64_t t0 = sh->call_t0, i0 = sh->call_tick;
        uint64_t nominal_end = sh->start + ticks * period;
        if (!reaped && t0 && i0 < ticks) {
            blocked_at_end = 1;
            for (uint64_t j = i0; j < ticks; j++) {
                recs[j].code = 'f';
                if (j > i0) recs[j].t_us = (uint32_t)(j * period / 1000);
            }
            recs[i0].t_us = (uint32_t)((t0 - sh->start) / 1000);
            recs[i0].lat_us = (uint32_t)((nominal_end > t0 ? nominal_end - t0 : 0) / 1000);
            uint64_t n = ticks - i0;
            sh->failed += n; sh->missed += n; sh->blocked_ticks += n - 1;
            sh->last_errno = ETIMEDOUT;
            if (!sh->first_fail) sh->first_fail = t0;
            if (!sh->outage_start) { sh->outage_start = t0; sh->outages++; }
            if (nominal_end > t0 && nominal_end - t0 > sh->max_block) sh->max_block = nominal_end - t0;
        }
        sh->end = nominal_end;
        if (!reaped) kill(loop, SIGKILL);   /* takes effect once the kernel lets go of it */
    }

    uint64_t start = sh->start, end = sh->end;
    if (ticklog) {
        FILE *fh = fopen(ticklog, "w");
        if (fh) {
            fprintf(fh, "# pf-ticks v1 lane=%s path=%s period_us=%llu deadline_us=%llu "
                        "ticks=%llu start_ns=%llu\n", lane, path,
                    (unsigned long long)(period / 1000), (unsigned long long)(deadline / 1000),
                    (unsigned long long)ticks, (unsigned long long)start);
            for (uint64_t i = 0; i < ticks; i++)
                fprintf(fh, "%llu %u %c %u %u\n", (unsigned long long)i, recs[i].t_us,
                        recs[i].code ? recs[i].code : 'f', recs[i].lat_us, recs[i].wake_us);
            fclose(fh);
        }
    }
    uint64_t max_outage = sh->max_outage;
    int still_out = sh->outage_start != 0;
    if (still_out && end > sh->outage_start && end - sh->outage_start > max_outage)
        max_outage = end - sh->outage_start;

    printf("{\"ticks\":%llu,\"ok\":%llu,\"failed\":%llu,\"missed_deadlines\":%llu,"
           "\"late_wakeups\":%llu,\"max_block_us\":%llu,\"mean_ok_latency_us\":%llu,"
           "\"outages\":%llu,\"max_outage_ms\":%.3f,\"outage_open_at_end\":%s,"
           "\"first_fail_at_ms\":%.3f,\"last_errno\":%d,\"reopens\":%llu,"
           "\"elapsed_ms\":%.3f,\"period_us\":%llu,\"deadline_us\":%llu,"
           "\"blocked_ticks\":%llu,\"blocked_at_end\":%s}\n",
           (unsigned long long)ticks, (unsigned long long)sh->ok,
           (unsigned long long)sh->failed, (unsigned long long)sh->missed,
           (unsigned long long)sh->late_wakeups, (unsigned long long)(sh->max_block / 1000),
           (unsigned long long)(sh->ok ? sh->sum_lat / sh->ok / 1000 : 0),
           (unsigned long long)sh->outages, max_outage / 1e6, still_out ? "true" : "false",
           sh->first_fail ? (sh->first_fail - start) / 1e6 : -1.0, sh->last_errno,
           (unsigned long long)sh->reopen, (end - start) / 1e6,
           (unsigned long long)(period / 1000), (unsigned long long)(deadline / 1000),
           (unsigned long long)sh->blocked_ticks, blocked_at_end ? "true" : "false");
    return 0;
}
