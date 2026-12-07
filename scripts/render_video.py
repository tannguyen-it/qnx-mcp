#!/usr/bin/env python3
"""Render the qnx-mcp demo video from the real Claude Code stream-json logs.

usage: render.py LOGDIR OUTDIR   -> OUTDIR/frames/*.png + OUTDIR/concat.txt + OUTDIR/captions.srt
"""
import json, os, re, sys, textwrap
from PIL import Image, ImageDraw, ImageFont

LOG, OUT = sys.argv[1], sys.argv[2]
FR = os.path.abspath(os.path.join(OUT, "frames")); os.makedirs(FR, exist_ok=True)
W, H = 1920, 1080
MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
MONOB = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"
SANS = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
SANSB = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
F = ImageFont.truetype(MONO, 24); FB = ImageFont.truetype(MONOB, 24)
CW = F.getlength("M"); LH = 33
BG, TERM, FG, DIM = (14, 17, 23), (22, 26, 34), (220, 224, 230), (120, 128, 140)
CY, GR, YE, MA, RE, OR = (90, 200, 230), (120, 210, 140), (235, 200, 90), (205, 140, 235), (240, 110, 100), (245, 160, 70)
TX, TY, TW, TH = 60, 110, W - 120, 800          # terminal pane
COLS = (TW - 40) // CW; ROWS = (TH - 30) // LH

lines = []          # list of list[(text, color, bold)]
caption, step = "", ""
frames = []         # (png, seconds)
srt = []; tcur = 0.0
marks = {}


def mark(n):
    marks[n] = len(frames)



def wrap_add(text, color=FG, bold=False, indent=0):
    for raw in text.split("\n"):
        chunks = textwrap.wrap(raw, COLS - indent, replace_whitespace=False, drop_whitespace=False) or [""]
        for c in chunks:
            lines.append([(" " * indent + c, color, bold)])


def fit(draw, text, font, maxw):
    words, out, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if draw.textlength(t, font=font) > maxw and cur:
            out.append(cur); cur = w
        else:
            cur = t
    return out + ([cur] if cur else [])


def snap(sec):
    global tcur
    sec = sec * 1.45 if sec >= 0.8 else sec
    im = Image.new("RGB", (W, H), BG); d = ImageDraw.Draw(im)
    hf = ImageFont.truetype(SANSB, 30); ht = "Claude Code  +  qnx-mcp"
    d.text((TX, 38), ht, font=hf, fill=FG)
    d.text((TX + d.textlength(ht, font=hf) + 30, 45), "WSL2 Ubuntu host  ->  QNX 8.0 x86_64 in QEMU (real target)", font=ImageFont.truetype(SANS, 22), fill=DIM)
    if step:
        sf = ImageFont.truetype(SANSB, 24); tw = d.textlength(step, font=sf)
        d.rounded_rectangle((W - TX - tw - 36, 34, W - TX, 78), 20, fill=(40, 60, 90)); d.text((W - TX - tw - 18, 42), step, font=sf, fill=FG)
    d.rounded_rectangle((TX, TY, TX + TW, TY + TH), 14, fill=TERM)
    for i, c in enumerate([(240, 95, 87), (250, 190, 50), (90, 200, 90)]):
        d.ellipse((TX + 18 + i * 26, TY + 12, TX + 32 + i * 26, TY + 26), fill=c)
    y = TY + 40
    for ln in lines[-(ROWS - 1):]:
        x = TX + 20
        for t, col, b in ln:
            d.text((x, y), t, font=FB if b else F, fill=col); x += F.getlength(t)
        y += LH
    if caption:
        cf = ImageFont.truetype(SANS, 32)
        rows = fit(d, caption, cf, W - 240)
        cy = TY + TH + 28 + (2 - len(rows)) * 21
        for r in rows:
            d.text(((W - d.textlength(r, font=cf)) / 2, cy), r, font=cf, fill=(255, 255, 255)); cy += 44
    p = os.path.join(FR, f"{len(frames):05d}.png"); im.save(p); frames.append((p, sec))
    if caption:
        if srt and srt[-1][2] == caption: srt[-1][1] = tcur + sec
        else: srt.append([tcur, tcur + sec, caption])
    tcur += sec


def card(title, sub, sec, extra=()):
    global tcur
    im = Image.new("RGB", (W, H), BG); d = ImageDraw.Draw(im)
    tf, sf, ef = ImageFont.truetype(SANSB, 76), ImageFont.truetype(SANS, 38), ImageFont.truetype(MONO, 28)
    y = 330 - 30 * len(extra)
    d.text(((W - d.textlength(title, font=tf)) / 2, y), title, font=tf, fill=FG); y += 120
    for s in sub.split("\n"):
        d.text(((W - d.textlength(s, font=sf)) / 2, y), s, font=sf, fill=CY); y += 56
    y += 30
    for e in extra:
        d.text(((W - d.textlength(e, font=ef)) / 2, y), e, font=ef, fill=DIM); y += 46
    p = os.path.join(FR, f"{len(frames):05d}.png"); im.save(p); frames.append((p, sec)); tcur += sec


def events(name):
    for l in open(os.path.join(LOG, name)):
        e = json.loads(l)
        if e.get("type") == "assistant":
            for c in e["message"]["content"]:
                yield ("use", c) if c["type"] == "tool_use" else ("text", c) if c["type"] == "text" else (None, c)
        elif e.get("type") == "user" and isinstance(e["message"]["content"], list):
            for c in e["message"]["content"]:
                if c.get("type") == "tool_result" and isinstance(c["content"], str):
                    s = c["content"]
                    try: s = json.loads(s)["result"]
                    except Exception: pass
                    yield "res", s
                    continue


NOISE = re.compile(r"^(QNX_HOST|QNX_TARGET|MAKEFLAGS)=")


def show_result(s, maxl=12, sec=2.5, color=GR, chunk=4):
    out = [l for l in s.replace("/home/tan/qnx-mcp/", "").splitlines() if not NOISE.match(l)]
    while out and not out[0].strip(): out.pop(0)
    more = len(out) - maxl
    out = out[:maxl]
    for i in range(0, len(out), chunk):
        for l in out[i:i + chunk]:
            col = RE if "error" in l else color
            wrap_add(l, col, indent=4)
        snap(0.35 if i + chunk < len(out) else 0.01)
    if more > 0: wrap_add(f"... {more} more lines", DIM, indent=4)
    snap(sec)


def typed(prompt):
    lines.append([]); 
    words = prompt.split(" "); acc = ""
    base = len(lines)
    for k in range(0, len(words), 4):
        acc = " ".join(words[:k + 4])
        del lines[base:]
        wrap_add("> " + acc, MA, True)
        snap(0.12)
    snap(1.0)


shown = [False]


last_cap = [""]


def tool(name, args=""):
    shown[0] = True
    lines.append([("● ", CY, True), (name, CY, True), ("  " + args, DIM, False)])
    snap(2.0 if caption != last_cap[0] else 0.9)
    last_cap[0] = caption


def say(text, sec=None, maxl=40):
    lines.append([])
    t = re.sub(r"\*\*(.+?)\*\*", r"\1", text.strip()).replace("`", "")
    rows = []
    for l in t.split("\n"):
        if re.match(r"^\|[-| ]+\|$", l.strip()) or l.strip() == "| Linux | QNX 8.0 |":
            continue
        m = re.match(r"^\|(.+?)\|(.+)\|$", l.strip())
        rows.append(f"  {m.group(1).strip():<20} -> {m.group(2).strip()}" if m else l)
    wl = rows[:maxl]
    wrap_add("Claude: " + wl[0], FG, True)
    for l in wl[1:]:
        wrap_add(l, FG)
    snap(sec or min(9, 2 + len(t) / 90))


# ---------------------------------------------------------------- storyboard
mark("g1")
card("qnx-mcp", "Let an AI agent drive QNX 8.0\nbuild · deploy · run · observe · debug",
     4.5, ("An MCP server for Claude Code and any MCP client",))

# Scene 1
step = "1/3  Connect"
caption = "Claude Code runs in WSL2. qnx-mcp gives it tools that reach a real QNX 8.0 VM over SSH."
mark("g2")
typed("What QNX target am I connected to? Answer in 3 short lines.")
for k, c in events("1-info.jsonl"):
    if k == "use" and c["name"] == "mcp__qnx__target_info":
        tool("qnx.target_info")
    elif k == "res" and "QNX qnxvm" in c:
        caption = "target_info runs uname and pidin info on the target. Nothing is installed on QNX."
        show_result(c, 6, 2.5)
    elif k == "text":
        say(c["text"], 4)

# Scene 2
lines.clear(); step = "2/3  Port Linux code"
caption = "Next: a Linux system monitor built on epoll, timerfd, inotify, sysinfo and /proc/loadavg."
mark("g3")
typed("Port examples/linux-sysmon to QNX 8.0 in examples/qnx-sysmon. Use port_check first and read qnx://porting-notes. Build it with build_deploy_run, run it with 5 ticks, fix any compiler errors.")
builds = 0
for k, c in events("2-port.jsonl"):
    if k == "use":
        n, a = c["name"], c["input"]
        if n == "mcp__qnx__port_check":
            tool("qnx.port_check", "examples/linux-sysmon")
        elif n == "ReadMcpResourceTool":
            mark("g4")
            caption = "It reads the qnx://porting-notes cheat-sheet that ships with the server."
            tool("read resource", "qnx://porting-notes")
        elif n == "Write" and a["file_path"].endswith("sysmon.c"):
            caption = "It rewrites the event loop the QNX way: a timer that delivers pulses to a channel."
            tool("Write", "examples/qnx-sysmon/sysmon.c  (112 lines)")
            code = a["content"].splitlines()[72:86]
            for i, l in enumerate(code):
                wrap_add(f"{73 + i:4}  {l}", (170, 180, 200), indent=2)
            snap(6)
        elif n == "mcp__qnx__build_deploy_run":
            builds += 1
            if builds == 1:
                mark("g5")
                caption = "build_deploy_run: qcc cross-compiles on the host, scp copies it, and it runs on QNX."
            tool("qnx.build_deploy_run", "qnx-sysmon/sysmon.c  args: /tmp/sysmon.conf 5")
        elif n == "Edit" and a["file_path"].endswith("sysmon.c"):
            caption = "The agent reads the real qcc error and fixes it: EOK lives in errno.h."
            tool("Edit", "qnx-sysmon/sysmon.c  + #include <errno.h>")
    elif k == "res":
        if c.startswith("15 Linux-only"):
            caption = "port_check finds 15 Linux-only usages and names the QNX 8.0 replacement for each."
            show_result(c, 11, 4.5, OR)
        elif c.startswith("build failed"):
            show_result(c.replace("[stderr]\n", ""), 7, 4, YE)
        elif c.startswith("build ok"):
            caption = "Second try: it builds, deploys and runs. This output comes from QNX itself."
            show_result(c, 8, 4.5)
    elif k == "text" and "Final output" in c["text"]:
        caption = "Ported, with a summary of every change. About 75 seconds from prompt to running on QNX."
        t = c["text"]
        t = t[t.index("**What changed**"):t.index("Output format")] if "**What changed**" in t else t
        say("Ported. What changed:\n" + t.split("\n", 2)[2], 6, 14)

# Scene 3
lines.clear(); step = "3/3  Debug a hang"
caption = "QNX services talk by synchronous message passing. Two processes that MsgSend to each other hang forever."
mark("g6")
typed("Build examples/ipc-deadlock, deploy it to /tmp/deadlock, start 'deadlock alpha beta &' and 'deadlock beta alpha &', then use diagnose_blocking to explain why they hang. Then show the fixed version.")
for k, c in events("3-deadlock.jsonl"):
    if k == "use":
        n, a = c["name"], c["input"]
        if n == "mcp__qnx__build":
            tool("qnx.build", "ipc-deadlock/deadlock.c")
        elif n == "mcp__qnx__deploy_and_run":
            tool("qnx.deploy_and_run", "-> /tmp/deadlock")
        elif n == "mcp__qnx__run":
            if "fixed" in a["command"]:
                mark("g7")
                caption = "The fix most QNX servers use: a dedicated MsgReceive thread. Now both finish."
            tool("qnx.run", a["command"].replace(" >/dev/null 2>&1", ""))
        elif n == "mcp__qnx__diagnose_blocking":
            caption = "diagnose_blocking reads the live pidin thread table and builds a wait-for graph."
            tool("qnx.diagnose_blocking")
    elif k == "res":
        if c.startswith("exit=0\nQNX_HOST"):
            show_result("build ok", 2, 0.8)
        elif c.startswith("exit=2"):
            show_result(c, 3, 1.0)
        elif c.strip() == "exit=0\nstarted":
            show_result(c, 2, 2.0)
        elif "DEADLOCK" in c:
            caption = "DEADLOCK found: each process is SEND/REPLY-blocked on the other. A generic agent cannot see this."
            show_result(c.replace("tmp/deadlock", "/tmp/deadlock"), 2, 6, RE)
        elif "got 'ok'" in c:
            show_result(c, 6, 4)
    elif k == "text" and "Why they hang" in c["text"]:
        caption = "One prompt: reproduce, diagnose and fix, on a real QNX 8.0 target."
        t = c["text"]; t = t[t.index("Each process"):t.index("**Fix:**")]
        say(t, 6)

step = ""; caption = ""
mark("g8")
card("qnx-mcp", "15 tools · port_check · diagnose_blocking · safety guard\nNo agent on the target: just SSH and stock QNX utilities",
     6, ("github.com/tannguyen-it/qnx-mcp   ·   Apache-2.0", "QNX SDP 8.0 · qcc gcc_ntox86_64 · QEMU x86_64", "Built for the QNX Global Hackathon 2026"))

AUD = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "audio_durations.json"))) if os.path.exists(os.path.join(os.path.dirname(os.path.abspath(__file__)), "audio_durations.json")) else {}
order = sorted(marks, key=lambda k: marks[k])
starts = {}
for i, g in enumerate(order):
    a, b = marks[g], marks[order[i + 1]] if i + 1 < len(order) else len(frames)
    seg = frames[a:b]; total = sum(d for _, d in seg)
    need = AUD.get(g, 0) + 1.0
    if total < need:
        long = sum(d for _, d in seg if d >= 0.8) or total
        k = 1 + (need - total) / long
        for j in range(a, b):
            p_, d_ = frames[j]
            if d_ >= 0.8 or long == total: frames[j] = (p_, d_ * k)
t = 0.0
for i, (p_, d_) in enumerate(frames):
    for g in order:
        if marks[g] == i: starts[g] = t
    t += d_
json.dump(starts, open(os.path.join(OUT, "timeline.json"), "w"), indent=1)
print("timeline", {k: round(v, 1) for k, v in starts.items()}, "total", round(t, 1))

with open(os.path.join(OUT, "concat.txt"), "w") as f:
    for p, s in frames:
        f.write(f"file '{p}'\nduration {s:.3f}\n")
    f.write(f"file '{frames[-1][0]}'\n")


def ts(x):
    return f"{int(x // 3600):02}:{int(x % 3600 // 60):02}:{int(x % 60):02},{int(x * 1000 % 1000):03}"


with open(os.path.join(OUT, "captions.srt"), "w") as f:
    for i, (a, b, t) in enumerate(srt, 1):
        f.write(f"{i}\n{ts(a)} --> {ts(b)}\n{t}\n\n")
print(f"{len(frames)} frames, {tcur:.1f}s, {len(srt)} captions")
