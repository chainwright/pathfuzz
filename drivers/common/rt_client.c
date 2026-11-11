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
 * usage: rt_client <path> <seconds> [period_us=1000] [deadline_us=1000]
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

#include "../sensor_rm/sensor_msg.h"

static uint64_t now_ns(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000000000ull + ts.tv_nsec;
}

int main(int argc, char **argv) {
    if (argc < 3) {
        fprintf(stderr, "usage: %s <path> <seconds> [period_us] [deadline_us]\n", argv[0]);
        return 2;
    }
    const char *path = argv[1];
    double secs = atof(argv[2]);
    uint64_t period = (argc > 3 ? strtoull(argv[3], NULL, 10) : 1000) * 1000ull;
    uint64_t deadline = (argc > 4 ? strtoull(argv[4], NULL, 10) : 1000) * 1000ull;
    uint64_t reply_budget = 50ull * 1000000ull;   /* a stuck target shows as 50 ms blocks */

    struct sched_param sp = { .sched_priority = 30 };
    pthread_setschedparam(pthread_self(), SCHED_FIFO, &sp);

    uint64_t ticks = (uint64_t)(secs * 1e9 / (double)period);
    uint64_t ok = 0, missed = 0, failed = 0, late_wakeups = 0, reopen = 0;
    uint64_t max_block = 0, sum_lat = 0;
    uint64_t first_fail = 0, outage_start = 0, max_outage = 0, outages = 0;
    int last_errno = 0;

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
            struct sensor_read rd = { 0, 1, sizeof(uint32_t), 0 };
            TimerTimeout(CLOCK_MONOTONIC, _NTO_TIMEOUT_SEND | _NTO_TIMEOUT_REPLY,
                         NULL, &reply_budget, NULL);
            rc = devctl(fd, DCMD_SENSOR_READ, &rd, sizeof(rd), NULL);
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
        } else {
            failed++; missed++; last_errno = rc;
            if (!first_fail) first_fail = t1;
            if (!outage_start) { outage_start = t1; outages++; }
        }
    }
    uint64_t end = now_ns();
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
