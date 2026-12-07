"""Smoke-test every qnx-mcp tool against a real QNX 8.0 target (no MCP client needed).

    source ~/qnx800_2/qnxsdp-env.sh
    export QNX_TARGET_PORT=2222 QNX_SDP_ENV=~/qnx800_2/qnxsdp-env.sh
    python scripts/smoke_real.py
"""
from qnx_mcp import server

STEPS = [
    ("target_info", lambda: server.target_info()),
    ("processes(slogger)", lambda: server.processes("slogger")),
    ("system_logs(20)", lambda: server.system_logs(20)),
    ("cpu_hogs", lambda: server.cpu_hogs(1)),
    ("diagnose_blocking", lambda: server.diagnose_blocking()),
    ("port_check(linux-sysmon)", lambda: server.port_check(["examples/linux-sysmon"])),
    ("build_deploy_run(hello)", lambda: server.build_deploy_run(["scripts/hello.c"])),
    ("guard", lambda: server.run("shutdown")),
]

for name, fn in STEPS:
    print(f"\n===== {name} =====")
    try:
        print(fn()[:1500])
    except Exception as e:  # keep going, report everything
        print(f"EXCEPTION: {e!r}")
