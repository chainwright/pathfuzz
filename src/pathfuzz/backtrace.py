"""Crash attribution: a core from the QNX `dumper` -> `ntox86_64-gdb` backtrace.

When a reproducer crashes the driver with `dumper` running, QNX writes a core.
This module replays the reproducer once with the driver under dumper, pulls the
core to the host, and runs the cross-gdb (in the build container) to extract the
top stack frames. The handler frame (e.g. our planted `do_config`) attributes
the crash to a specific source line.

Neutral reporting: for third-party / vendor code the frames stay in the private
report; only our own planted driver's frames appear in public text.
"""

from __future__ import annotations

import os
import re
import subprocess

GUEST_DIR = "/data/pf"
CORES = GUEST_DIR + "/cores"

# Keep frames that point at a real source file; drop the library noise but keep
# the crashing primitive (memcpy/memmove/strcpy...) as frame #0 context.
_FRAME = re.compile(r"^#(\d+)\s+(.*)")


def capture(target, driver: str, repro_name: str, driver_bin_host: str,
            out_dir: str, in_container: str, max_frames: int = 8,
            log=print, device_path: str = "/dev/null") -> list[str] | None:
    """Return a list of top backtrace frames for `repro_name` crashing `driver`,
    or None if no core/backtrace could be obtained."""
    core_guest = f"{CORES}/{driver}.core"
    # one clean crash under dumper
    target.run(
        f"cd {GUEST_DIR}; slay -f -Q {driver} dumper 2>/dev/null; mkdir -p {CORES}; "
        f"rm -f {CORES}/*.core; dumper -d {CORES} & sleep 1; "
        f"./{driver} {device_path} & sleep 1; "
        f"./{repro_name} {device_path} >/dev/null 2>&1; sleep 2; "
        f"slay -f -Q {driver} dumper 2>/dev/null; echo done",
        timeout=40)
    local_core = os.path.join(out_dir, f"{driver}.core")
    os.makedirs(out_dir, exist_ok=True)
    # pull the core via guest.sh get
    guest_sh = os.path.join(os.path.dirname(__file__), "..", "..", "build", "guest.sh")
    r = subprocess.run([guest_sh, "get", core_guest, out_dir + "/"],
                       capture_output=True, text=True)
    if r.returncode != 0 or not os.path.exists(local_core):
        log("backtrace: no core pulled")
        return None
    repo = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    rel_bin = os.path.relpath(driver_bin_host, repo)
    rel_core = os.path.relpath(local_core, repo)
    out = subprocess.run(
        [in_container,
         f'ntox86_64-gdb -q -batch -ex "set pagination off" -ex "bt" {rel_bin} {rel_core}'],
        capture_output=True, text=True).stdout
    frames, seen = [], set()
    for line in out.splitlines():
        m = _FRAME.match(line.strip())
        if m:
            n = m.group(1)
            if n in seen:            # gdb prints the stop frame, then bt repeats #0
                continue
            seen.add(n)
            frames.append("#" + n + " " + _tidy(m.group(2)))
            if len(frames) >= max_frames:
                break
    return frames or None


def _tidy(frame: str) -> str:
    """Shorten a gdb frame to 'func (...) at file:line', dropping the long SDP
    build path so the public report shows just our own file:line."""
    frame = re.sub(r"/builds/\S+/lib/c/", "libc/", frame)
    frame = re.sub(r"\s+at\s+(\S+):(\d+)", r" at \1:\2", frame)
    return frame.strip()
