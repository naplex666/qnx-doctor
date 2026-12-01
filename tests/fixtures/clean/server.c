/*
 * clean/server.c — QNX Doctor clean fixture.
 *
 * A correct QNX Neutrino message-passing server + client. Every rule in
 * QNX Doctor must produce ZERO findings on this file.
 *
 * Copyright (c) 2026, QNX Doctor contributors.
 * Licensed under the Apache License, Version 2.0.
 */

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
#include <pthread.h>
#include <signal.h>
#include <time.h>
#include <sys/neutrino.h>
#include <sys/dispatch.h>

#define MSG_ECHO 1
#define MSG_BAD  2

#if __QNX__ >= 800
#define QNX_VERSION_OK 1
#endif

typedef struct {
    int type;
    int value;
} msg_t;

static int chid = -1;      /* server channel (created once in main) */
static int notify_chid = -1;

/* A thread that only receives notification pulses on its own private
 * channel. Per-thread pulse channels are the correct QNX pattern. */
static void *notify_thread(void *arg) {
    (void)arg;
    for (;;) {
        struct _pulse pulse;
        int rc = MsgReceivePulse(notify_chid, &pulse, sizeof(pulse), NULL);
        if (rc == -1) {
            perror("MsgReceivePulse");
            return NULL;
        }
        if (pulse.code == _PULSE_CODE_MINAVAIL) {
            printf("notify: value=%d\n", pulse.value.sival_int);
        }
    }
    return NULL;
}

static void client_init(void) {
    /* One private channel for receiving pulses; created once, not per loop. */
    notify_chid = ChannelCreate(_NTO_CHF_PRIVATE);
    if (notify_chid == -1) {
        perror("ChannelCreate");
        return;
    }
    int coid = ConnectAttach(0, 0, notify_chid, _NTO_SIDE_CHANNEL, 0);
    if (coid == -1) {
        perror("ConnectAttach");
        return;
    }
    pthread_t tid;
    pthread_create(&tid, NULL, notify_thread, NULL);
    pthread_detach(tid);
}

/* Client: look the server up by name, bound the send with a timeout. */
static int client_call(int value) {
    int coid = -1;
    if ((coid = name_open("myserver", 0)) == -1) {
        perror("name_open");
        return -1;
    }
    struct sigevent event;
    SIGEV_UNBLOCK_INIT(&event);
    TimerTimeout(CLOCK_MONOTONIC,
                 _NTO_TIMEOUT_SEND | _NTO_TIMEOUT_REPLY, &event, NULL);
    msg_t msg;
    msg.type = MSG_ECHO;
    msg.value = value;
    msg_t reply;
    if (MsgSend(coid, &msg, sizeof(msg), &reply, sizeof(reply)) == -1) {
        perror("MsgSend");
        return -1;
    }
    return reply.value;
}

int main(int argc, char **argv) {
    (void)argc;
    (void)argv;

    /* One server channel for the whole process, with _NTO_CHF_UNBLOCK so a
     * client that unblocks while REPLY-blocked is reported to us. */
    chid = ChannelCreate(_NTO_CHF_UNBLOCK | _NTO_CHF_DISCONNECT);
    if (chid == -1) {
        perror("ChannelCreate");
        return 1;
    }

    /* Attach a name so clients can find us. */
    if (name_attach(NULL, "myserver", 0) == NULL) {
        perror("name_attach");
        return 1;
    }

    /* A periodic timer on the monotonic clock (never CLOCK_REALTIME). */
    timer_t timerid;
    struct sigevent sev;
    SIGEV_PULSE_INIT(&sev, 0, SIGEV_PULSE_PRIO_INHERIT, _PULSE_CODE_MINAVAIL, 0);
    if (timer_create(CLOCK_MONOTONIC, &sev, &timerid) == -1) {
        perror("timer_create");
        return 1;
    }

    /* Server thread runs at SCHED_FIFO, priority 10 (QNX range is 1..255). */
    struct sched_param sp;
    sp.sched_priority = 10;
    pthread_setschedparam(pthread_self(), SCHED_FIFO, &sp);

    client_init();

    for (;;) {
        msg_t msg;
        struct _msg_info info;
        int rcvid = MsgReceive(chid, &msg, sizeof(msg), &info);
        if (rcvid == -1) {
            continue; /* nothing received, nothing to reply to */
        }
        if (rcvid == 0) {
            /* A pulse. Pulses are never replied to. */
            struct _pulse *pulse = (struct _pulse *)&msg;
            switch (pulse->code) {
            case _PULSE_CODE_DISCONNECT:
                /* MUST detach the dead client's server connection id,
                 * otherwise the id can never be reused. */
                ConnectDetach(pulse->scoid);
                break;
            default:
                break;
            }
            continue;
        }
        /* A real message: every path below replies. */
        switch (msg.type) {
        case MSG_ECHO:
            msg.value *= 2;
            MsgReply(rcvid, EOK, &msg, sizeof(msg));
            break;
        case MSG_BAD:
            MsgError(rcvid, EINVAL);
            break;
        default:
            MsgError(rcvid, ENOSYS);
            break;
        }
        /* Reply is the last thing done in this iteration. */
    }

    (void)client_call(21);
    return 0;
}
