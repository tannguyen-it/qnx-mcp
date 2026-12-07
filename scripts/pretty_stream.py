#!/usr/bin/env python3
"""Render `claude -p --output-format stream-json` as a readable live transcript."""
import json
import sys

B, DIM, CY, GR, YE, RS = "\033[1m", "\033[2m", "\033[36m", "\033[32m", "\033[33m", "\033[0m"


def short(v, n=400):
    s = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
    return s if len(s) <= n else s[:n] + " ..."


def result_text(c):
    if isinstance(c, list):
        c = "\n".join(x.get("text", "") for x in c if isinstance(x, dict))
    c = str(c)
    try:
        return json.loads(c)["result"]
    except (ValueError, KeyError, TypeError):
        return c


for line in sys.stdin:
    try:
        ev = json.loads(line)
    except ValueError:
        continue
    t = ev.get("type")
    if t == "assistant":
        for c in ev["message"].get("content", []):
            if c.get("type") == "text" and c["text"].strip():
                print(f"\n{B}Claude:{RS} {c['text'].strip()}\n", flush=True)
            elif c.get("type") == "tool_use":
                name = c["name"].replace("mcp__qnx__", "qnx.")
                print(f"{CY}> {name}{RS} {DIM}{short(c.get('input', {}), 200)}{RS}", flush=True)
    elif t == "user":
        content = ev.get("message", {}).get("content", [])
        for c in content if isinstance(content, list) else []:
            if c.get("type") == "tool_result":
                out = result_text(c.get("content", "")).strip().splitlines()
                for l in out[:14]:
                    print(f"  {GR}{l[:150]}{RS}")
                if len(out) > 14:
                    print(f"  {DIM}... {len(out) - 14} more lines{RS}")
                sys.stdout.flush()
    elif t == "result":
        print(f"{YE}[done in {ev.get('duration_ms', 0) / 1000:.0f}s]{RS}\n", flush=True)
