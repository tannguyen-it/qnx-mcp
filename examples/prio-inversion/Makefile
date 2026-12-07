# QNX SDP 8.0: source ~/qnx800/qnxsdp-env.sh first.  VARIANT=gcc_ntoaarch64le for Raspberry Pi 5.
VARIANT ?= gcc_ntox86_64
inversion: inversion.c
	qcc -V$(VARIANT) -Wall -O2 -o $@ $<
clean:
	rm -f inversion
