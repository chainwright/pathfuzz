/*
 * rt_client — a healthy 1 kHz client (the real-time cost meter).
 *
 * While a test message is delivered to a target resource manager, this client
 * issues one well-formed DCMD_SENSOR_READ every period and records what the
 * target's fault costs it: missed deadlines, the longest blocked request, and
 * the outage (first failure -> next success, i.e. restart time when the target
 * runs under a supervisor). A request that fails, or takes longer than the
 * deadline from issue to reply, is a missed deadline. A period the client itself woke up too late
 * for is counted separately (late_wakeups): that is host/emulator jitter, not
 * the target's fault, and is reported so the baseline is visible.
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
#include <devctl.h>
#include <sys/neutrino.h>

#define MAX_PAYLOAD 1024

struct tick_rec { uint32_t t_us, lat_us, wake_us; char code; };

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

static uint64_t now_ns(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000000000ull + ts.tv_nsec;
}

int main(int argc, char **argv) {
    if (argc < 9) {
        fprintf(stderr, "usage: %s <path> <seconds> <period_us> <deadline_us> "
                        "<ticklog|-> <lane> <dcmd-hex> <payload-hex>\n", argv[0]);
        return 2;
    }
    const char *path = argv[1];
    double secs = atof(argv[2]);
    uint64_t period = strtoull(argv[3], NULL, 10) * 1000ull;
    uint64_t deadline = strtoull(argv[4], NULL, 10) * 1000ull;
    const char *ticklog = strcmp(argv[5], "-") ? argv[5] : NULL;
    const char *lane = argv[6];
    int dcmd = (int)strtoul(argv[7], NULL, 16);
    static unsigned char probe[MAX_PAYLOAD], buf[MAX_PAYLOAD];
    int plen = unhex(argv[8], probe, sizeof(probe));
    if (plen < 0 || period == 0) { fprintf(stderr, "bad probe payload or period\n"); return 2; }
    uint64_t reply_budget = 50ull * 1000000ull;   /* a stuck target shows as 50 ms blocks */

    struct sched_param sp = { .sched_priority = 30 };
    pthread_setschedparam(pthread_self(), SCHED_FIFO, &sp);

    uint64_t ticks = (uint64_t)(secs * 1e9 / (double)period);
    uint64_t ok = 0, missed = 0, failed = 0, late_wakeups = 0, reopen = 0;
    uint64_t max_block = 0, sum_lat = 0;
    uint64_t first_fail = 0, outage_start = 0, max_outage = 0, outages = 0;
    int last_errno = 0;
    struct tick_rec *recs = NULL;
    if (ticklog) {
        recs = malloc((size_t)ticks * sizeof(*recs));
        if (!recs) { perror("malloc"); return 1; }
        memset(recs, 0, (size_t)ticks * sizeof(*recs));   /* touch the pages now */
    }

    int fd = open(path, O_RDWR);
    uint64_t start = now_ns();
    uint64_t next = start + period;

    for (uint64_t i = 0; i < ticks; i++, next += period) {
        struct timespec ts = { (time_t)(next / 1000000000ull), (long)(next % 1000000000ull) };
        clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, &ts, NULL);
        uint64_t t0 = now_ns();
        if (t0 > next + deadline) { late_wakeups++; }

        int rc;
        if (fd < 0) {
            fd = open(path, O_RDWR);
            reopen++;
        }
        if (fd < 0) {
            rc = errno;
        } else {
            memcpy(buf, probe, (size_t)plen);   /* a reply may overwrite the buffer */
            TimerTimeout(CLOCK_MONOTONIC, _NTO_TIMEOUT_SEND | _NTO_TIMEOUT_REPLY,
                         NULL, &reply_budget, NULL);
            rc = devctl(fd, dcmd, buf, (size_t)plen, NULL);
            if (rc != EOK && rc != ETIMEDOUT) { close(fd); fd = -1; }
        }
        uint64_t t1 = now_ns();
        uint64_t lat = t1 - t0;
        if (lat > max_block) max_block = lat;

        if (rc == EOK) {
            ok++; sum_lat += lat;
            if (outage_start) {
                uint64_t o = t1 - outage_start;
                if (o > max_outage) max_outage = o;
                outage_start = 0;
            }
            /* Deadline is measured from the moment the request was issued, so
             * emulator wake-up jitter (late_wakeups) is not charged to the
             * target. Under QEMU/TCG the guest timer wakes late most ticks. */
            if (lat > deadline) missed++;
            if (recs) recs[i].code = lat > deadline ? 'l' : 'o';
        } else {
            if (recs) recs[i].code = 'f';
            failed++; missed++; last_errno = rc;
            if (!first_fail) first_fail = t1;
            if (!outage_start) { outage_start = t1; outages++; }
        }
        if (recs) {
            recs[i].t_us = (uint32_t)((t0 - start) / 1000);
            recs[i].lat_us = (uint32_t)(lat / 1000);
            recs[i].wake_us = t0 > next ? (uint32_t)((t0 - next) / 1000) : 0;
        }
    }
    uint64_t end = now_ns();
    if (recs) {
        FILE *fh = fopen(ticklog, "w");
        if (fh) {
            fprintf(fh, "# pf-ticks v1 lane=%s path=%s period_us=%llu deadline_us=%llu "
                        "ticks=%llu start_ns=%llu\n", lane, path,
                    (unsigned long long)(period / 1000), (unsigned long long)(deadline / 1000),
                    (unsigned long long)ticks, (unsigned long long)start);
            for (uint64_t i = 0; i < ticks; i++)
                fprintf(fh, "%llu %u %c %u %u\n", (unsigned long long)i, recs[i].t_us,
                        recs[i].code, recs[i].lat_us, recs[i].wake_us);
            fclose(fh);
        }
    }
    int still_out = outage_start != 0;
    if (still_out && end - outage_start > max_outage) max_outage = end - outage_start;

    printf("{\"ticks\":%llu,\"ok\":%llu,\"failed\":%llu,\"missed_deadlines\":%llu,"
           "\"late_wakeups\":%llu,\"max_block_us\":%llu,\"mean_ok_latency_us\":%llu,"
           "\"outages\":%llu,\"max_outage_ms\":%.3f,\"outage_open_at_end\":%s,"
           "\"first_fail_at_ms\":%.3f,\"last_errno\":%d,\"reopens\":%llu,"
           "\"elapsed_ms\":%.3f,\"period_us\":%llu,\"deadline_us\":%llu}\n",
           (unsigned long long)ticks, (unsigned long long)ok,
           (unsigned long long)failed, (unsigned long long)missed,
           (unsigned long long)late_wakeups, (unsigned long long)(max_block / 1000),
           (unsigned long long)(ok ? sum_lat / ok / 1000 : 0),
           (unsigned long long)outages, max_outage / 1e6, still_out ? "true" : "false",
           first_fail ? (first_fail - start) / 1e6 : -1.0, last_errno,
           (unsigned long long)reopen, (end - start) / 1e6,
           (unsigned long long)(period / 1000), (unsigned long long)(deadline / 1000));
    return 0;
}
