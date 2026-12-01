/*
 * /dev/logbuf — second test resource manager for Pathfuzz (QNX 8.0).
 *
 * A record store with one planted defect of a different class than sensor_rm's
 * trusted length. Here the message's length field is checked properly in both
 * builds. What differs is the window check for "does the record fit in the
 * store":
 *
 *   clean twin   offset > CAPACITY || nbytes > CAPACITY - offset  -> EINVAL
 *   PLANT_2      end = offset + nbytes, computed in 32 bits; a large offset
 *                wraps the sum to a small number, the check passes, and the
 *                copy lands far outside the store.
 *
 * Build (see ../Makefile):
 *   qcc -Vgcc_ntox86_64 -g -o logbuf_rm_noasan    logbuf_rm.c            # clean twin
 *   qcc -Vgcc_ntox86_64 -g -DPLANT_2 -o logbuf_rm_p2_noasan logbuf_rm.c  # planted
 *
 * Usage: logbuf_rm [path]      (default /dev/logbuf)
 */
#include <errno.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <devctl.h>
#include <sys/iofunc.h>
#include <sys/dispatch.h>
#include <sys/neutrino.h>

#include "logbuf_msg.h"

static resmgr_connect_funcs_t connect_funcs;
static resmgr_io_funcs_t      io_funcs;
static iofunc_attr_t          attr;

static uint8_t store[LOGBUF_CAPACITY];
static struct {
    uint32_t used;       /* highest byte written so far */
    uint32_t puts;       /* accepted records */
} dev;

/* Bytes of devctl payload that actually arrived, as the kernel reports them. */
static size_t payload_received(resmgr_context_t *ctp) {
    size_t total = (size_t)ctp->info.srcmsglen;
    size_t rcvd  = (size_t)ctp->info.msglen;
    if (rcvd < total)
        total = rcvd;
    return total > sizeof(io_devctl_t) ? total - sizeof(io_devctl_t) : 0;
}

static int do_put(resmgr_context_t *ctp, io_devctl_t *msg) {
    struct logbuf_put *put = _DEVCTL_DATA(msg->i);
    size_t got = payload_received(ctp);
    size_t hdr = offsetof(struct logbuf_put, data);

    if ((size_t)msg->i.nbytes < got)
        got = (size_t)msg->i.nbytes;
    if (got < hdr)
        return EINVAL;
    if (put->type != LOGBUF_PUT_TYPE || put->version != LOGBUF_PUT_VERSION ||
        put->zero != 0)
        return EINVAL;

    uint32_t offset = put->offset;
    uint32_t nbytes = put->nbytes;

    if (nbytes > sizeof(put->data) || (size_t)nbytes > got - hdr)
        return EINVAL;
    if (offset > LOGBUF_CAPACITY || nbytes > LOGBUF_CAPACITY - offset)
        return EINVAL;

    uint32_t end = offset + nbytes;
    if (nbytes > 0)
        memcpy(store + offset, put->data, nbytes);
    if (end > dev.used)
        dev.used = end;
    dev.puts++;

    memset(&msg->o, 0, sizeof(msg->o));
    msg->o.ret_val = 0;
    msg->o.nbytes = 0;
    return _RESMGR_PTR(ctp, &msg->o, sizeof(msg->o));
}

static int do_stat(resmgr_context_t *ctp, io_devctl_t *msg) {
    struct logbuf_stat *st = _DEVCTL_DATA(msg->i);
    size_t got = payload_received(ctp);

    if ((size_t)msg->i.nbytes < got)
        got = (size_t)msg->i.nbytes;
    if (got < sizeof(*st))
        return EINVAL;
    if (st->reserved != 0 || st->flags != 0)
        return EINVAL;

    uint32_t used = dev.used;
    uint32_t puts = dev.puts;

    memset(&msg->o, 0, sizeof(msg->o));
    st->used_bytes = used;
    st->record_count = puts;
    st->reserved = 0;
    st->flags = 0;
    msg->o.ret_val = 0;
    msg->o.nbytes = sizeof(*st);
    return _RESMGR_PTR(ctp, &msg->o, sizeof(msg->o) + sizeof(*st));
}

/* Opt-in guard hook (harden-and-prove), same contract as sensor_rm: built with
 * -DPF_GUARD_H='"<path>"', the driver includes the generated pf_guard.h and
 * validates each devctl payload before a handler reads it. */
#ifdef PF_GUARD_H
#include PF_GUARD_H
#endif

static int logbuf_devctl(resmgr_context_t *ctp, io_devctl_t *msg, RESMGR_OCB_T *ocb) {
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
    case DCMD_LOGBUF_PUT:  return do_put(ctp, msg);
    case DCMD_LOGBUF_STAT: return do_stat(ctp, msg);
    default:               return ENOSYS;
    }
}

int main(int argc, char **argv) {
    const char *path = argc > 1 ? argv[1] : "/dev/logbuf";
    dispatch_t *dpp = dispatch_create();
    if (!dpp) { perror("dispatch_create"); return 1; }

    resmgr_attr_t rattr;
    memset(&rattr, 0, sizeof(rattr));
    rattr.nparts_max = 1;
    rattr.msg_max_size = 2048;

    iofunc_func_init(_RESMGR_CONNECT_NFUNCS, &connect_funcs,
                     _RESMGR_IO_NFUNCS, &io_funcs);
    io_funcs.devctl = logbuf_devctl;
    iofunc_attr_init(&attr, S_IFCHR | 0666, NULL, NULL);

    if (resmgr_attach(dpp, &rattr, path, _FTYPE_ANY, 0,
                      &connect_funcs, &io_funcs, &attr) == -1) {
        perror("resmgr_attach");
        return 1;
    }
    dispatch_context_t *ctp = dispatch_context_alloc(dpp);
    if (!ctp) { perror("dispatch_context_alloc"); return 1; }

#ifdef PLANT_2
    fprintf(stderr, "logbuf_rm: %s up (variant p2)\n", path);
#else
    fprintf(stderr, "logbuf_rm: %s up (variant twin)\n", path);
#endif
    for (;;) {
        if (!dispatch_block(ctp)) { perror("dispatch_block"); return 1; }
        dispatch_handler(ctp);
    }
}
