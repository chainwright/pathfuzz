# Target-side build with qcc (QNX SDP 8.0, GCC 12.2). Needs the SDK environment
# (source ~/qnx800/qnxsdp-env.sh); on a macOS host run it inside the qnx-build
# container (see ../build/build_in_container.sh).
#
# Outputs go to ../build/out/<variant>/ (gitignored).
VARIANT ?= gcc_ntox86_64
OUT     ?= ../build/out/$(VARIANT)
CC       = qcc
CFLAGS   = -V$(VARIANT) -Wall -Wextra -O1 -g -fno-omit-frame-pointer
ASAN     = -fsanitize=address -lasan
COV      = -fsanitize-coverage=trace-pc   # GCC edge callback (qcc has no trace-pc-guard)

.PHONY: all cov clean guarded logbuf logbuf_guarded ring ring_guarded harness

# the harness tools alone (agent, sender, 1 kHz client, watchdog): all a
# target needs that brings its own driver binary
harness: $(OUT)/pf_agent $(OUT)/cov_read $(OUT)/pf_send $(OUT)/rt_client $(OUT)/pf_watchdog

all: $(OUT)/sensor_rm $(OUT)/sensor_rm_noasan $(OUT)/sensor_rm_p1 $(OUT)/sensor_rm_p1_noasan $(OUT)/pf_send $(OUT)/rt_client $(OUT)/pf_watchdog

# coverage-guided loop pieces: instrumented driver + twin (linked with our
# edge runtime cov_rt.o) and the on-target execution agent + map reader.
cov: $(OUT)/sensor_rm_cov $(OUT)/sensor_rm_p1_cov $(OUT)/pf_agent $(OUT)/cov_read

$(OUT)/cov_rt.o: common/cov_rt.c | $(OUT)
	$(CC) $(CFLAGS) -c -o $@ common/cov_rt.c

$(OUT)/sensor_rm_cov: sensor_rm/sensor_rm.c sensor_rm/sensor_msg.h $(OUT)/cov_rt.o | $(OUT)
	$(CC) $(CFLAGS) $(COV) -o $@ sensor_rm/sensor_rm.c $(OUT)/cov_rt.o

$(OUT)/sensor_rm_p1_cov: sensor_rm/sensor_rm.c sensor_rm/sensor_msg.h $(OUT)/cov_rt.o | $(OUT)
	$(CC) $(CFLAGS) $(COV) -DPLANT_1 -o $@ sensor_rm/sensor_rm.c $(OUT)/cov_rt.o

$(OUT)/pf_agent: common/pf_agent.c common/pf_probe.h | $(OUT)
	$(CC) $(CFLAGS) -o $@ common/pf_agent.c

$(OUT)/cov_read: common/cov_read.c | $(OUT)
	$(CC) $(CFLAGS) -o $@ common/cov_read.c

# harden-and-prove: the planted build plus a Pathfuzz-generated guard header
# (make guarded GUARD_H=/abs/path/pf_guard.h). Always rebuilt: the guard changes.
guarded: | $(OUT)
	@test -n "$(GUARD_H)" || { echo "usage: make guarded GUARD_H=/abs/pf_guard.h"; exit 2; }
	$(CC) $(CFLAGS) -DPLANT_1 -DPF_GUARD_H='"$(GUARD_H)"' -o $(OUT)/sensor_rm_p1_guarded sensor_rm/sensor_rm.c

# second demo driver (logbuf_rm): planted case #2 is an offset+length window
# check done in 32 bits; the clean twin asks the same question without a sum.
LOGBUF = logbuf_rm/logbuf_rm.c logbuf_rm/logbuf_msg.h
logbuf: $(OUT)/logbuf_rm_noasan $(OUT)/logbuf_rm_p2_noasan $(OUT)/logbuf_rm_cov $(OUT)/logbuf_rm_p2_cov

$(OUT)/logbuf_rm_noasan: $(LOGBUF) | $(OUT)
	$(CC) $(CFLAGS) -o $@ logbuf_rm/logbuf_rm.c

$(OUT)/logbuf_rm_p2_noasan: $(LOGBUF) | $(OUT)
	$(CC) $(CFLAGS) -DPLANT_2 -o $@ logbuf_rm/logbuf_rm.c

$(OUT)/logbuf_rm_cov: $(LOGBUF) $(OUT)/cov_rt.o | $(OUT)
	$(CC) $(CFLAGS) $(COV) -o $@ logbuf_rm/logbuf_rm.c $(OUT)/cov_rt.o

$(OUT)/logbuf_rm_p2_cov: $(LOGBUF) $(OUT)/cov_rt.o | $(OUT)
	$(CC) $(CFLAGS) $(COV) -DPLANT_2 -o $@ logbuf_rm/logbuf_rm.c $(OUT)/cov_rt.o

logbuf_guarded: | $(OUT)
	@test -n "$(GUARD_H)" || { echo "usage: make logbuf_guarded GUARD_H=/abs/pf_guard.h"; exit 2; }
	$(CC) $(CFLAGS) -DPLANT_2 -DPF_GUARD_H='"$(GUARD_H)"' -o $(OUT)/logbuf_rm_p2_guarded logbuf_rm/logbuf_rm.c

# third demo driver (ring_rm): planted case #3 stores a wait threshold it can
# never meet, so the driver goes silent; the clean twin refuses the value.
RING = ring_rm/ring_rm.c ring_rm/ring_msg.h
ring: $(OUT)/ring_rm_noasan $(OUT)/ring_rm_p3_noasan $(OUT)/ring_rm_cov $(OUT)/ring_rm_p3_cov

$(OUT)/ring_rm_noasan: $(RING) | $(OUT)
	$(CC) $(CFLAGS) -o $@ ring_rm/ring_rm.c

$(OUT)/ring_rm_p3_noasan: $(RING) | $(OUT)
	$(CC) $(CFLAGS) -DPLANT_3 -o $@ ring_rm/ring_rm.c

$(OUT)/ring_rm_cov: $(RING) $(OUT)/cov_rt.o | $(OUT)
	$(CC) $(CFLAGS) $(COV) -o $@ ring_rm/ring_rm.c $(OUT)/cov_rt.o

$(OUT)/ring_rm_p3_cov: $(RING) $(OUT)/cov_rt.o | $(OUT)
	$(CC) $(CFLAGS) $(COV) -DPLANT_3 -o $@ ring_rm/ring_rm.c $(OUT)/cov_rt.o

ring_guarded: | $(OUT)
	@test -n "$(GUARD_H)" || { echo "usage: make ring_guarded GUARD_H=/abs/pf_guard.h"; exit 2; }
	$(CC) $(CFLAGS) -DPLANT_3 -DPF_GUARD_H='"$(GUARD_H)"' -o $(OUT)/ring_rm_p3_guarded ring_rm/ring_rm.c

$(OUT):
	mkdir -p $(OUT)

# clean twin: no planted defects -> must yield zero findings
$(OUT)/sensor_rm: sensor_rm/sensor_rm.c sensor_rm/sensor_msg.h | $(OUT)
	$(CC) $(CFLAGS) $(ASAN) -o $@ sensor_rm/sensor_rm.c

$(OUT)/sensor_rm_noasan: sensor_rm/sensor_rm.c sensor_rm/sensor_msg.h | $(OUT)
	$(CC) $(CFLAGS) -o $@ sensor_rm/sensor_rm.c

# planted case #1 (length field trusted), with and without ASan
$(OUT)/sensor_rm_p1: sensor_rm/sensor_rm.c sensor_rm/sensor_msg.h | $(OUT)
	$(CC) $(CFLAGS) $(ASAN) -DPLANT_1 -o $@ sensor_rm/sensor_rm.c

$(OUT)/sensor_rm_p1_noasan: sensor_rm/sensor_rm.c sensor_rm/sensor_msg.h | $(OUT)
	$(CC) $(CFLAGS) -DPLANT_1 -o $@ sensor_rm/sensor_rm.c

$(OUT)/pf_send: common/pf_send.c common/pf_probe.h | $(OUT)
	$(CC) $(CFLAGS) -o $@ common/pf_send.c

# harness supervisor: restart on exit + heartbeat watchdog (hang recovery)
$(OUT)/pf_watchdog: common/pf_watchdog.c common/pf_probe.h | $(OUT)
	$(CC) $(CFLAGS) -o $@ common/pf_watchdog.c

$(OUT)/rt_client: common/rt_client.c common/pf_probe.h | $(OUT)
	$(CC) $(CFLAGS) -o $@ common/rt_client.c

clean:
	rm -f $(OUT)/sensor_rm $(OUT)/sensor_rm_noasan $(OUT)/sensor_rm_p1 $(OUT)/sensor_rm_p1_noasan $(OUT)/pf_send $(OUT)/rt_client $(OUT)/pf_watchdog
	rm -f $(OUT)/sensor_rm_p1_guarded
	rm -f $(OUT)/logbuf_rm_noasan $(OUT)/logbuf_rm_p2_noasan $(OUT)/logbuf_rm_cov $(OUT)/logbuf_rm_p2_cov $(OUT)/logbuf_rm_p2_guarded
	rm -f $(OUT)/ring_rm_noasan $(OUT)/ring_rm_p3_noasan $(OUT)/ring_rm_cov $(OUT)/ring_rm_p3_cov $(OUT)/ring_rm_p3_guarded
	rm -f $(OUT)/sensor_rm_cov $(OUT)/sensor_rm_p1_cov $(OUT)/pf_agent $(OUT)/cov_read $(OUT)/cov_rt.o
