"""Canned QNX target for QNX_MCP_MOCK=1: lets anyone try the MCP tools (and the CI run them) without QNX.

Outputs are illustrative samples shaped like QNX 8.0 utilities, not captured from a live system.
The process table contains a deliberate client/server message-passing deadlock so `diagnose_blocking`
has something to find.
"""
from __future__ import annotations

import os

from .target import Result

PIDIN = """\
     pid tid name               prio STATE       Blocked
       1   1 /proc/boot/procnto-smp-instr   0f READY
       1   2 /proc/boot/procnto-smp-instr 255r RECEIVE     1
    4099   1 proc/boot/slogger2  10r RECEIVE     1
    8196   1 proc/boot/pipe      10r RECEIVE     1
   12293   1 proc/boot/devc-pty  10r RECEIVE     1
   20490   1 usr/sbin/sshd       10r SIGWAITINFO
   28683   1 /tmp/sensor_srv     10r REPLY       28684
   28683   2 /tmp/sensor_srv     10r SEND        28684
   28684   1 /tmp/logger_srv     10r SEND        28683
   28685   1 /tmp/ui_client      10r REPLY       28683
"""

PROBE = """\
P	1	/proc/boot/procnto-smp-instr
T	1	1	0	0	1	READY	900000000	-	-	-
P	20490	/system/bin/sshd
T	20490	1	10	10	2	SIGWAITINFO	5000000	-	-	-
P	40979	/tmp/inversion
T	40979	1	10	10	2	NANOSLEEP	1000000	-	-	-
T	40979	2	3	3	1	READY	2000000	-	-	-
T	40979	3	8	8	1	MUTEX	100000	sync	0x8048a40	0xa0130002
T	40979	4	5	5	1	RUNNING	3000000000	-	-	-
P	45076	/tmp/inversion
T	45076	1	10	10	2	NANOSLEEP	900000	-	-	-
T	45076	2	6	6	2	MUTEX	100000	sync	0x8048a80	0xb0140003
T	45076	3	6	6	2	MUTEX	100000	sync	0x8048a60	0xb0140002
=====QNXMCP=====
P	1	/proc/boot/procnto-smp-instr
T	1	1	0	0	1	READY	1890000000	-	-	-
P	20490	/system/bin/sshd
T	20490	1	10	10	2	SIGWAITINFO	5000000	-	-	-
P	40979	/tmp/inversion
T	40979	1	10	10	2	NANOSLEEP	1000000	-	-	-
T	40979	2	3	3	1	READY	2000000	-	-	-
T	40979	3	8	8	1	MUTEX	100000	sync	0x8048a40	0xa0130002
T	40979	4	5	5	1	RUNNING	4000000000	-	-	-
P	45076	/tmp/inversion
T	45076	1	10	10	2	NANOSLEEP	900000	-	-	-
T	45076	2	6	6	2	MUTEX	100000	sync	0x8048a80	0xb0140003
T	45076	3	6	6	2	MUTEX	100000	sync	0x8048a60	0xb0140002
"""

CANNED = {
    "uname": "QNX localhost 8.0.0 2024/12/05-10:00:00EST x86pc x86_64",
    "pidin info": "CPU:X86_64 Release:8.0.0 FreeMem:1843Mb/2047Mb BootTime:Dec 01 12:00:00 UTC 2026\n"
                  " Processes: 9, Threads: 10\n Processor1: 0 Intel QEMU Virtual CPU 2400MHz FPU",
    "slog2info": "Jan 01 00:00:01.001 procnto.1 ......0 ....0   QNX 8.0.0 starting\n"
                 "Jan 01 00:00:03.512 sensor_srv.28683 main..0 ....2 * opened /dev/sensor0\n"
                 "Jan 01 00:00:03.513 logger_srv.28684 main..0 ....3 * MsgSend to sensor_srv for config",
    "hogs": "PID           NAME  MSEC PIDS  SYS       MEMORY\n1 procnto-smp-instr  1980  99%  99%   92k   0%\n",
}


class MockTarget:
    host, port, user, arch = "mock", 0, "root", os.environ.get("QNX_ARCH", "gcc_ntox86_64")

    def run(self, command: str, timeout: int = 60) -> Result:
        if "qnxmcp-syncprobe" in command:
            return Result(0, PROBE + "=====QNXMCP=====\n" + PIDIN, "")
        if command.strip() == "pidin" or command.startswith("pidin -f") or command.startswith("pidin -p"):
            out = PIDIN
        else:
            out = "\n".join(v for k, v in CANNED.items() if k in command) or f"[mock] would run: {command}"
        return Result(0, out, "")

    def push(self, local: str, remote: str, timeout: int = 120) -> Result:
        return Result(0, f"[mock] copied {local} -> {remote}", "")

    def pull(self, remote: str, local: str, timeout: int = 120) -> Result:
        return Result(0, f"[mock] copied {remote} -> {local}", "")

    def host_build(self, sources: list[str], output: str, flags: str = "", timeout: int = 300) -> Result:
        missing = [s for s in sources if not os.path.exists(s)]
        if missing:
            return Result(1, "", f"[mock] missing sources: {missing}")
        return Result(0, f"[mock] qcc -V{self.arch} {flags} -o {output} {' '.join(sources)}", "")
