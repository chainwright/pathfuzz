"""Reproducer minimiser.

A finding starts as whatever message the campaign happened to be sending when
the target faulted or hung. The minimiser shrinks that to the smallest single
message that still reproduces the same verdict, then emits a standalone `.c`
reproducer that builds with qcc and sends exactly that one message.

Strategy (delta-debugging style, verdict-preserving):
    1. Confirm the original case reproduces (run it in isolation on a fresh
       target instance).
    2. Shrink the payload region (halving, then byte trimming) while the verdict
       is unchanged.
    3. Reset each non-essential field to a benign value; keep a change only if
       the verdict survives.
    4. Emit `reproduce_<id>.c`: open the device, build the minimal message, send
       it once, report what happened. This is the artefact a judge or a vendor
       can run.

Truncation shrink (verdict-preserving binary search, each step on a fresh
target) and the standalone `.c` emitter are implemented and used by both the
go/no-go spike (spike.py) and the productized tool (runner.py). `replay` is
supplied by the caller (target.QemuTarget.single on a fresh driver); the
orchestration-level logic is unit-tested on a stub replay (tests/test_campaign.py).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from .campaign import Message, Verdict


# A replayer runs one message on a fresh target and returns the verdict.
Replayer = Callable[[Message], Verdict]


@dataclass
class Minimiser:
    replay: Replayer
    target_verdict: Verdict

    def _reproduces(self, msg: Message) -> bool:
        return self.replay(msg) == self.target_verdict

    def minimise(self, msg: Message, min_len: int = 0) -> tuple[Message, list[str]]:
        """Shrink `msg` to the shortest prefix that keeps the same verdict.

        Truncation from the end (halving, then single steps), each step replayed
        on a fresh target. Returns the shortest message and a log of the steps.
        Field-reset is unnecessary for generator output: a candidate already
        differs from a valid seed in exactly one field.
        """
        log: list[str] = []
        best = msg.raw
        lo = min_len
        # binary search for the shortest prefix length that still reproduces
        hi = len(best)
        while lo < hi:
            mid = (lo + hi) // 2
            cand = Message(msg.format_name, msg.dcmd, best[:mid], msg.mutation)
            ok = self._reproduces(cand)
            log.append(f"len {mid}: {'reproduces' if ok else 'does not reproduce'}")
            if ok:
                hi = mid
            else:
                lo = mid + 1
        out = Message(msg.format_name, msg.dcmd, best[:hi],
                      msg.mutation + f" (truncated {len(best)}->{hi} bytes)")
        return out, log

    def emit_reproducer_c(self, msg: Message, title: str = "") -> str:
        """Render a standalone qcc-buildable reproducer for one devctl message."""
        body = ", ".join(f"0x{b:02x}" for b in msg.raw) or "0"
        return f"""/*
 * Pathfuzz one-message reproducer{(': ' + title) if title else ''}
 * format: {msg.format_name}   mutation: {msg.mutation}
 * Sends exactly ONE devctl message ({len(msg.raw)} bytes) to the given path.
 * build: qcc -Vgcc_ntox86_64 -o repro repro.c      run: ./repro /dev/sensor
 * exit:  0 reply EOK, 10 error reply, 20 timeout, 30 server gone, 40 open failed
 */
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <unistd.h>
#include <devctl.h>
#include <sys/neutrino.h>

static unsigned char msg[] = {{ {body} }};
#define MSG_LEN {len(msg.raw)}u
#define DCMD    0x{(msg.dcmd or 0):08x}u

int main(int argc, char **argv) {{
    const char *path = argc > 1 ? argv[1] : "/dev/sensor";
    int fd = open(path, O_RDWR);
    if (fd < 0) {{ printf("{{\\"result\\":\\"open_failed\\",\\"errno\\":%d}}\\n", errno); return 40; }}
    uint64_t timeout = 500000000ull;
    TimerTimeout(CLOCK_MONOTONIC, _NTO_TIMEOUT_SEND | _NTO_TIMEOUT_REPLY, NULL, &timeout, NULL);
    int rc = devctl(fd, (int)DCMD, msg, MSG_LEN, NULL);
    const char *r = rc == EOK ? "ok" : rc == ETIMEDOUT ? "timeout" :
        (rc == ESRCH || rc == EBADF || rc == ENOTCONN || rc == EINTR || rc == EFAULT) ? "server_gone" : "error_reply";
    printf("{{\\"result\\":\\"%s\\",\\"errno\\":%d,\\"bytes\\":%u}}\\n", r, rc, MSG_LEN);
    return rc == EOK ? 0 : rc == ETIMEDOUT ? 20 : r[0] == 's' ? 30 : 10;
}}
"""
