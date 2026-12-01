/*
 * vulnerable/resmgr.c — QNX Doctor vulnerable fixture.
 *
 * Deliberately buggy QNX resource manager. Each bug is labelled with the
 * QNX Doctor rule it must trigger (see tests/fixtures/EXPECTED.md).
 */

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
#include <signal.h>
#include <unistd.h>
#include <sys/neutrino.h>
#include <sys/dispatch.h>
#include <sys/iofunc.h>

#define DEV_PATH "/dev/badapp"

static resmgr_connect_funcs_t connect_funcs;
static resmgr_io_funcs_t io_funcs;
static iofunc_attr_t io_attr;
static char dev_buffer[256];
static volatile int running = 1;

static void shutdown_handler(int sig) {
    (void)sig;
    running = 0;
}

static int open_bad(resmgr_context_t *ctp, io_open_t *msg,
                    iofunc_attr_t *attr, void *extra) {
    return iofunc_open_default(ctp, msg, attr, extra);
}

static int read_bad(resmgr_context_t *ctp, io_read_t *msg, iofunc_ocb_t *ocb) {
    int rc = iofunc_read_verify(ctp, msg, ocb, NULL);
    if (rc != EOK) {
        return rc;
    }
    size_t nbytes = msg->i.nbytes;
    if (nbytes > sizeof(dev_buffer)) {
        nbytes = sizeof(dev_buffer);
    }
    memcpy(msg, dev_buffer, nbytes);
    _IO_SET_READ_NBYTES(ctp, nbytes);
    return _RESMGR_PTR(ctp, msg, nbytes);
}

/* R2: blocking sleep, blocking IPC and an unbounded loop in a callback. */
static int write_bad(resmgr_context_t *ctp, io_write_t *msg, iofunc_ocb_t *ocb) {
    int rc = iofunc_write_verify(ctp, msg, ocb, NULL);
    if (rc != EOK) {
        return rc;
    }
    sleep(2);
    char reply[64];
    MsgSend(3, &msg, sizeof(msg), &reply, sizeof(reply));
    while (1) {
        /* spin forever: every other client is stuck behind us */
    }
    return EOK;
}

int main(int argc, char **argv) {
    (void)argc;
    (void)argv;

    /* R3: an explicit shutdown path (signal + exit condition) ... */
    signal(SIGTERM, shutdown_handler);

    /* R1: iofunc_func_init present, but iofunc_attr_init is missing. */
    iofunc_func_init(_RESMGR_CONNECT_NFUNCS, &connect_funcs,
                     _RESMGR_IO_NFUNCS, &io_funcs);
    connect_funcs.open = open_bad;
    io_funcs.read = read_bad;
    io_funcs.write = write_bad;

    dispatch_t *dispatch = dispatch_create();
    if (dispatch == NULL) {
        return 1;
    }

    int id = resmgr_attach(dispatch, NULL, DEV_PATH, _FTYPE_ANY, 0,
                           &connect_funcs, &io_funcs, &io_attr);
    if (id < 0) {
        return 1;
    }

    dispatch_context_t *ctx = dispatch_context_alloc(dispatch);
    if (ctx == NULL) {
        return 1;
    }

    /* R1: dispatch_block without dispatch_handler. R3: ... and no
     * resmgr_detach()/dispatch_destroy() when the loop exits. */
    while (running) {
        ctx = dispatch_block(ctx);
        if (ctx == NULL) {
            return 1;
        }
    }

    return 0;
}
