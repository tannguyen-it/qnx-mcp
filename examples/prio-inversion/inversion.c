/* inversion: priority inversion and mutex deadlock on QNX 8.0, for qnx-mcp's diagnose_sync tool.
 *
 *   ./inversion none   [seconds] &   # unbounded priority inversion (mutex without priority inheritance)
 *   ./inversion inherit [seconds]    # same threads, default QNX mutex: priority inheritance fixes it
 *   ./inversion abba   [seconds] &   # two threads lock two mutexes in opposite order: mutex deadlock
 *
 * All threads are pinned to CPU 0 with a QNX runmask and use SCHED_FIFO priorities below 10, so the
 * shell and sshd (priority 10) stay responsive. The process exits by itself after [seconds] (default 30).
 *
 *   low  (prio 3)  takes the mutex, then needs [seconds]/3 of CPU before it unlocks
 *   high (prio 8)  wants the same mutex
 *   mid  (prio 5)  busy-loops on CPU 0 and never touches the mutex
 *
 * With "none", mid starves low, so high waits for as long as mid runs. With "inherit", the kernel
 * raises low to priority 8 while high waits, low finishes its work, and high gets the mutex.
 */
#include <errno.h>
#include <pthread.h>
#include <sched.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include <sys/neutrino.h>

static pthread_mutex_t m, a, b;
static volatile int stop_mid, low_locked;
static int seconds = 30;

static double now(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return ts.tv_sec + ts.tv_nsec / 1e9;
}

static void spin(double s) {                 /* burn CPU, not sleep: the point is CPU contention */
    double end = now() + s;
    while (now() < end && !stop_mid) { }
}

static void pin_cpu0(void) {
    ThreadCtl(_NTO_TCTL_RUNMASK, (void *)(uintptr_t)1);
}

static pthread_t start(void *(*fn)(void *), int prio, const char *name) {
    pthread_attr_t at;
    struct sched_param sp = { .sched_priority = prio };
    pthread_attr_init(&at);
    pthread_attr_setinheritsched(&at, PTHREAD_EXPLICIT_SCHED);
    pthread_attr_setschedpolicy(&at, SCHED_FIFO);
    pthread_attr_setschedparam(&at, &sp);
    pthread_t t;
    int rc = pthread_create(&t, &at, fn, NULL);
    if (rc != EOK) { fprintf(stderr, "pthread_create %s: %s\n", name, strerror(rc)); exit(1); }
    pthread_setname_np(t, name);
    return t;
}

static void *low(void *arg) {
    (void)arg;
    pin_cpu0();
    pthread_mutex_lock(&m);
    low_locked = 1;
    printf("low  (prio 3): locked the mutex, working for %d s of CPU\n", seconds / 3); fflush(stdout);
    usleep(100000);                          /* let high and mid start while we hold it */
    spin(seconds / 3);
    pthread_mutex_unlock(&m);
    printf("low  (prio 3): unlocked\n"); fflush(stdout);
    return NULL;
}

static void *high(void *arg) {
    (void)arg;
    pin_cpu0();
    double t0 = now();
    pthread_mutex_lock(&m);
    printf("high (prio 8): got the mutex after %.2f s\n", now() - t0); fflush(stdout);
    pthread_mutex_unlock(&m);
    stop_mid = 1;
    return NULL;
}

static void *mid(void *arg) {
    (void)arg;
    pin_cpu0();
    spin(seconds);
    return NULL;
}

static void *ab(void *arg) {
    (void)arg;
    pthread_mutex_lock(&a); usleep(100000); pthread_mutex_lock(&b);
    pthread_mutex_unlock(&b); pthread_mutex_unlock(&a);
    return NULL;
}

static void *ba(void *arg) {
    (void)arg;
    pthread_mutex_lock(&b); usleep(100000); pthread_mutex_lock(&a);
    pthread_mutex_unlock(&a); pthread_mutex_unlock(&b);
    return NULL;
}

int main(int argc, char **argv) {
    const char *mode = argc > 1 ? argv[1] : "";
    if (argc > 2) seconds = atoi(argv[2]);
    if (seconds < 6 || seconds > 120) seconds = 30;

    if (strcmp(mode, "abba") == 0) {
        pthread_mutex_init(&a, NULL);
        pthread_mutex_init(&b, NULL);
        start(ab, 6, "worker-ab");
        start(ba, 6, "worker-ba");
        printf("abba: pid %d, two threads locking a/b in opposite order; exiting in %d s\n", getpid(), seconds);
        fflush(stdout);
        sleep(seconds);
        return 0;
    }

    pthread_mutexattr_t ma;
    pthread_mutexattr_init(&ma);
    if (strcmp(mode, "none") == 0) {
        int rc = pthread_mutexattr_setprotocol(&ma, PTHREAD_PRIO_NONE);
        if (rc != EOK) { fprintf(stderr, "PTHREAD_PRIO_NONE: %s\n", strerror(rc)); return 1; }
    } else if (strcmp(mode, "inherit") == 0) {
        pthread_mutexattr_setprotocol(&ma, PTHREAD_PRIO_INHERIT);   /* the QNX default, made explicit */
    } else {
        fprintf(stderr, "usage: %s none|inherit|abba [seconds]\n", argv[0]);
        return 2;
    }
    pthread_mutex_init(&m, &ma);

    printf("%s: pid %d, threads pinned to CPU 0; exiting in %d s\n", mode, getpid(), seconds);
    fflush(stdout);
    pthread_t tl = start(low, 3, "low");
    for (int i = 0; i < 500 && !low_locked; i++) usleep(10000);   /* wait until low owns the mutex */
    if (!low_locked) {                       /* CPU 0 is busy, e.g. another inversion run is still going */
        fprintf(stderr, "low never got CPU 0 to take the mutex; is another inversion run still active?\n");
        stop_mid = 1;
        return 1;
    }
    pthread_t th = start(high, 8, "high");
    pthread_t tm = start(mid, 5, "mid");
    (void)tl; (void)tm;

    double end = now() + seconds;
    while (now() < end) {
        if (pthread_kill(th, 0) == ESRCH) break;   /* high finished */
        usleep(100000);
    }
    stop_mid = 1;
    sleep(1);
    return 0;
}
