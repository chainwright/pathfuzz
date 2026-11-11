"""Reproducer minimiser (skeleton).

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

Day 0 status: interface + the verdict-preserving shrink loop shape. The actual
"run one message on a fresh target" step depends on the transport from
`campaign` and is wired after the spike.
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

    def minimise(self, msg: Message) -> Message:  # pragma: no cover - skeleton
        """Shrink `msg` to the smallest message with the same verdict.

        TODO (post-spike): implement the halving + byte-trim loop over `raw`,
        then the field-reset pass. Each step calls `_reproduces` on a fresh
        target. Guarded so an unstable (flaky) case is reported, not silently
        shrunk to something unrelated.
        """
        raise NotImplementedError(
            "minimise(): wired after the spike; needs campaign.Transport"
        )

    def emit_reproducer_c(self, msg: Message) -> str:  # pragma: no cover
        """Render a standalone qcc-buildable reproducer for one message.

        TODO (post-spike): template the open()/devctl()/MsgSend() call with the
        exact bytes of `msg.raw`. Kept out of day-0 scope because the exact call
        shape depends on whether the path is devctl or io_*.
        """
        raise NotImplementedError
