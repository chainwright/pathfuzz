/*
 * /dev/ring — third test resource manager for Pathfuzz (QNX 8.0).
 *
 * A sample ring with one planted defect of a third kind: nothing is overrun
 * and nothing faults; the driver goes silent. A producer thread buffers one
 * sample per millisecond until the ring holds RING_CAPACITY of them (after
 * that the oldest is replaced). A read is answered once at least `min_count`
 * samples are buffered, and the handler waits for that inside the driver's
 * only dispatch thread. That wait is sound as long as min_count can be met:
 *
 *   clean twin   min_count == 0 || min_count > RING_CAPACITY  -> EINVAL
 *   PLANT_3      min_count is stored as it arrives. A value above the
 *                capacity can never be met, so the next read is received and
 *                never answered, and every later request queues behind it.
 *
 * The message that plants the state gets a normal reply. The request that
 * blocks is somebody else's valid one.
 *
 * Build (see ../Makefile):
 *   qcc -Vgcc_ntox86_64 -g -o ring_rm_noasan    ring_rm.c            # clean twin
 *   qcc -Vgcc_ntox86_64 -g -DPLANT_3 -o ring_rm_p3_noasan ring_rm.c  # planted
 *
 * Usage: ring_rm [path]      (default /dev/ring)
 */
#include <errno.h>
#include <pthread.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include <devctl.h>
#include <sys/iofunc.h>
#include <sys/dispatch.h>
#include <sys/neutrino.h>

#include "ring_msg.h"

static resmgr_connect_funcs_t connect_funcs;
static resmgr_io_funcs_t      io_funcs;
static iofunc_attr_t          attr;

static pthread_mutex_t mu = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t  more = PTHREAD_COND_INITIALIZER;
static struct {
    uint32_t samples[RING_CAPACITY];
    uint32_t level;       /* samples buffered, at most RING_CAPACITY */
    uint32_t seq;         /* sequence number of the newest sample */
    uint32_t min_count;   /* a read waits for this many */
} dev = { .min_count = 1 };

/* The producer: one sample per millisecond. */
static void *producer(void *arg) {
    (void)arg;
    struct timespec period = { 0, 1000000L };
    for (;;) {
        nanosleep(&period, NULL);
        pthread_mutex_lock(&mu);
        dev.seq++;
        dev.samples[dev.seq % RING_CAPACITY] = dev.seq;
        if (dev.level < RING_CAPACITY)
            dev.level++;
        pthread_cond_signal(&more);
        pthread_mutex_unlock(&mu);
    }
    return NULL;
}

/* Bytes of devctl payload that actually arrived, as the kernel reports them. */
static size_t payload_received(resmgr_context_t *ctp) {
    size_t total = (size_t)ctp->info.srcmsglen;
    return total > sizeof(io_devctl_t) ? total - sizeof(io_devctl_t) : 0;
}

static int do_config(resmgr_context_t *ctp, io_devctl_t *msg) {
    struct ring_config *cfg = _DEVCTL_DATA(msg->i);
    uint32_t min_count;

    if (payload_received(ctp) < sizeof(*cfg) || msg->i.nbytes < sizeof(*cfg))
        return EINVAL;
    if (cfg->type != RING_CONFIG_TYPE || cfg->version != RING_CONFIG_VERSION ||
        cfg->zero != 0 || cfg->flags != 0)
        return EINVAL;
    min_count = cfg->min_count;
    /* The ring never holds more than RING_CAPACITY samples, so a larger
       threshold could never be met and every read would wait forever. */
    if (min_count > RING_CAPACITY)
        return EINVAL;

    pthread_mutex_lock(&mu);
    dev.min_count = min_count;
    pthread_mutex_unlock(&mu);

    memset(&msg->o, 0, sizeof(msg->o));
    msg->o.ret_val = 0;
    msg->o.nbytes = 0;
    return _RESMGR_PTR(ctp, &msg->o, sizeof(msg->o));
}

static int do_read(resmgr_context_t *ctp, io_devctl_t *msg) {
    struct ring_read *rd = _DEVCTL_DATA(msg->i);
    uint32_t need, level, seq;

    if (payload_received(ctp) < sizeof(*rd) || msg->i.nbytes < sizeof(*rd))
        return EINVAL;
    if (rd->reserved != 0 || rd->flags != 0)
        return EINVAL;

    pthread_mutex_lock(&mu);
    need = dev.min_count;
    if (need > RING_CAPACITY)
        need = RING_CAPACITY;
    while (dev.level < need)
        pthread_cond_wait(&more, &mu);
    level = dev.level;
    seq = dev.seq;
    pthread_mutex_unlock(&mu);

    rd->level = level;
    rd->last_seq = seq;
    rd->reserved = 0;
    rd->flags = 0;

    memset(&msg->o, 0, sizeof(msg->o));
    msg->o.ret_val = 0;
    msg->o.nbytes = sizeof(*rd);
    return _RESMGR_PTR(ctp, &msg->o, sizeof(msg->o) + sizeof(*rd));
}

/* Opt-in guard hook (harden-and-prove), same contract as the other drivers:
 * built with -DPF_GUARD_H='"<path>"', the driver includes the generated
 * pf_guard.h and validates each devctl payload before a handler reads it. */
#ifdef PF_GUARD_H
#include PF_GUARD_H
#endif

static int ring_devctl(resmgr_context_t *ctp, io_devctl_t *msg, RESMGR_OCB_T *ocb) {
    int status = iofunc_devctl_default(ctp, msg, ocb);
    if (status != _RESMGR_DEFAULT)
        return status;
#ifdef PF_GUARD_H
    status = pf_guard_devctl((unsigned)msg->i.dcmd, _DEVCTL_DATA(msg->i),
                             payload_received(ctp));
    if (status != EOK)
        return status;
#endif
    switch (msg->i.dcmd) {
    case DCMD_RING_CONFIG: return do_config(ctp, msg);
    case DCMD_RING_READ:   return do_read(ctp, msg);
    default:               return ENOSYS;
    }
}

int main(int argc, char **argv) {
    const char *path = argc > 1 ? argv[1] : "/dev/ring";
    dispatch_t *dpp = dispatch_create();
    if (!dpp) { perror("dispatch_create"); return 1; }

    resmgr_attr_t rattr;
    memset(&rattr, 0, sizeof(rattr));
    rattr.nparts_max = 1;
    rattr.msg_max_size = 2048;

    iofunc_func_init(_RESMGR_CONNECT_NFUNCS, &connect_funcs,
                     _RESMGR_IO_NFUNCS, &io_funcs);
    io_funcs.devctl = ring_devctl;
    iofunc_attr_init(&attr, S_IFCHR | 0666, NULL, NULL);

    pthread_t th;
    if (pthread_create(&th, NULL, producer, NULL) != 0) { perror("pthread_create"); return 1; }

    if (resmgr_attach(dpp, &rattr, path, _FTYPE_ANY, 0,
                      &connect_funcs, &io_funcs, &attr) == -1) {
        perror("resmgr_attach");
        return 1;
    }
    dispatch_context_t *ctp = dispatch_context_alloc(dpp);
    if (!ctp) { perror("dispatch_context_alloc"); return 1; }

#ifdef PLANT_3
    fprintf(stderr, "ring_rm: %s up (variant p3)\n", path);
#else
    fprintf(stderr, "ring_rm: %s up (variant twin)\n", path);
#endif
    for (;;) {
        if (!dispatch_block(ctp)) { perror("dispatch_block"); return 1; }
        dispatch_handler(ctp);
    }
}
