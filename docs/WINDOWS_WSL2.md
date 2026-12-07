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

> **QEMU needs extra SDP packages.** In QNX Software Center → *Install New Packages*, add **Connectivity - PCI HW Module x86**, **Networking - io-sock Virtio Drivers** and **Networking - DHCP**.

```bash
sudo apt install -y qemu-system-x86 python3-venv git
ssh-keygen -t ed25519 -N "" -f ~/.ssh/id_ed25519   # if you have no key yet
mkdir -p ~/qnxvm && cd ~/qnxvm
source ~/qnx800/qnxsdp-env.sh
mkqnximage --type=qemu --arch=x86_64 --hostname=qnxvm --ssh-ident=$HOME/.ssh/id_ed25519.pub
git clone https://github.com/tannguyen-it/qnx-mcp ~/qnx-mcp
bash ~/qnx-mcp/scripts/run-qemu.sh       # keep this window open
```

On **Windows 10**, `/dev/kvm` may exist but KVM still fails ("failed to initialize kvm"), and `mkqnximage --run` also needs a bridge and dnsmasq. `run-qemu.sh` avoids both: software CPU emulation and user-mode networking with host port 2222 forwarded to the guest's SSH. Boot takes 1 to 2 minutes.

In the QNX console, start sshd by hand (the boot-time one crashes under the emulated CPU because of OpenSSL's CPU detection):

```sh
OPENSSL_ia32cap=0:0 /system/bin/sshd -f /system/etc/ssh/sshd_config
```

Then, in a second Ubuntu window:

```bash
ssh -p 2222 root@127.0.0.1 uname -a      # QNX qnxvm 8.0.0 ... x86_64
```

## 4. Claude Code + qnx-mcp

Claude Code needs Node.js 22+; Ubuntu's apt package is older, so use nvm:

```bash
curl -o- https://raw.githubusercontent.com/nvm-sh/nvm/v0.40.3/install.sh | bash
# close and reopen Ubuntu
nvm install 22 && npm install -g @anthropic-ai/claude-code

cd ~/qnx-mcp && python3 -m venv .venv && . .venv/bin/activate && pip install -e ".[dev]" && pytest -q
export QNX_TARGET_PORT=2222 QNX_SDP_ENV=~/qnx800/qnxsdp-env.sh
python scripts/smoke_real.py          # every tool against the real VM
claude mcp add qnx -e QNX_TARGET_PORT=2222 -e QNX_SDP_ENV=$HOME/qnx800/qnxsdp-env.sh -- "$PWD/.venv/bin/qnx-mcp"
claude
```

Ask: *"What QNX target am I connected to?"*, and the answer should come from `target_info`. To replay the full demo unattended: `sudo apt install -y asciinema && bash scripts/record_demo.sh`.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `/dev/kvm` missing | Enable "Virtual Machine Platform" and virtualization in BIOS; on Windows 10 run QEMU without KVM (slow but works). |
| Software Center window doesn't open | `wsl --update`, then `wsl --shutdown` and reopen Ubuntu (WSLg). |
| `ssh` hangs or `Connection reset` | VM still booting, or sshd not started; run the `OPENSSL_ia32cap=0:0 ... sshd` line in the QNX console. |
| `qcc` segfaults | Some SDK files may be truncated (we saw three cut at exactly 20 MiB). Reinstall SDP 8.0 into a fresh folder. |
| npm warns `EBADENGINE ... node >=22` | Install Node 22 with nvm (see step 4). |
| `qcc: command not found` in the MCP build tool | `QNX_SDP_ENV` must point to `qnxsdp-env.sh`. |
