/*
 * test_sensor_negative.c -- negative tests for /dev/sensor, written by hand.
 * One devctl per case. Lengths are hard-coded from sensor_msg.h.
 * Each case checks the reply code only.
 *
 * Illustration only. We, the Pathfuzz authors, wrote this file for the
 * Pathfuzz film (Dec 2026) to show one common way of testing by hand.
 * We have not compiled or run it. The tool and its tests do not use it.
 */
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <devctl.h>
#include "sensor_msg.h"

static int fd;
static int failures;

#define EXPECT_ERR(name, rc, want)                                        \
    do {                                                                  \
        if ((rc) != (want)) {                                             \
            printf("FAIL %-28s got %d want %d\n", name, rc, want);        \
            failures++;                                                   \
        } else {                                                          \
            printf("ok   %s\n", name);                                    \
        }                                                                 \
    } while (0)

/* case 1: nbytes larger than data[] (64) */
static void test_config_nbytes_too_big(void)
{
    struct sensor_config c;
    memset(&c, 0, sizeof c);
    c.type = SENSOR_CONFIG_TYPE;
    c.version = SENSOR_CONFIG_VERSION;
    c.nbytes = 65;
    int rc = devctl(fd, DCMD_SENSOR_CONFIG, &c, sizeof c, NULL);
    EXPECT_ERR("config nbytes=65", rc, EINVAL);
}

/* case 2: nbytes way over */
static void test_config_nbytes_huge(void)
{
    struct sensor_config c;
    memset(&c, 0, sizeof c);
    c.type = SENSOR_CONFIG_TYPE;
    c.version = SENSOR_CONFIG_VERSION;
    c.nbytes = 4096;
    int rc = devctl(fd, DCMD_SENSOR_CONFIG, &c, sizeof c, NULL);
    EXPECT_ERR("config nbytes=4096", rc, EINVAL);
}

/* case 3: reserved field not zero */
static void test_config_zero_not_zero(void)
{
    struct sensor_config c;
    memset(&c, 0, sizeof c);
    c.type = SENSOR_CONFIG_TYPE;
    c.version = SENSOR_CONFIG_VERSION;
    c.nbytes = 8;
    c.zero = 1;
    int rc = devctl(fd, DCMD_SENSOR_CONFIG, &c, sizeof c, NULL);
    EXPECT_ERR("config zero=1", rc, EINVAL);
}

/* case 4: wrong version */
static void test_config_bad_version(void)
{
    struct sensor_config c;
    memset(&c, 0, sizeof c);
    c.type = SENSOR_CONFIG_TYPE;
    c.version = 7;
    c.nbytes = 8;
    int rc = devctl(fd, DCMD_SENSOR_CONFIG, &c, sizeof c, NULL);
    EXPECT_ERR("config version=7", rc, EINVAL);
}

/* case 5: read past the ring (16 samples) */
static void test_read_offset_past_ring(void)
{
    struct sensor_read r = { .sample_offset = 16, .sample_count = 1,
                             .sample_size = 4, .reserved = 0 };
    int rc = devctl(fd, DCMD_SENSOR_READ, &r, sizeof r, NULL);
    EXPECT_ERR("read offset=16", rc, EINVAL);
}

/* case 6: count runs off the end */
static void test_read_count_wraps(void)
{
    struct sensor_read r = { .sample_offset = 15, .sample_count = 2,
                             .sample_size = 4, .reserved = 0 };
    int rc = devctl(fd, DCMD_SENSOR_READ, &r, sizeof r, NULL);
    EXPECT_ERR("read offset=15 count=2", rc, EINVAL);
}

/* case 7: sample_size 0 */
static void test_read_size_zero(void)
{
    struct sensor_read r = { .sample_offset = 0, .sample_count = 1,
                             .sample_size = 0, .reserved = 0 };
    int rc = devctl(fd, DCMD_SENSOR_READ, &r, sizeof r, NULL);
    EXPECT_ERR("read size=0", rc, EINVAL);
}

/* TODO: offset + count overflow, count = 0xffffffff, short message,
 * reserved != 0 on read, two clients at once ... */

int main(void)
{
    fd = open("/dev/sensor", O_RDWR);
    if (fd < 0) { perror("open /dev/sensor"); return 2; }
    test_config_nbytes_too_big();
    test_config_nbytes_huge();
    test_config_zero_not_zero();
    test_config_bad_version();
    test_read_offset_past_ring();
    test_read_count_wraps();
    test_read_size_zero();
    printf("%d failure(s)\n", failures);
    return failures ? 1 : 0;
}
