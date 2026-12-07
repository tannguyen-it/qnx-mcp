CC ?= cc
CFLAGS ?= -Wall -O2
sysmon: sysmon.c
	$(CC) $(CFLAGS) -o $@ $< -lrt
clean:
	rm -f sysmon
