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


def _owner(pid, tid):
    return hex(0x80000000 | ((pid & 0x7FFF) << 16) | tid)


def _t(pid, tid, prio, state, kind="-", a="-", b="-", real=None, cpu_ns=0):
    real = prio if real is None else real
    return f"T\t{pid}\t{tid}\t{prio}\t{real}\t1\t{state}\t{cpu_ns}\t{kind}\t{a}\t{b}"


def test_priority_inversion_without_inheritance():
    from qnx_mcp.analysis import parse_probe, sync_report
    pid = 40979
    text = "\n".join([f"P\t{pid}\t/tmp/inversion",
                      _t(pid, 2, 3, "READY"),
                      _t(pid, 3, 8, "MUTEX", "sync", "0x1000", _owner(pid, 2)),
                      _t(pid, 4, 5, "RUNNING")])
    out = sync_report(*parse_probe(text))
    assert "PRIORITY INVERSION" in out and "tid 4" in out and "PTHREAD_PRIO_INHERIT" in out


def test_inheritance_is_recognised_not_flagged():
    from qnx_mcp.analysis import parse_probe, sync_report
    pid = 40980
    text = "\n".join([f"P\t{pid}\t/tmp/inversion",
                      _t(pid, 2, 8, "RUNNING", real=3),
                      _t(pid, 3, 8, "MUTEX", "sync", "0x1000", _owner(pid, 2)),
                      _t(pid, 4, 5, "READY")])
    out = sync_report(*parse_probe(text))
    assert "PRIORITY INVERSION" not in out
    assert "inheritance at work" in out and "3->8" in out


def test_abba_mutex_deadlock():
    from qnx_mcp.analysis import parse_probe, sync_report
    pid = 45076
    text = "\n".join([f"P\t{pid}\t/tmp/inversion",
                      _t(pid, 2, 6, "MUTEX", "sync", "0x2000", _owner(pid, 3)),
                      _t(pid, 3, 6, "MUTEX", "sync", "0x3000", _owner(pid, 2))])
    out = sync_report(*parse_probe(text))
    assert "DEADLOCK" in out and "global order" in out


def test_inversion_through_fixed_priority_server():
    from qnx_mcp.analysis import parse_probe, sync_report
    text = "\n".join(["P\t100\t/tmp/client", "P\t200\t/tmp/server", "P\t300\t/tmp/hog",
                      _t(100, 1, 20, "REPLY", "conn", "200", "1"),
                      _t(200, 1, 10, "RECEIVE", "chan", "1"),
                      _t(200, 2, 10, "READY"),
                      _t(300, 1, 15, "RUNNING")])
    out = sync_report(*parse_probe(text))
    assert "PRIORITY INVERSION" in out and "_NTO_CHF_FIXED_PRIORITY" in out and "hog(300)" in out


def test_cpu_percent_from_two_snapshots():
    from qnx_mcp.analysis import merge_snapshots
    a = "P\t7\t/x\n" + _t(7, 1, 5, "RUNNING", cpu_ns=0)
    b = "P\t7\t/x\n" + _t(7, 1, 5, "RUNNING", cpu_ns=500_000_000)
    _, ts = merge_snapshots(a, b, 1.0)
    assert round(ts[0].cpu) == 50


def test_real_pidin_mutex_row_names_owner():
    from qnx_mcp.analysis import parse_pidin, mutex_owners, blocking_report
    text = """pid tid name                         prio STATE          Blocked
  704532   1 tmp/inversion                 10r NANOSLEEP
  704532   2 tmp/inversion                  3f READY
  704532   3 tmp/inversion                  8f MUTEX          (0x27d2dec030) 704532-02 #0
  704532   4 tmp/inversion                  5f READY
"""
    ts = parse_pidin(text)
    assert len(ts) == 4
    assert mutex_owners(ts) == {(704532, 3): (704532, 2)}
    assert "held by tmp/inversion(704532) tid 2" in blocking_report(text)


def test_sync_report_uses_pidin_owner_when_word_unknown():
    from qnx_mcp.analysis import parse_probe, sync_report
    pid = 704532
    text = "\n".join([f"P\t{pid}\t/tmp/inversion", _t(pid, 2, 3, "READY"),
                      _t(pid, 3, 8, "MUTEX", "sync", "0x27d2dec030", "0x0"), _t(pid, 4, 5, "READY")])
    out = sync_report(*parse_probe(text), owners={(pid, 3): (pid, 2)})
    assert "PRIORITY INVERSION" in out
