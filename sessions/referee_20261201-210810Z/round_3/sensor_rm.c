/*
 * /dev/sensor — test resource manager for Pathfuzz (QNX 8.0).
 *
 * The ground-truth target for the main-claim case set (../../docs/case_set_plan.md,
 * table A). Planted length/offset/count handling defects sit behind build macros
 * PLANT_n; the "clean twin" is the same source built with none defined and must
 * yield zero findings.
 *
 * Implemented so far: PLANT_1 (case #1: the DCMD_SENSOR_CONFIG handler trusts the
 * client-supplied `nbytes` field for a copy into a fixed buffer, without checking
 * it against the buffer size or against the bytes the client actually sent).
 *
 * Build (see Makefile):
 *   qcc -Vgcc_ntox86_64 -fsanitize=address -g -o sensor_rm    sensor_rm.c  # clean twin
 *   qcc -Vgcc_ntox86_64 -fsanitize=address -g -DPLANT_1 -o sensor_rm_p1 sensor_rm.c
 *
 * Usage: sensor_rm [path]      (default /dev/sensor)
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

#include "sensor_msg.h"

static resmgr_connect_funcs_t connect_funcs;
static resmgr_io_funcs_t      io_funcs;
static iofunc_attr_t          attr;

/* Device state: the last configuration and a small sample ring. The config
 * buffer is its own object so a sanitizer's per-object guard zones see even a
 * one-byte overrun (an overrun inside one struct is invisible to ASan). */
static uint8_t cfg_data[64];
static struct {
    uint32_t cfg_len;
    uint32_t ring[SENSOR_RING_SAMPLES];
    uint32_t seq;
    uint32_t io_len;     /* bytes currently held in io_store (io_write/io_read) */
} dev;

/* Bytes of devctl payload the client actually sent (beyond the io_devctl_t
 * header), as reported by the kernel, not by any field in the message. */
static size_t payload_received(resmgr_context_t *ctp) {
    size_t total = (size_t)ctp->info.srcmsglen;
    return total > sizeof(io_devctl_t) ? total - sizeof(io_devctl_t) : 0;
}

static int do_config(resmgr_context_t *ctp, io_devctl_t *msg) {
    struct sensor_config *cfg = _DEVCTL_DATA(msg->i);

    /* Both builds: the fixed part of the struct must have arrived. */
    if (payload_received(ctp) < offsetof(struct sensor_config, data) ||
        msg->i.nbytes < offsetof(struct sensor_config, data))
        return EINVAL;
    if (cfg->type != SENSOR_CONFIG_TYPE || cfg->version != SENSOR_CONFIG_VERSION)
        return EINVAL;

#ifndef PLANT_1
    /* Clean twin: the claimed length must fit the destination AND must not
     * exceed the bytes actually received for data[]. */
    if (cfg->nbytes > sizeof(cfg_data))
        return EINVAL;
    if (cfg->nbytes > payload_received(ctp) - offsetof(struct sensor_config, data))
        return EINVAL;
    if (cfg->zero != 0)
        return EINVAL;
#endif
    /* PLANT_1: `nbytes` from the message is trusted as-is. */
    if (cfg->nbytes > sizeof(cfg_data) ||
        cfg->nbytes > payload_received(ctp) - offsetof(struct sensor_config, data) ||
        cfg->zero != 0)
        return EINVAL;             /* fits the buffer and the bytes received; reserved is 0 */
    memcpy(cfg_data, cfg->data, cfg->nbytes);
    dev.cfg_len = cfg->nbytes;
    usleep(120 * 1000);            /* let the sensor settle after a new configuration */

    msg->o.ret_val = 0;
    return _RESMGR_PTR(ctp, &msg->o, sizeof(msg->o));
}

static int do_read(resmgr_context_t *ctp, io_devctl_t *msg) {
    struct sensor_read *rd = _DEVCTL_DATA(msg->i);
    if (payload_received(ctp) < sizeof(*rd) || msg->i.nbytes < sizeof(*rd))
        return EINVAL;
    if (rd->sample_count == 0 || rd->sample_count > SENSOR_RING_SAMPLES ||
        rd->sample_offset >= SENSOR_RING_SAMPLES ||
        rd->sample_count > SENSOR_RING_SAMPLES - rd->sample_offset ||
        rd->sample_size != sizeof(uint32_t) || rd->reserved != 0)
        return EINVAL;
    dev.seq++;
    for (unsigned i = 0; i < SENSOR_RING_SAMPLES; i++)
        dev.ring[i] = dev.seq + i;
    /* Reply: the request struct echoed back, sample_offset replaced by seq. */
    rd->sample_offset = dev.seq;
    msg->o.ret_val = 0;
    msg->o.nbytes = sizeof(*rd);
    return _RESMGR_PTR(ctp, &msg->o, sizeof(msg->o) + sizeof(*rd));
}

/* A small store written by io_write and read back by io_read, so the io_*
 * message paths carry a client length (nbytes) and a client offset (the file
 * position from lseek). Separate object so a sanitizer/guard page sees an
 * overrun. */
static uint8_t io_store[64];

/* io_write: copy the client's payload into io_store at the client's offset.
 * Offset and length are both bounds-checked against io_store, so a sequence can
 * write then read bytes back (see sensor_read_io) and exercise the io_* paths;
 * this is a functional, safe handler, not a planted-defect path. (The
 * demonstrated length/offset/count defects live on the devctl path, which maps
 * cleanly to a client-supplied size; io_write on a char device is streaming and
 * its offset does not carry through lseek, so it is not a planted target here.) */
static int sensor_write(resmgr_context_t *ctp, io_write_t *msg,
                        RESMGR_OCB_T *ocb) {
    int status = iofunc_write_verify(ctp, msg, ocb, NULL);
    if (status != EOK)
        return status;
    if ((msg->i.xtype & _IO_XTYPE_MASK) != _IO_XTYPE_NONE)
        return ENOSYS;
    size_t nbytes = msg->i.nbytes;
    off_t off = ocb->offset;
    uint8_t wbuf[sizeof(io_store)];
    if (off < 0 || (size_t)off > sizeof(io_store) ||
        (size_t)off + nbytes > sizeof(io_store))
        return EINVAL;
    resmgr_msgread(ctp, wbuf, nbytes, sizeof(msg->i));
    memcpy(io_store + off, wbuf, nbytes);
    dev.io_len = (uint32_t)(off + nbytes);
    _IO_SET_WRITE_NBYTES(ctp, (int)nbytes);
    return EOK;
}

/* io_read: return bytes previously written, from the client's offset. The clean
 * twin clamps to what was stored; the read path is the reply-side counterpart. */
static int sensor_read_io(resmgr_context_t *ctp, io_read_t *msg,
                          RESMGR_OCB_T *ocb) {
    int status = iofunc_read_verify(ctp, msg, ocb, NULL);
    if (status != EOK)
        return status;
    if ((msg->i.xtype & _IO_XTYPE_MASK) != _IO_XTYPE_NONE)
        return ENOSYS;
    size_t nbytes = msg->i.nbytes;
    off_t off = ocb->offset;
    size_t have = (size_t)off >= dev.io_len ? 0 : dev.io_len - (size_t)off;
    if (nbytes > have)
        nbytes = have;
    _IO_SET_READ_NBYTES(ctp, (int)nbytes);
    if (nbytes)
        SETIOV(ctp->iov, io_store + off, nbytes);
    else
        SETIOV(ctp->iov, io_store, 0);
    ocb->offset += nbytes;
    return _RESMGR_NPARTS(1);
}

/* Opt-in guard hook (harden-and-prove). Built with -DPF_GUARD_H='"<path>"', the
 * driver includes a Pathfuzz-generated pf_guard.h and validates each devctl
 * payload before any handler reads it. Without the macro nothing changes. This
 * is how the tool proves an emitted guard on the planted build: same source,
 * same defect, plus the generated checks. */
#ifdef PF_GUARD_H
#include PF_GUARD_H
#endif

static int sensor_devctl(resmgr_context_t *ctp, io_devctl_t *msg,
                         RESMGR_OCB_T *ocb) {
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
    case DCMD_SENSOR_CONFIG: return do_config(ctp, msg);
    case DCMD_SENSOR_READ:   return do_read(ctp, msg);
    default:                 return ENOSYS;
    }
}

int main(int argc, char **argv) {
    const char *path = argc > 1 ? argv[1] : "/dev/sensor";
    dispatch_t *dpp = dispatch_create();
    if (!dpp) { perror("dispatch_create"); return 1; }

    resmgr_attr_t rattr;
    memset(&rattr, 0, sizeof(rattr));
    rattr.nparts_max = 1;
    rattr.msg_max_size = 2048;

    iofunc_func_init(_RESMGR_CONNECT_NFUNCS, &connect_funcs,
                     _RESMGR_IO_NFUNCS, &io_funcs);
    io_funcs.devctl = sensor_devctl;
    io_funcs.write = sensor_write;
    io_funcs.read = sensor_read_io;
    iofunc_attr_init(&attr, S_IFCHR | 0666, NULL, NULL);

    if (resmgr_attach(dpp, &rattr, path, _FTYPE_ANY, 0,
                      &connect_funcs, &io_funcs, &attr) == -1) {
        perror("resmgr_attach");
        return 1;
    }
    dispatch_context_t *ctp = dispatch_context_alloc(dpp);
    if (!ctp) { perror("dispatch_context_alloc"); return 1; }

#ifdef PLANT_1
    fprintf(stderr, "sensor_rm: %s up (variant p1)\n", path);
#else
    fprintf(stderr, "sensor_rm: %s up (variant twin)\n", path);
#endif
    for (;;) {
        if (!dispatch_block(ctp)) { perror("dispatch_block"); return 1; }
        dispatch_handler(ctp);
    }
}
