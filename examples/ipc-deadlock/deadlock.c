/* deadlock: two QNX processes that deadlock on native message passing. QNX-only (needs SDP 8.0).
 *
 *   ./deadlock alpha beta &   # registers "alpha", then MsgSend()s to "beta"
 *   ./deadlock beta alpha &   # registers "beta",  then MsgSend()s to "alpha"
 *
 * Each process sends before it ever calls MsgReceive(), so both end up SEND-blocked on the other.
 * `pidin` shows them as SEND/REPLY with each other's pid in the Blocked column, and the qnx-mcp
 * `diagnose_blocking` tool reports the cycle.  Run with a third argument "fixed" to use the fix:
 * a dedicated receive thread, so the main thread can block in MsgSend() while requests are served.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <pthread.h>
#include <sys/neutrino.h>
#include <sys/dispatch.h>

static name_attach_t *att;

static void *serve(void *arg) {
    (void)arg;
    char msg[64];
    for (;;) {
        int rcvid = MsgReceive(att->chid, msg, sizeof msg, NULL);
        if (rcvid > 0) MsgReply(rcvid, 0, "ok", 3);
        else if (rcvid == 0) continue;            /* pulse (e.g. disconnect) */
    }
    return NULL;
}

int main(int argc, char **argv) {
    if (argc < 3) { fprintf(stderr, "usage: %s <me> <peer> [fixed]\n", argv[0]); return 2; }
    int fixed = argc > 3 && strcmp(argv[3], "fixed") == 0;

    if ((att = name_attach(NULL, argv[1], 0)) == NULL) { perror("name_attach"); return 1; }
    if (fixed) { pthread_t t; pthread_create(&t, NULL, serve, NULL); }

    int coid;
    while ((coid = name_open(argv[2], 0)) == -1) usleep(100000);   /* wait for peer */
    sleep(1);

    char reply[8];
    printf("%s: asking %s for config...\n", argv[1], argv[2]);
    fflush(stdout);
    if (MsgSend(coid, "config?", 8, reply, sizeof reply) == -1) { perror("MsgSend"); return 1; }
    printf("%s: got '%s' from %s\n", argv[1], reply, argv[2]);
    fflush(stdout);
    if (fixed) sleep(2);   /* keep serving until the peer has its reply too */
    return 0;
}
