/*
 * clean/resmgr.c — QNX Doctor clean fixture.
 *
 * A correct QNX resource manager. Every rule in QNX Doctor must produce
 * ZERO findings on this file.
 *
 * Copyright (c) 2026, QNX Doctor contributors.
 * Licensed under the Apache License, Version 2.0.
 */

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
#include <sys/neutrino.h>
#include <sys/iofunc.h>
#include <sys/dispatch.h>

#define DEV_PATH "/dev/myapp"

static resmgr_connect_funcs_t connect_funcs;
static resmgr_io_funcs_t io_funcs;
static iofunc_attr_t io_attr;
static char dev_buffer[256];

static int open_res(resmgr_context_t *ctp, io_open_t *msg,
                    iofunc_attr_t *attr, void *extra) {
    return iofunc_open_default(ctp, msg, attr, extra);
}

static int read_res(resmgr_context_t *ctp, io_read_t *msg, iofunc_ocb_t *ocb) {
    int rc = iofunc_read_verify(ctp, msg, ocb, NULL);
    if (rc != EOK) {
        return rc;
    }
    if (msg->i.nbytes == 0) {
        return EOK;
    }
    /* Bounded by the client's request and by the reply buffer. */
    size_t max_reply = ctp->msg_max_size - ctp->offset;
    size_t nbytes = msg->i.nbytes;
    if (nbytes > max_reply) {
        nbytes = max_reply;
    }
    if (nbytes > sizeof(dev_buffer)) {
        nbytes = sizeof(dev_buffer);
    }
    memcpy(msg, dev_buffer, nbytes);
    _IO_SET_READ_NBYTES(ctp, nbytes);
    return _RESMGR_PTR(ctp, msg, nbytes);
}

static int write_res(resmgr_context_t *ctp, io_write_t *msg, iofunc_ocb_t *ocb) {
    int rc = iofunc_write_verify(ctp, msg, ocb, NULL);
    if (rc != EOK) {
        return rc;
    }
    /* Bounded validation: never copy more than the buffer holds. */
    size_t ncmdbytes = ctp->size - sizeof(msg->i);
    if (ncmdbytes > sizeof(dev_buffer) - 1) {
        return EOVERFLOW;
    }
    if (ncmdbytes == 0) {
        _IO_SET_WRITE_NBYTES(ctp, 0);
        return EOK;
    }
    memcpy(dev_buffer, &msg->i + 1, ncmdbytes);
    dev_buffer[ncmdbytes] = '\0';
    _IO_SET_WRITE_NBYTES(ctp, ncmdbytes);
    return EOK;
}

static int msg_res(resmgr_context_t *ctp, io_msg_t *msg, iofunc_ocb_t *ocb) {
    (void)ocb;
    /* Validate the message before touching it. */
    if (ctp->size < sizeof(io_msg_t)) {
        return EBADMSG;
    }
    if (ctp->offset != 0) {
        return EBADMSG;
    }
    return EOK;
}

static int close_res(resmgr_context_t *ctp, void *reserved, iofunc_ocb_t *ocb) {
    (void)ctp;
    (void)reserved;
    (void)ocb;
    return 0;
}

int main(int argc, char **argv) {
    (void)argc;
    (void)argv;

    /* 1. Install the callback tables. */
    iofunc_func_init(_RESMGR_CONNECT_NFUNCS, &connect_funcs,
                     _RESMGR_IO_NFUNCS, &io_funcs);
    connect_funcs.open = open_res;
    io_funcs.read = read_res;
    io_funcs.write = write_res;
    io_funcs.msg = msg_res;
    io_funcs.close_ocb = close_res;

    /* 2. Initialise the attributes. */
    iofunc_attr_init(&io_attr, S_IFREG | 0660, NULL, NULL);

    /* 3. Create the dispatch context. */
    dispatch_t *dispatch = dispatch_create();
    if (dispatch == NULL) {
        perror("dispatch_create");
        return 1;
    }

    /* 4. Attach the pathname. */
    int id = resmgr_attach(dispatch, NULL, DEV_PATH, _FTYPE_ANY, 0,
                           &connect_funcs, &io_funcs, &io_attr);
    if (id < 0) {
        perror("resmgr_attach");
        return 1;
    }

    /* 5. Allocate the message context. */
    dispatch_context_t *ctx = dispatch_context_alloc(dispatch);
    if (ctx == NULL) {
        perror("dispatch_context_alloc");
        return 1;
    }

    /* 6. The dispatch loop. A daemon runs forever; there is no shutdown
     * path, so no resmgr_detach()/dispatch_destroy() is needed. */
    for (;;) {
        ctx = dispatch_block(ctx);
        if (ctx == NULL) {
            perror("dispatch_block");
            return 1;
        }
        dispatch_handler(ctx);
    }

    return 0;
}
