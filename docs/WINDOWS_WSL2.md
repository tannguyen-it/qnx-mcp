# Running the qnx-mcp demo from Windows (WSL2)

The smoothest path on a Windows PC is to do everything inside **WSL2 Ubuntu**: the QNX SDP 8.0 Linux host tools, QEMU with KVM acceleration, Python and Claude Code all live in one Linux environment.

## 1. WSL2 + Ubuntu (10 min)

In an **administrator PowerShell**:

```powershell
wsl --install -d Ubuntu-24.04
wsl --update
```

Reboot if asked, open "Ubuntu", create your Linux user. Windows 11 exposes KVM to WSL2 by default; check with:

```bash
ls -l /dev/kvm        # should exist
sudo usermod -aG kvm $USER   # then close and reopen Ubuntu
```

## 2. QNX Software Center + SDP 8.0 inside WSL (30 min)

1. In Windows, download the **Linux** installer of QNX Software Center (`qnx-setup-*-linux.run`) from <https://www.qnx.com/download/group.html?programid=29178>.
2. In Ubuntu:

   ```bash
   sudo apt update && sudo apt install -y default-jre libgtk-3-0 libswt-gtk-4-java
   cp /mnt/c/Users/<you>/Downloads/qnx-setup-*-linux.run ~ && chmod +x ~/qnx-setup-*-linux.run
   ~/qnx-setup-*-linux.run          # GUI opens through WSLg
   ```

3. Sign in with your myQNX account, **Add Installation → QNX Software Development Platform 8.0**, install to `~/qnx800`.
4. Test:

   ```bash
   source ~/qnx800/qnxsdp-env.sh
   qcc -V                            # gcc_ntox86_64 should be listed
   ```

## 3. Boot QNX 8.0 in QEMU

> **QEMU needs two extra SDP packages.** In QNX Software Center → *Install New Packages*, add **Connectivity - PCI HW Module x86** and **Networking - io-sock Virtio Drivers**, otherwise `mkqnximage --type=qemu` refuses to build.

```bash
sudo apt install -y qemu-system-x86 bridge-utils net-tools
ssh-keygen -t ed25519 -N "" -f ~/.ssh/id_ed25519   # if you have no key yet
mkdir -p ~/qnxvm && cd ~/qnxvm
source ~/qnx800/qnxsdp-env.sh
mkqnximage --help                                   # options verified on SDP 8.0 (Dec 2026)
mkqnximage --type=qemu --arch=x86_64 --hostname=qnxvm --ssh-ident=$HOME/.ssh/id_ed25519.pub --run=-h   # -h = headless
mkqnximage --getip                                  # prints the VM IP
```

Find the VM's IP (printed at boot, or `ifconfig` in the QNX console), then from Ubuntu:

```bash
ssh root@<vm-ip> uname -a      # QNX ... 8.0.0 ... x86_64
```

## 4. Claude Code + qnx-mcp

```bash
sudo apt install -y python3-venv git nodejs npm
npm install -g @anthropic-ai/claude-code
git clone https://github.com/tannguyen-it/qnx-mcp && cd qnx-mcp
python3 -m venv .venv && . .venv/bin/activate && pip install -e ".[dev]" && pytest -q
export QNX_TARGET_HOST=<vm-ip> QNX_TARGET_PORT=22 QNX_TARGET_USER=root
export QNX_SDP_ENV=~/qnx800/qnxsdp-env.sh QNX_ARCH=gcc_ntox86_64
claude mcp add qnx -e QNX_TARGET_HOST -e QNX_TARGET_PORT -e QNX_TARGET_USER -e QNX_SDP_ENV -e QNX_ARCH -- "$PWD/.venv/bin/qnx-mcp"
claude
```

Ask: *"What QNX target am I connected to?"* — the answer should come from `target_info`.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `/dev/kvm` missing | Enable "Virtual Machine Platform" and virtualization in BIOS; on Windows 10 run QEMU without KVM (slow but works). |
| Software Center window doesn't open | `wsl --update`, then `wsl --shutdown` and reopen Ubuntu (WSLg). |
| `ssh` hangs | VM still booting, or wrong IP; check `ifconfig` in the QNX console. |
| `qcc: command not found` in the MCP build tool | `QNX_SDP_ENV` must point to `qnxsdp-env.sh`. |
