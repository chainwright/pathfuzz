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

    def emit_reproducer_c(self, msg: Message, title: str = "",
                          device_path: str = "/dev/null", probe=None) -> str:
        """Standalone reproducer for one devctl message (see emit_reproducer_c)."""
        from .sequence import Op
        return emit_reproducer_c([Op("D", 0, dcmd=msg.dcmd or 0, data=msg.raw)],
                                 device_path=device_path, probe=probe, title=title,
                                 note=f"format: {msg.format_name}   mutation: {msg.mutation}")


def minimise_sequence(reproduces: Callable, seq):
    """Shrink an op sequence while `reproduces(sequence)` stays true: drop ops
    one at a time until none can go, then cut the payload of each remaining
    devctl / write from the end (halving, then single bytes). Every trial is an
    execution on a fresh driver; nothing is decided by inspection."""
    from .sequence import Op, Sequence
    ops = [Op(**vars(o)) for o in seq.ops]
    changed = True
    while changed and len(ops) > 1:
        changed = False
        for i in range(len(ops)):
            cand = ops[:i] + ops[i + 1:]
            if cand and reproduces(Sequence(cand)):
                ops, changed = cand, True
                break
    for i, o in enumerate(ops):
        if o.kind not in ("D", "W") or not o.data:
            continue
        lo, hi = 0, len(o.data)
        while lo < hi:
            mid = (lo + hi) // 2
            cand = [Op(**vars(x)) for x in ops]
            cand[i].data = o.data[:mid]
            if reproduces(Sequence(cand)):
                hi = mid
            else:
                lo = mid + 1
        ops[i].data = o.data[:hi]
    return Sequence(ops)


def _c_bytes(data: bytes) -> str:
    return ", ".join(f"0x{b:02x}" for b in data) or "0"


def emit_reproducer_c(ops, device_path: str, probe=None, title: str = "", note: str = "") -> str:
    """A standalone C file that builds with qcc and runs without this tool.

    It sends the recorded requests (`ops`: one message, or the few a finding
    needs) to the device path of the target, from a child process so that a
    driver that never answers cannot hold the program. Then, when the target
    has a valid probe request, it sends that one from a fresh connection and
    says whether the driver still answers: the file shows the outcome on its
    own, without a second tool."""
    kind, phex = probe if probe else ("", "-")
    if isinstance(kind, int):
        kind = f"{kind:08x}"
    pdata = b"" if phex in ("-", "") else bytes.fromhex(phex)
    if not kind:
        pk, pd, pn = "0", "0", "0"
    elif kind[0] == "w":
        pk, pd, pn = "'W'", "0", "0"
    elif kind[0] == "r":
        pk, pd, pn = "'R'", "0", str(int(kind[1:] or 0))
    else:
        pk, pd, pn = "'D'", f"0x{int(kind, 16):08x}u", "0"
    arrays, rows = [], []
    for i, o in enumerate(ops):
        arrays.append(f"static const unsigned char d{i}[] = {{ {_c_bytes(o.data)} }};")
        rows.append(f"    {{ '{o.kind}', {o.slot}, 0x{(o.dcmd or 0):08x}u, {o.offset}u, {o.nbytes}u, "
                    f"d{i}, {len(o.data)}u, \"{o.path}\" }},")
    total = sum(len(o.data) for o in ops)
    what = (f"ONE devctl message ({total} bytes)" if len(ops) == 1 and ops[0].kind == "D"
            else f"{len(ops)} request(s), {total} payload bytes")
    return ("""/*
 * Pathfuzz reproducer""" + (": " + title if title else "") + """
 * """ + (note + "\n * " if note else "") + """Sends exactly """ + what + """ to the given path, then one valid
 * request from a fresh connection to see whether the driver still answers.
 * build: qcc -Vgcc_ntox86_64 -o repro repro.c      run: ./repro [path]   (default """ + device_path + """)
 * exit:  0 reply EOK, 10 error reply, 20 timeout or never answered, 30 server gone,
 *        40 open failed; 50 the request was answered but the valid request after
 *        it was NOT answered; 51 the valid request after it failed
 * Every request is made by a child process: on QNX a client whose request was
 * received and not answered stays blocked whatever its timeout says, and this
 * program must still be able to report that and exit.
 */
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include <devctl.h>
#include <sys/mman.h>
#include <sys/neutrino.h>
#include <sys/wait.h>

struct step { char kind; int slot; unsigned dcmd, off, nbytes; const unsigned char *data;
              unsigned len; const char *path; };
""" + "\n".join(arrays) + """
static const struct step steps[] = {
""" + "\n".join(rows) + """
};
#define NSTEPS (sizeof(steps) / sizeof(steps[0]))
#define PAYLOAD_BYTES """ + str(total) + """u
#define PROBE_KIND """ + pk + """
#define PROBE_DCMD """ + pd + """
#define PROBE_READ """ + pn + """u
static const unsigned char probe[] = { """ + _c_bytes(pdata) + """ };
#define PROBE_LEN """ + str(len(pdata)) + """u
#define TIMEOUT_NS 500000000ull
#define SLOTS 4

struct shared { volatile int state, rc, open_errno; volatile uint64_t t0; };
static struct shared *sh;

static uint64_t now_ns(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000000000ull + ts.tv_nsec;
}

static void arm(void) {
    uint64_t t = TIMEOUT_NS;
    TimerTimeout(CLOCK_MONOTONIC, _NTO_TIMEOUT_SEND | _NTO_TIMEOUT_REPLY, NULL, &t, NULL);
}

static int request(int fd, char kind, unsigned dcmd, unsigned off, unsigned nbytes,
                   const unsigned char *data, unsigned len) {
    static unsigned char buf[65536];
    if (len > sizeof(buf)) len = sizeof(buf);
    if (nbytes > sizeof(buf)) nbytes = sizeof(buf);
    memcpy(buf, data, len);
    if (kind == 'D') { arm(); return devctl(fd, (int)dcmd, buf, len, NULL); }
    arm();
    lseek(fd, off, SEEK_SET);
    arm();
    if (kind == 'W') return write(fd, buf, len) < 0 ? errno : EOK;
    return read(fd, buf, nbytes) < 0 ? errno : EOK;
}

/* child: the recorded requests, in order; the result is that of the last one */
static void run_steps(const char *path) {
    int fd[SLOTS], rc = EOK;
    for (int i = 0; i < SLOTS; i++) fd[i] = -1;
    for (unsigned i = 0; i < NSTEPS; i++) {
        const struct step *s = &steps[i];
        int k = s->slot >= 0 && s->slot < SLOTS ? s->slot : 0;
        if (s->kind == 'C') { if (fd[k] >= 0) { arm(); close(fd[k]); fd[k] = -1; } continue; }
        if (fd[k] < 0 || s->kind == 'O') {
            if (fd[k] >= 0) { arm(); close(fd[k]); }
            arm();
            fd[k] = open(path, O_RDWR);
            if (fd[k] < 0) { sh->open_errno = errno; sh->state = 1; _exit(0); }
            if (s->kind == 'O') continue;
        }
        if (i == NSTEPS - 1) { sh->t0 = now_ns(); sh->state = 2; }
        rc = request(fd[k], s->kind, s->dcmd, s->off, s->nbytes, s->data, s->len);
    }
    sh->rc = rc;
    sh->state = 3;
    _exit(0);            /* no close(): a close on a stuck driver would block as well */
}

/* child: one valid request on a fresh connection */
static void run_probe(const char *path) {
    arm();
    int fd = open(path, O_RDWR);
    if (fd < 0) { sh->open_errno = errno; sh->state = 1; _exit(0); }
    sh->state = 2;
    sh->rc = request(fd, PROBE_KIND, PROBE_DCMD, 0, PROBE_READ, probe, PROBE_LEN);
    sh->state = 3;
    _exit(0);
}

/* parent: wait for the child, but never longer than `budget_ns` */
static void bounded(void (*fn)(const char *), const char *path, uint64_t budget_ns) {
    memset(sh, 0, sizeof(*sh));
    pid_t child = fork();
    if (child == 0) fn(path);
    uint64_t until = now_ns() + budget_ns;
    while (sh->state != 1 && sh->state != 3 && now_ns() < until) {
        struct timespec ts = { 0, 5000000L };
        nanosleep(&ts, NULL);
    }
    if (child > 0) { kill(child, SIGKILL); waitpid(child, NULL, WNOHANG); }
}

static int gone(int rc) {
    return rc == ESRCH || rc == EBADF || rc == ENOTCONN || rc == EINTR || rc == EFAULT;
}

int main(int argc, char **argv) {
    const char *path = argc > 1 ? argv[1] : \"""" + device_path + """\";
    sh = mmap(NULL, sizeof(*sh), PROT_READ | PROT_WRITE, MAP_SHARED | MAP_ANON, -1, 0);
    if (sh == MAP_FAILED) { perror("mmap"); return 2; }

    bounded(run_steps, path, NSTEPS * (2 * TIMEOUT_NS + 100000000ull) + 150000000ull);
    int state = sh->state, rc = sh->rc, oerr = sh->open_errno;
    uint64_t t0 = sh->t0 ? sh->t0 : now_ns();
    const char *r; int code;
    if (state == 1)      { r = "open_failed"; code = 40; rc = oerr; }
    else if (state != 3) { r = "timeout"; code = 20; rc = ETIMEDOUT; }
    else if (rc == EOK)  { r = "ok"; code = 0; }
    else if (rc == ETIMEDOUT) { r = "timeout"; code = 20; }
    else if (gone(rc))   { r = "server_gone"; code = 30; }
    else                 { r = "error_reply"; code = 10; }
    int blocked = state != 1 && state != 3;

    const char *after = "not_checked";
    if (PROBE_KIND && code != 40) {
        struct timespec ts = { 0, 300000000L };      /* let a deferred fault show */
        nanosleep(&ts, NULL);
        bounded(run_probe, path, 2 * TIMEOUT_NS + 200000000ull);
        if (sh->state == 1) after = "gone";
        else if (sh->state != 3 || sh->rc == ETIMEDOUT) after = "not_answered";
        else if (sh->rc == EOK) after = "answered";
        else if (gone(sh->rc)) after = "gone";
        else after = "error_reply";
    }
    printf("{\\"result\\":\\"%s\\",\\"errno\\":%d,\\"bytes\\":%u,\\"t0_ns\\":%llu,\\"blocked\\":%s,"
           "\\"after\\":\\"%s\\"}\\n", r, rc, PAYLOAD_BYTES, (unsigned long long)t0,
           blocked ? "true" : "false", after);
    fprintf(stderr, "request: %s (errno %d)%s\\nvalid request afterwards: %s\\n", r, rc,
            blocked ? ", never answered" : "", after);
    if (code == 0 || code == 10) {
        if (!strcmp(after, "not_answered")) return 50;
        if (!strcmp(after, "gone") || !strcmp(after, "error_reply")) return 51;
    }
    return code;
}
""")
