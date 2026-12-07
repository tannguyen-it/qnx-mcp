"""Check diagnose_sync on a real QNX 8.0 target with the three prio-inversion scenarios.

    source ~/qnx800_2/qnxsdp-env.sh
    export QNX_TARGET_PORT=2222 QNX_SDP_ENV=~/qnx800_2/qnxsdp-env.sh
    python scripts/smoke_sync.py | tee /mnt/c/Users/Public/qnx-sync.txt

Also prints the raw probe lines for the example process, so the owner-word decoding can be checked.
"""
import os
import time

from qnx_mcp import server

T = server.T
EX = "examples/prio-inversion/inversion.c"


def show(title, text):
    print(f"\n===== {title} =====\n{text}", flush=True)


out = os.path.join(os.path.expanduser("~"), ".cache", "qnx-mcp", "inversion")
os.makedirs(os.path.dirname(out), exist_ok=True)
b = T.host_build([EX], out, "-Wall -O2")
show("build inversion", b.text())
if b.code != 0:
    raise SystemExit(1)
show("deploy", T.push(out, "/tmp/inversion").text())
T.run("chmod +x /tmp/inversion; slay -f inversion 2>/dev/null; true")

show("diagnose_sync (idle system, expect no findings)", server.diagnose_sync())

for mode in ("none", "inherit", "abba"):
    T.run(f"/tmp/inversion {mode} 12 > /tmp/inversion-{mode}.log 2>&1 < /dev/null &", timeout=10)
    time.sleep(1.5)
    pid = T.run("pidin -f an | grep inversion | head -1 | awk '{print $1}'").stdout.strip()
    show(f"{mode}: pidin -p {pid}", T.run(f"pidin -p {pid}").text() if pid else "process not found")
    if pid.isdigit():
        show(f"{mode}: raw probe", T.run(f"/tmp/qnxmcp-syncprobe {pid}").text())
    show(f"{mode}: diagnose_sync", server.diagnose_sync())
    T.run("sleep 12", timeout=30)
    show(f"{mode}: program output", T.run(f"cat /tmp/inversion-{mode}.log").text())

T.run("slay -f inversion 2>/dev/null; true")
