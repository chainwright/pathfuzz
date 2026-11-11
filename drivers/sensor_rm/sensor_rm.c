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
    memcpy(cfg_data, cfg->data, cfg->nbytes);
    dev.cfg_len = cfg->nbytes;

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

static int sensor_devctl(resmgr_context_t *ctp, io_devctl_t *msg,
                         RESMGR_OCB_T *ocb) {
    int status = iofunc_devctl_default(ctp, msg, ocb);
    if (status != _RESMGR_DEFAULT)
        return status;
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
