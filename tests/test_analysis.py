import os
from qnx_mcp import analysis, mock

HERE = os.path.dirname(__file__)
SYSMON = os.path.join(HERE, "..", "examples", "linux-sysmon")


def test_port_check_finds_linux_apis_in_sysmon():
    findings = analysis.port_check([SYSMON])
    apis = {f.api for f in findings}
    assert {"epoll", "timerfd", "inotify", "sysinfo()", "Linux /proc text files", "Linux link flags"} <= apis
    report = analysis.format_findings(findings)
    assert "ionotify" in report and "poll()" in report


def test_port_check_clean_code(tmp_path):
    p = tmp_path / "ok.c"
    p.write_text("#include <poll.h>\nint main(void){return poll(0,0,0);}\n")
    assert analysis.port_check([str(p)]) == []
    assert "No Linux-only" in analysis.format_findings([])


def test_parse_pidin():
    ts = analysis.parse_pidin(mock.PIDIN)
    assert len(ts) == 10
    srv = [t for t in ts if t.pid == 28683]
    assert [t.state for t in srv] == ["REPLY", "SEND"] and srv[0].blocked == "28684"


def test_deadlock_detected():
    cycles = analysis.find_deadlocks(analysis.parse_pidin(mock.PIDIN))
    assert len(cycles) == 1 and set(cycles[0]) == {28683, 28684}
    rep = analysis.blocking_report(mock.PIDIN)
    assert "DEADLOCK" in rep and "sensor_srv" in rep and "logger_srv" in rep


def test_no_deadlock_when_one_thread_can_progress():
    text = mock.PIDIN.replace("28683   2 /tmp/sensor_srv     10r SEND        28684",
                              "28683   2 /tmp/sensor_srv     10r RECEIVE     2")
    assert analysis.find_deadlocks(analysis.parse_pidin(text)) == []


REAL_PIDIN = """     pid tid name               prio STATE       Blocked
   57351   1 proc/boot/ksh       10r REPLY       49157
   49157   1 proc/boot/devc-ser8250 24r RECEIVE  1
  163853   3 system/bin/io-sock  21r SEM         3b1ecd81d8
  163853   4 system/bin/io-sock  21r SEM         3b1ecd80d8
  163853  19 system/bin/io-sock  21r CONDVAR     (0x3b1ed3ed4c)
"""


def test_real_pidin_groups_idle_workers():
    rep = analysis.blocking_report(REAL_PIDIN)
    assert "No message-passing deadlock" in rep
    assert "system/bin/io-sock(163853): 1 CONDVAR, 2 SEM" in rep
    assert "REPLY on proc/boot/devc-ser8250(49157)" in rep
    assert "<-- check" not in rep
