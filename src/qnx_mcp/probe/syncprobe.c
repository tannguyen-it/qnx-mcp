/* syncprobe: one-shot thread snapshot for qnx-mcp's diagnose_sync tool. QNX 8.0 only.
 *
 * qnx-mcp cross-compiles this on the host with qcc and copies it to the target on first use,
 * so nothing has to be installed on QNX. For every thread it reads the kernel's view through
 * devctl(DCMD_PROC_TIDSTATUS) on /proc/<pid>/ctl: effective and base (real) priority, policy,
 * state, what it is blocked on, and CPU time. For threads blocked on a mutex it also reads the
 * sync_t from the process's address space (/proc/<pid>/as) to get the owner word, which tells
 * us which thread holds the mutex.
 *
 * Output, one record per line, tab separated:
 *   P <pid> <path>
 *   T <pid> <tid> <prio> <real_prio> <policy> <state> <sutime_ns> <kind> <a> <b>
 *     kind=conn  a=server pid  b=chid        (SEND / REPLY)
 *     kind=sync  a=sync addr   b=owner word  (MUTEX / CONDVAR / SEM)
 *     kind=join  a=tid                        (JOIN)
 *     kind=chan  a=chid                       (RECEIVE)
 *     kind=-                                   (anything else)
 */
#include <dirent.h>
#include <devctl.h>
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <sys/neutrino.h>
#include <sys/procfs.h>
#include <sys/states.h>

static const char *state_name(int s) {
    switch (s) {
    case STATE_DEAD: return "DEAD";
    case STATE_RUNNING: return "RUNNING";
    case STATE_READY: return "READY";
    case STATE_STOPPED: return "STOPPED";
    case STATE_SEND: return "SEND";
    case STATE_RECEIVE: return "RECEIVE";
    case STATE_REPLY: return "REPLY";
    case STATE_STACK: return "STACK";
    case STATE_WAITTHREAD: return "WAITTHREAD";
    case STATE_WAITPAGE: return "WAITPAGE";
    case STATE_SIGSUSPEND: return "SIGSUSPEND";
    case STATE_SIGWAITINFO: return "SIGWAITINFO";
    case STATE_NANOSLEEP: return "NANOSLEEP";
    case STATE_MUTEX: return "MUTEX";
    case STATE_CONDVAR: return "CONDVAR";
    case STATE_JOIN: return "JOIN";
    case STATE_INTR: return "INTR";
    case STATE_SEM: return "SEM";
    default: return "OTHER";
    }
}

static void dump(int pid) {
    char path[64], exe[256] = "?";
    snprintf(path, sizeof path, "/proc/%d/exefile", pid);
    int efd = open(path, O_RDONLY);
    if (efd != -1) {
        ssize_t n = read(efd, exe, sizeof exe - 1);
        exe[n > 0 ? n : 0] = '\0';
        if (n <= 0) strcpy(exe, "?");
        close(efd);
        exe[strcspn(exe, "\r\n")] = '\0';
    }

    snprintf(path, sizeof path, "/proc/%d/ctl", pid);
    int fd = open(path, O_RDONLY);
    if (fd == -1) {
        snprintf(path, sizeof path, "/proc/%d/as", pid);
        fd = open(path, O_RDONLY);
    }
    if (fd == -1) return;
    snprintf(path, sizeof path, "/proc/%d/as", pid);
    int as = open(path, O_RDONLY);

    printf("P\t%d\t%s\n", pid, exe);
    procfs_status st;
    int next = 1;
    for (;;) {
        memset(&st, 0, sizeof st);
        st.tid = next;
        if (devctl(fd, DCMD_PROC_TIDSTATUS, &st, sizeof st, NULL) != EOK || st.tid < next) break;
        next = st.tid + 1;
        const char *sn = state_name(st.state);
        printf("T\t%d\t%d\t%d\t%d\t%d\t%s\t%llu\t", pid, (int)st.tid, (int)st.priority,
               (int)st.real_priority, (int)st.policy, sn, (unsigned long long)st.sutime);
        switch (st.state) {
        case STATE_SEND:
        case STATE_REPLY:
            printf("conn\t%d\t%d\n", (int)st.blocked.connect.pid, (int)st.blocked.connect.chid);
            break;
        case STATE_MUTEX:
        case STATE_CONDVAR:
        case STATE_SEM: {
            uint64_t addr = (uint64_t)(uintptr_t)st.blocked.sync.sync;
            sync_t s;
            unsigned owner = 0;
            if (as != -1 && addr && pread(as, &s, sizeof s, (off_t)addr) == (ssize_t)sizeof s)
                owner = (unsigned)s.__owner;
            printf("sync\t%#llx\t%#x\n", (unsigned long long)addr, owner);
            break;
        }
        case STATE_JOIN:
            printf("join\t%d\t-\n", (int)st.blocked.join.tid);
            break;
        case STATE_RECEIVE:
            printf("chan\t%d\t-\n", (int)st.blocked.channel.chid);
            break;
        default:
            printf("-\t-\t-\n");
        }
    }
    if (as != -1) close(as);
    close(fd);
}

int main(int argc, char **argv) {
    if (argc > 1) {                       /* explicit pids */
        for (int i = 1; i < argc; i++) dump(atoi(argv[i]));
        return 0;
    }
    DIR *d = opendir("/proc");
    if (!d) { perror("/proc"); return 1; }
    struct dirent *e;
    while ((e = readdir(d)) != NULL)
        if (e->d_name[0] >= '0' && e->d_name[0] <= '9') dump(atoi(e->d_name));
    closedir(d);
    return 0;
}
