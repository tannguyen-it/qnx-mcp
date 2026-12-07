import asyncio
from qnx_mcp import server, target, mock


def fake_exec(argv, timeout):
    return target.Result(0, "ARGV:" + " ".join(argv), "")


def test_tools_registered_and_guard(monkeypatch):
    monkeypatch.setattr(target, "_exec", fake_exec)
    tools = asyncio.run(server.mcp.list_tools())
    names = {t.name for t in tools}
    assert {"target_info", "run", "processes", "system_logs", "build_deploy_run",
            "port_check", "diagnose_blocking"} <= names
    assert "refused" in server.run("shutdown -b")
    out = server.processes("myapp")
    assert "pidin" in out and "-p 2222" in out


def test_build_uses_qcc(monkeypatch):
    monkeypatch.setattr(target, "_exec", fake_exec)
    out = server.build(["a.c"], "/tmp/app")
    assert "qcc -Vgcc_ntox86_64" in out


def test_diagnose_blocking_with_mock(monkeypatch):
    monkeypatch.setattr(server, "T", mock.MockTarget())
    assert "DEADLOCK" in server.diagnose_blocking()
    assert "QNX" in server.target_info()


def test_stop_process_guards_kernel(monkeypatch):
    monkeypatch.setattr(target, "_exec", fake_exec)
    assert "refused" in server.stop_process(1)
    assert "refused" in server.stop_process(42, "TERM; reboot")
    assert "kill -TERM 42" in server.stop_process(42)


def test_diagnose_sync_with_mock(monkeypatch, tmp_path):
    monkeypatch.setattr(server, "T", mock.MockTarget())
    monkeypatch.setenv("HOME", str(tmp_path))
    out = server.diagnose_sync()
    assert "PRIORITY INVERSION" in out and "DEADLOCK" in out
