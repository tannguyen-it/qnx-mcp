# Demo video script (target 2:45, hard limit 3:00)

Record at 1080p. Left: Claude Code terminal. Right: QEMU window with the QNX 8.0 shell. Speed up waiting parts 2-4x and say so on screen.

| Time | Screen | Voice-over |
|---|---|---|
| 0:00-0:15 | Title card "qnx-mcp: let an AI agent drive QNX 8.0", then QEMU booting QNX 8.0 | "AI coding agents are great on Linux. On QNX they're blind: they can't build with qcc, can't deploy, and don't know QNX. qnx-mcp fixes that." |
| 0:15-0:30 | `claude mcp add qnx ...`, ask "What target am I on?" → `target_info` answer | "It's an MCP server. One command connects Claude to a QNX 8.0 target, here in QEMU." |
| 0:30-1:30 | Prompt: "Port examples/linux-sysmon to QNX and run it". Show `port_check` output (epoll, timerfd, inotify, /proc/loadavg), the edits, first `build_deploy_run` with a qcc error, the fix, then output on QNX | "This Linux monitor uses epoll, timerfd and inotify. port_check finds every Linux-only call and the QNX replacement. The agent rewrites it, cross-compiles with qcc, deploys over SSH and runs it, reading the compiler errors itself. This output comes from QNX." |
| 1:30-2:25 | Start the two `deadlock` processes; ask "Why is it hanging?" → `diagnose_blocking` shows the cycle; agent applies the receive-thread fix; rerun prints "got 'ok'" | "Now a QNX-only bug: two processes MsgSend to each other and hang. diagnose_blocking reads pidin, builds a wait-for graph of SEND and REPLY blocked threads and finds the cycle. A generic agent would never see this. The agent adds a receive thread and it works." |
| 2:25-2:45 | README tools table, safety guard refusing `shutdown`, tutorial page | "Dangerous commands are blocked, it runs without anything installed on the target, and there's a full tutorial. Open source, Apache 2.0." |
| 2:45-2:55 | Repo URL | "qnx-mcp. Thanks!" |

## Before recording

- [ ] QEMU image boots, `ssh root@<ip>` works with key, `QNX_*` env set.
- [ ] Do one full dry run; keep the ported `examples/qnx-sysmon` on a branch as fallback.
- [ ] Clear terminal history, large font (18pt+), hide personal info.
- [ ] Upload to YouTube as Public or Unlisted, < 3:00.
