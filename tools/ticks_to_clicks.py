#!/usr/bin/env python3
"""Turn one tick log of our 1 kHz client into a click track: the sound of the film's charts.

A tick log is what drivers/common/rt_client.c writes for every period (format
"pf-ticks v1", parsed for the charts by src/pathfuzz/timeline.py):

    # pf-ticks v1 lane=<name> path=<path> period_us=.. deadline_us=.. ticks=N start_ns=T
    <tick> <issue_time_us since start> <o|l|f> <latency_us> <wake_late_us>

The rule, one cue per tick, nothing invented:

    o  answered inside the deadline   -> one click ("click")
    l  answered, but late             -> one lower click ("late")
    f  failed / no reply in time      -> nothing (the silence is the missed deadline)

A cue's time is the tick's issue time, slowed down (the film draws and plays its
charts 10 times slower than they ran, so 1 kHz becomes 100 clicks a second).

    python3 tools/ticks_to_clicks.py live/accept_20261203-090635Z__sensor_rm_patch_3/timeline/ticks_valid_A.log \\
        --from-ms 900 --to-ms 1300 --csv cues.csv --wav clicks.wav

prints the counts and writes the cue list (CSV: time_s, tick, code, cue) and,
with --wav, a 48 kHz mono WAV of short sine clicks (2.6 kHz on time, 1.3 kHz
late). Standard library only. The film's mix takes its cue times from cues()
in this file and lays them under the voice.
"""
from __future__ import annotations

import argparse
import csv
import math
import struct
import sys
import wave

CUE = {"o": "click", "l": "late"}          # "f": no cue


def read_ticks(path):
    """-> (header dict, [(tick, issue_us, code, latency_us), ...])"""
    with open(path, encoding="ascii") as fh:
        lines = fh.read().splitlines()
    if not lines or not lines[0].startswith("# pf-ticks v1"):
        raise ValueError(f"{path}: not a pf-ticks v1 log")
    head = dict(t.split("=", 1) for t in lines[0].split()[3:] if "=" in t)
    ticks = []
    for n, line in enumerate(lines[1:], 2):
        parts = line.split()
        if len(parts) != 5 or parts[2] not in ("o", "l", "f"):
            raise ValueError(f"{path}:{n}: bad tick line {line!r}")
        ticks.append((int(parts[0]), int(parts[1]), parts[2], int(parts[3])))
    return head, ticks


def cues(ticks, from_ms=None, to_ms=None, slow=10.0, start_s=0.0):
    """One cue per answered tick whose issue time is in (from_ms, to_ms]; none for a failed one.
    -> [(time_s, tick, code, cue)], time_s = start_s + (issue_ms - from_ms) * slow / 1000."""
    lo = ticks[0][1] / 1000.0 - 1 if from_ms is None else from_ms
    hi = math.inf if to_ms is None else to_ms
    out = []
    for tick, issue_us, code, _lat in ticks:
        ms = issue_us / 1000.0
        if not (lo < ms <= hi) or code not in CUE:
            continue
        out.append((round(start_s + (ms - lo) * slow / 1000.0, 4), tick, code, CUE[code]))
    return sorted(out)                     # issue times of charged periods can run ahead of the tick order


def write_wav(path, cue_list, sr=48000, tail_s=0.2):
    end = (cue_list[-1][0] if cue_list else 0.0) + tail_s
    buf = [0.0] * int(end * sr + 1)
    for t, _tick, code, _cue in cue_list:
        f = 2600.0 if code == "o" else 1300.0
        i0 = int(t * sr)
        for j in range(int(0.004 * sr)):
            if i0 + j < len(buf):
                buf[i0 + j] += 0.5 * math.sin(2 * math.pi * f * j / sr) * math.exp(-j / (0.0012 * sr))
    with wave.open(path, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes(b"".join(struct.pack("<h", int(max(-1.0, min(1.0, v)) * 32767)) for v in buf))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("log", help="a pf-ticks v1 log (e.g. <pack>/timeline/ticks_valid_A.log)")
    ap.add_argument("--from-ms", type=float, help="window start, issue time in ms (default: the first tick)")
    ap.add_argument("--to-ms", type=float, help="window end, issue time in ms (default: the last tick)")
    ap.add_argument("--slow", type=float, default=10.0, help="slow-down factor (default 10, as in the film)")
    ap.add_argument("--csv", help="write the cue list here")
    ap.add_argument("--wav", help="write a click track here (48 kHz mono)")
    a = ap.parse_args(argv)
    head, ticks = read_ticks(a.log)
    cl = cues(ticks, a.from_ms, a.to_ms, a.slow)
    lo = a.from_ms if a.from_ms is not None else ticks[0][1] / 1000.0 - 1
    hi = a.to_ms if a.to_ms is not None else math.inf
    win = [t for t in ticks if lo < t[1] / 1000.0 <= hi]
    n = {c: sum(1 for t in win if t[2] == c) for c in "olf"}
    print(f"{a.log}: lane {head.get('lane', '?')}, {len(win)} ticks in the window: "
          f"{n['o']} on time -> {n['o']} clicks, {n['l']} late -> {n['l']} low clicks, {n['f']} failed -> silence; "
          f"{len(cl)} cues over {cl[-1][0] if cl else 0:.2f} s at {a.slow:g}x slower")
    if a.csv:
        with open(a.csv, "w", newline="") as fh:
            w = csv.writer(fh); w.writerow(["time_s", "tick", "code", "cue"]); w.writerows(cl)
    if a.wav:
        write_wav(a.wav, cl)
    return 0


if __name__ == "__main__":
    sys.exit(main())
