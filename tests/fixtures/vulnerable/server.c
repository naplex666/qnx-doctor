/*
 * vulnerable/server.c — QNX Doctor vulnerable fixture.
 *
 * Deliberately buggy QNX Neutrino code. Each bug is labelled with the
 * QNX Doctor rule it must trigger (see tests/fixtures/EXPECTED.md).
 */

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
#include <pthread.h>
#include <time.h>
#include <sys/neutrino.h>

#define MSG_ECHO 1
#define MSG_BAD  2

#ifdef __QNXNTO__   /* B3: __QNXNTO__ is deprecated in SDP 8.0 */
#define LEGACY_MACRO 1
#endif

typedef struct {
    int type;
    int value;
} msg_t;

static void *server_thread(void *arg);
static int flush_audit_log(void) {
    printf("audit flushed\n");
    return 0;
}

int main(int argc, char **argv) {
    (void)argc;
    (void)argv;
    msg_t msg;
    msg_t reply;
    struct _msg_info info;

    /* M3: multi-threaded server, channel without _NTO_CHF_UNBLOCK. */
    int chid = ChannelCreate(0);
    if (chid == -1) {
        return 1;
    }

    /* M2 (thread variant): spawn 4 threads, each creates its own channel. */
    pthread_t tids[4];
    for (int i = 0; i < 4; i++) {
        pthread_create(&tids[i], NULL, server_thread, NULL);
    }

    /* M4: priority inheritance switched off. */
    int fchid = ChannelCreate(_NTO_CHF_FIXED_PRIORITY);
    (void)fchid;

    /* M2 (loop variant): a fresh channel on every iteration. */
    for (int i = 0; i < 3; i++) {
        int tmp = ChannelCreate(0);
        (void)tmp;
    }

    /* M5 + T2: attach + send in a loop, never detach, no timeout. */
    int server_pid = 1234;
    for (int i = 0; i < 10; i++) {
        int coid2 = ConnectAttach(0, server_pid, chid, 0, 0);
        msg.type = MSG_ECHO;
        msg.value = i;
        MsgSend(coid2, &msg, sizeof(msg), &reply, sizeof(reply));
    }

    /* M6: disconnect pulses requested but never handled. */
    int dchid = ChannelCreate(_NTO_CHF_DISCONNECT | _NTO_CHF_COID_DISCONNECT);
    (void)dchid;

    /* T1: realtime timer on the wrong clock. */
    timer_t timerid;
    struct sigevent sev;
    SIGEV_PULSE_INIT(&sev, 0, SIGEV_PULSE_PRIO_INHERIT, _PULSE_CODE_MINAVAIL, 0);
    timer_create(CLOCK_REALTIME, &sev, &timerid);

    /* T1: priority 300 is out of the QNX range 1..255. */
    struct sched_param sp;
    sp.sched_priority = 300;
    pthread_setschedparam(pthread_self(), SCHED_FIFO, &sp);

    /* M7 + T2: name_open unchecked, MsgSend without any TimerTimeout. */
    int coid = name_open("ghost_server", 0);
    msg.type = MSG_ECHO;
    msg.value = 7;
    MsgSend(coid, &msg, sizeof(msg), &reply, sizeof(reply));

    /* The main server loop. */
    for (;;) {
        int rcvid = MsgReceive(chid, &msg, sizeof(msg), &info);
        if (rcvid == -1) {
            continue;
        }
        /* M1: this continue skips the reply for a real message. */
        if (msg.type == MSG_BAD) {
            continue;
        }
        if (msg.type == 99) {
            /* M8: negative reply status is read as errno by MsgSend_r. */
            MsgReply(rcvid, -errno, &msg, sizeof(msg));
            continue;
        }
        msg.value *= 2;
        MsgReply(rcvid, EOK, &msg, sizeof(msg));
        /* M9: work after the reply at inherited priority. */
        flush_audit_log();
        /* T1: sleeping inside the single server loop. */
        sleep(1);
    }

    return 0;
}

/* M2 (thread variant): each thread creates its own server channel. */
static void *server_thread(void *arg) {
    (void)arg;
    msg_t msg;
    int chid = ChannelCreate(0);
    for (;;) {
        int rcvid = MsgReceive(chid, &msg, sizeof(msg), NULL);
        if (rcvid == -1) {
            continue;
        }
        MsgReply(rcvid, EOK, &msg, sizeof(msg));
    }
    return NULL;
}

/* M1: receives messages but never replies to any of them. */
static void broken_server(int chid) {
    msg_t msg;
    for (;;) {
        int rcvid = MsgReceive(chid, &msg, sizeof(msg), NULL);
        if (rcvid == -1) {
            continue;
        }
        printf("got %d, ignoring it\n", msg.type);
    }
}
