#!/usr/bin/env bash
# Runs the whole qnx-mcp demo with Claude Code and records it.
#   bash scripts/record_demo.sh             # scenes 1-3 (connect, port, message-passing deadlock)
#   bash scripts/record_demo.sh inversion   # scene 4 only (priority inversion with diagnose_sync)
# Needs: QEMU VM running with sshd, `claude mcp add qnx ...` done, asciinema installed.
# Produces ~/qnx-demo/demo.cast (terminal recording) and ~/qnx-demo/*.jsonl (raw agent log).
set -u
cd "$(dirname "$0")/.."
OUT=~/qnx-demo
SCENE=${1:-all}
NAME=qnx-demo
[ "$SCENE" = inversion ] && NAME=qnx-demo-inversion
if [ "${1:-}" != "--inner" ]; then
  command -v asciinema >/dev/null || { echo "Install first: sudo apt install -y asciinema"; exit 1; }
  ssh -p "${QNX_TARGET_PORT:-2222}" -o ConnectTimeout=5 -o BatchMode=yes root@127.0.0.1 true \
    || { echo "QNX VM not reachable on port 2222. Start QEMU and sshd first."; exit 1; }
  mkdir -p "$OUT"
  git checkout -q -- examples && git clean -fdq examples
  ssh -p "${QNX_TARGET_PORT:-2222}" -o BatchMode=yes root@127.0.0.1 "slay -f inversion deadlock" >/dev/null 2>&1
  asciinema rec --overwrite -q -c "bash $0 --inner $SCENE" "$OUT/$NAME.cast"
  cp "$OUT/$NAME.cast" /mnt/c/Users/Public/$NAME.cast 2>/dev/null && \
    echo "Saved C:\\Users\\Public\\$NAME.cast - send this file."
  tar czf /mnt/c/Users/Public/$NAME-logs.tgz -C "$OUT" . 2>/dev/null && \
    echo "Saved C:\\Users\\Public\\$NAME-logs.tgz - send this file too."
  exit 0
fi

ask() {
  local id=$1; shift
  printf '\n\033[1;35m%s\033[0m\n\n' "You: $*"
  sleep 2
  claude -p "$*" --verbose --output-format stream-json \
    --allowedTools "mcp__qnx,Read,Edit,Write,Glob,Grep" \
    | tee "$OUT/$id.jsonl" | python3 scripts/pretty_stream.py
}

clear
printf '\033[1mqnx-mcp demo: Claude Code driving QNX 8.0 in QEMU\033[0m\n'
if [ "${2:-all}" = inversion ]; then
  ask 4-inversion "Build examples/prio-inversion/inversion.c and deploy it to /tmp/inversion on the target. Start '/tmp/inversion none 30 >/tmp/inv-none.log 2>&1 &' on the target, wait 3 seconds, then use diagnose_sync to explain why the priority-8 thread cannot get its mutex. Then wait until the first run has finished (it exits after 30 s) and show /tmp/inv-none.log. Only then run '/tmp/inversion inherit 30' on the target (about 10 s), and compare how long the high-priority thread waited in each run. Be concise."
  printf '\n\033[1mDemo finished.\033[0m\n'
  exit 0
fi
ask 1-info "What QNX target am I connected to? Answer in 3 short lines."
ask 2-port "Port examples/linux-sysmon to QNX 8.0 in a new folder examples/qnx-sysmon. Use the qnx port_check tool first and read the qnx://porting-notes resource. Keep the behaviour. Build it with build_deploy_run, run it on the target with 5 ticks, fix any compiler errors, and show me the final output. Be concise."
ask 3-deadlock "Build examples/ipc-deadlock/deadlock.c and deploy it to /tmp/deadlock on the target. Then on the target start '/tmp/deadlock alpha beta >/dev/null 2>&1 &' and '/tmp/deadlock beta alpha >/dev/null 2>&1 &', wait 2 seconds, and use diagnose_blocking to explain why they hang. Then kill both and show that the fixed version works by running this single command on the target: '/tmp/deadlock alpha beta fixed & /tmp/deadlock beta alpha fixed; wait'. Be concise."
printf '\n\033[1mDemo finished.\033[0m\n'
