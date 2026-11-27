"""Hang recovery: host side of the harness supervisor (`pf_watchdog`).

On the target, `drivers/common/pf_watchdog.c` supervises the driver under test
during the bystander measurements. It restarts a driver that exited, and it
sends the target's own valid probe as a heartbeat: when `max_miss` heartbeats in
a row get no correct reply within `deadline_ms`, it kills the driver and starts
it again. A heartbeat call that never returns counts too. That second rule is
not a corner case on QNX: once the driver has received a request, the client's
reply timeout does not free the client by itself (the kernel asks the server to
release it), so against a frozen driver the call simply stays blocked. The live
self-check (`build/watchdog_selfcheck.sh`) shows exactly that. Every step is logged with a CLOCK_MONOTONIC timestamp, the same clock
`rt_client` and `pf_send` use, so the host can place the recovery on the tick
timeline and measure it from the moment the message was sent.

Why our own supervisor: QNX's PLMS (present in this SDP) monitors a heartbeat
that the supervised process must send itself through `libplms`
(`fsp_plms_WatchdogHeartbeat`). A driver handed over as a binary does not do
that, so the harness probes from the outside instead. It is a test fixture that
stands in for a system health monitor; it is not one.

Event log (`# pf-wdog v1 ...` header, then `<mono_ns> <event> [k=v ...]`):

    spawn pid=N                 the driver was started
    up                          first correct heartbeat reply after a spawn
    miss n=K rc=E               a heartbeat failed (E = errno; 260 = timed out)
    hang_detected misses=K blocked=B   the driver is declared stuck: K failures in a
                                row, or (B=1) one heartbeat call that never returned
    kill pid=N                  SIGKILL sent by the watchdog
    exit pid=N status=S cause=watchdog|exit    the driver process is gone

`pf_trial.sh` prints the log on one line (`WDOG=`), events separated by `|`.
"""

from __future__ import annotations

from typing import Optional

TAG = "# pf-wdog v1"


def parse_events(text: str) -> dict:
    lines = [ln.strip() for ln in text.replace("|", "\n").splitlines() if ln.strip()]
    if not lines or not lines[0].startswith(TAG):
        raise ValueError("not a pf-wdog v1 log")
    cfg = dict(tok.split("=", 1) for tok in lines[0].split()[3:] if "=" in tok)
    for k in ("period_ms", "deadline_ms", "max_miss"):
        if k in cfg:
            cfg[k] = int(cfg[k])
    events = []
    for ln in lines[1:]:
        p = ln.split()
        if len(p) < 2 or not p[0].isdigit():
            raise ValueError(f"bad watchdog event line: {ln!r}")
        events.append({"t_ns": int(p[0]), "event": p[1],
                       "kv": dict(t.split("=", 1) for t in p[2:] if "=" in t)})
    return {"config": cfg, "events": events}


def _ms(a_ns: int, b_ns: int) -> float:
    return round((b_ns - a_ns) / 1e6, 3)


def recovery_summary(parsed: dict, event_ns: Optional[int]) -> dict:
    """What the supervisor did after the message (measured, from its own log).

    restarts: driver restarts at/after the message. cause: "watchdog" (killed
    after missed heartbeats) or "exit" (the process died by itself).
    detect_ms: message -> hang declared. restart_ms: driver gone (kill, or its
    own exit) -> answering heartbeats again. restore_ms: message -> answering
    again; None while it was still down at the end of the log.
    Restarts that happened before the message are counted separately: they are
    false alarms of the watchdog (or an unstable driver) and are never hidden."""
    ev = parsed.get("events", [])
    t_msg = event_ns if event_ns is not None else float("inf")
    spawns = [e for e in ev if e["event"] == "spawn"]
    first_spawn = spawns[0]["t_ns"] if spawns else None
    restarts = [e for e in spawns[1:] if e["t_ns"] >= t_msg]
    early = [e for e in spawns[1:] if e["t_ns"] < t_msg]
    after = [e for e in ev if e["t_ns"] >= t_msg]
    out = {"config": parsed.get("config", {}), "restarts": len(restarts),
           "restarts_before_message": len(early), "cause": None, "detect_ms": None,
           "restart_ms": None, "restore_ms": None, "misses_before_kill": None,
           "blocked_call": False,
           "miss_rc": sorted({int(e["kv"]["rc"]) for e in after
                              if e["event"] == "miss" and e["kv"].get("rc", "").isdigit()}),
           "exit_status": [int(e["kv"]["status"]) for e in after
                           if e["event"] == "exit" and e["kv"].get("cause") == "exit"],
           "restart_ns": [e["t_ns"] for e in restarts],
           "first_spawn_ns": first_spawn}
    killed = {e["kv"].get("pid") for e in ev if e["event"] == "kill"}
    out["stray_misses"] = sum(1 for e in ev if e["event"] == "miss") - sum(
        int(e["kv"].get("misses", 0)) for e in ev if e["event"] == "hang_detected")
    if not restarts or event_ns is None:
        return out
    gone = next((e for e in after if e["event"] in ("kill", "exit")), None)
    hang = next((e for e in after if e["event"] == "hang_detected"), None)
    exit_ev = next((e for e in after if e["event"] == "exit"), None)
    out["cause"] = "watchdog" if (hang and exit_ev and exit_ev["kv"].get("pid") in killed) \
        else "exit"
    if hang and out["cause"] == "watchdog":
        out["detect_ms"] = _ms(event_ns, hang["t_ns"])
        out["misses_before_kill"] = int(hang["kv"].get("misses", 0)) or None
        out["blocked_call"] = hang["kv"].get("blocked") == "1"
    up = next((e for e in after if e["event"] == "up" and e["t_ns"] >= restarts[0]["t_ns"]),
              None)
    if up:
        out["restore_ms"] = _ms(event_ns, up["t_ns"])
        if gone:
            out["restart_ms"] = _ms(gone["t_ns"], up["t_ns"])
    return out


def from_compact(line: str, event_ns: Optional[int]) -> Optional[dict]:
    """Summary from the `WDOG=` value of pf_trial.sh, or None when there is none."""
    if not line or not line.startswith(TAG):
        return None
    return recovery_summary(parse_events(line), event_ns)


def describe(summary: Optional[dict]) -> str:
    """One plain sentence for captions and reports."""
    if not summary or not summary.get("restarts"):
        return ""
    cfg = summary.get("config") or {}
    if summary.get("cause") == "watchdog" and summary.get("blocked_call"):
        s = ("A heartbeat call did not return (the driver neither replied nor released the "
             f"client); the watchdog declared the driver stuck {summary.get('detect_ms')} ms "
             "after the message, killed it and started it again")
    elif summary.get("cause") == "watchdog":
        s = (f"The watchdog saw {summary.get('misses_before_kill')} heartbeats in a row "
             f"fail (one every {cfg.get('period_ms')} ms, {cfg.get('deadline_ms')} ms to "
             f"reply), declared the driver stuck {summary.get('detect_ms')} ms after the "
             "message, killed it and started it again")
    else:
        s = "The driver process exited and the supervisor started it again"
    if summary.get("restore_ms") is not None:
        s += f"; it was answering {summary['restore_ms']} ms after the message."
    else:
        s += "; it was not answering again by the end of the run."
    return s
