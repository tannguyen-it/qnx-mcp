/* sysmon: a tiny Linux system monitor. Prints load, free memory and uptime every second,
 * and reloads its threshold when sysmon.conf changes.
 *
 * It is written the "Linux way" on purpose (epoll, timerfd, inotify, sysinfo, /proc text files)
 * so it does NOT build on QNX 8.0 as-is. It is the input for the qnx-mcp porting demo.
 */
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include <unistd.h>
#include <sys/epoll.h>
#include <sys/timerfd.h>
#include <sys/inotify.h>
#include <sys/sysinfo.h>

static double threshold = 1.0;

static void load_conf(const char *path) {
    FILE *f = fopen(path, "r");
    if (f) { if (fscanf(f, "%lf", &threshold) != 1) threshold = 1.0; fclose(f); }
    printf("threshold=%.2f\n", threshold);
}

static double load1(void) {
    double l = 0;
    FILE *f = fopen("/proc/loadavg", "r");
    if (f) { if (fscanf(f, "%lf", &l) != 1) l = 0; fclose(f); }
    return l;
}

int main(int argc, char **argv) {
    const char *conf = argc > 1 ? argv[1] : "sysmon.conf";
    int ticks = argc > 2 ? atoi(argv[2]) : 5;
    load_conf(conf);

    int ep = epoll_create1(0);
    int tfd = timerfd_create(CLOCK_MONOTONIC, 0);
    struct itimerspec its = { .it_interval = {1, 0}, .it_value = {1, 0} };
    timerfd_settime(tfd, 0, &its, NULL);
    int ifd = inotify_init1(0);
    inotify_add_watch(ifd, conf, IN_MODIFY | IN_CLOSE_WRITE);

    struct epoll_event ev = { .events = EPOLLIN };
    ev.data.fd = tfd; epoll_ctl(ep, EPOLL_CTL_ADD, tfd, &ev);
    ev.data.fd = ifd; epoll_ctl(ep, EPOLL_CTL_ADD, ifd, &ev);

    while (ticks > 0) {
        struct epoll_event out[4];
        int n = epoll_wait(ep, out, 4, -1);
        for (int i = 0; i < n; i++) {
            if (out[i].data.fd == tfd) {
                uint64_t exp; if (read(tfd, &exp, sizeof exp) < 0) return 1;
                struct sysinfo si; sysinfo(&si);
                double l = load1();
                printf("load=%.2f free=%luMB uptime=%lds%s\n", l,
                       (unsigned long)(si.freeram * si.mem_unit >> 20), si.uptime,
                       l > threshold ? "  ALERT" : "");
                fflush(stdout);
                ticks--;
            } else {
                char buf[4096]; if (read(ifd, buf, sizeof buf) < 0) return 1;
                load_conf(conf);
            }
        }
    }
    return 0;
}
