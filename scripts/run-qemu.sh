#!/bin/sh
# Boot the mkqnximage QEMU image without KVM (e.g. WSL2 on Windows 10) with SSH on localhost:2222.
# Run from the directory where you ran mkqnximage (it holds output/).
exec qemu-system-x86_64 -smp 2 -cpu max -m 1G \
  -drive file=output/disk-qemu.vmdk,if=ide,id=drv0 \
  -netdev user,id=net0,hostfwd=tcp::2222-:22 -device virtio-net-pci,netdev=net0 \
  -kernel output/ifs.bin \
  -object rng-random,filename=/dev/urandom,id=rng0 -device virtio-rng-pci,rng=rng0 \
  -nographic
# Under TCG, OpenSSL's CPU feature detection crashes sshd at boot. In the QNX console run once:
#   OPENSSL_ia32cap=0:0 /system/bin/sshd -f /system/etc/ssh/sshd_config
