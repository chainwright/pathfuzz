"""Campaign runner (skeleton).

Takes the message formats from `extractor`, generates candidate messages that
vary the fields the extractor flagged (lengths, offsets, counts, subtype,
reserved, payload size), sends each one to a target resource manager running in
the QNX 8.0 QEMU guest, and records an oracle verdict per message.

What counts as a finding (see docs/case_set_plan.md):
    - crash:   the target faults (ASan/UBSan report, or SIGSEGV/SIGBUS/abort)
    - hang:    the target stops answering and a healthy client's request to it
               blocks past a deadline
    - timeout: the send itself never returns / the reply never arrives in T

A verdict is decided by EXECUTION, never by any field label or model guess.
A finding is only a finding once it has a one-message reproducer (see minimiser).

Day 0 status: interfaces only. The generator strategy is defined; the target
transport (how a message is delivered to the guest and how the verdict is read
back) is wired after the 16.11 spike confirms the loop works on QEMU.
"""

from __future__ import annotations

from dataclasses import dataclass, field as dc_field
from enum import Enum
from typing import Iterable, Optional

from .extractor import MessageFormat, Role


class Verdict(str, Enum):
    OK = "ok"              # target replied within budget, no fault
    CRASH = "crash"        # fault / sanitizer report / abnormal exit
    HANG = "hang"          # target stopped answering; healthy client blocked
    TIMEOUT = "timeout"    # no reply within the time budget
    ERROR = "error"        # harness/transport error, not a target verdict


@dataclass
class Message:
    """One concrete message to deliver to the target."""
    format_name: str
    dcmd: Optional[int]           # the devctl command, if this is a devctl path
    raw: bytes                    # the exact bytes sent (the reproducer payload)
    mutation: str = ""            # human-readable note on what was varied


@dataclass
class CaseResult:
    message: Message
    verdict: Verdict
    detail: str = ""              # sanitizer summary, exit signal, blocked time
    # Real-time cost, filled by the cost meter during the run (see PLAN §26-27.11):
    missed_deadlines: Optional[int] = None   # of a 1 kHz healthy client
    max_block_ms: Optional[float] = None
    restart_ms: Optional[float] = None


@dataclass
class GeneratorConfig:
    """Which mutations to try, ordered by how often they expose length/offset
    mishandling in practice. Values are placeholders tuned after the spike."""
    length_values: tuple[int, ...] = (0, 1, 0x7FFFFFFF, 0xFFFFFFFF)
    offset_values: tuple[int, ...] = (0xFFFFFFFF, 0x80000000)
    count_values: tuple[int, ...] = (0, 0xFFFFFFFF)
    payload_sizes: tuple[int, ...] = (0, 1, 4096, 65536)
    flip_reserved: bool = True
    seed: int = 0


class Generator:
    """Turns message formats into candidate malformed messages.

    The extractor's role labels only *prioritise* which fields to vary first.
    Every candidate is still executed; nothing here decides a finding.
    """

    def __init__(self, config: Optional[GeneratorConfig] = None) -> None:
        self.config = config or GeneratorConfig()

    def candidates(self, fmt: MessageFormat) -> Iterable[Message]:
        """Yield candidate messages for one format.

        TODO (post-spike): pack real field layouts from `fmt` into bytes, apply
        the mutation table to LENGTH/OFFSET/COUNT/RESERVED/PAYLOAD fields, and
        emit the exact wire bytes. Needs the per-field byte widths from the SDP
        headers (qcc -E), which arrive once the toolchain is installed.
        """
        raise NotImplementedError(
            "candidates(): wired after the 16.11 QEMU spike; see PLAN.md 16-19.11"
        )

    def _targets(self, fmt: MessageFormat):
        """The fields worth varying first, in priority order."""
        priority = (Role.LENGTH, Role.OFFSET, Role.COUNT, Role.RESERVED,
                    Role.PAYLOAD, Role.SUBTYPE)
        return [f for role in priority for f in fmt.fields if f.role is role]


class Transport:
    """Delivers a message to the target in the guest and reads the verdict.

    Concrete transport (ssh to the guest, or a tiny control channel for the
    stock image that has no sshd, as the field's capture scripts do) is chosen
    after the spike. Kept abstract so the campaign logic is testable on a stub.
    """

    def send(self, msg: Message) -> CaseResult:  # pragma: no cover - skeleton
        raise NotImplementedError


@dataclass
class Campaign:
    formats: list[MessageFormat]
    generator: Generator = dc_field(default_factory=Generator)
    results: list[CaseResult] = dc_field(default_factory=list)

    def run(self, transport: Transport) -> list[CaseResult]:  # pragma: no cover
        raise NotImplementedError(
            "run(): executes candidates on the QEMU target; wired post-spike"
        )

    def findings(self) -> list[CaseResult]:
        bad = (Verdict.CRASH, Verdict.HANG, Verdict.TIMEOUT)
        return [r for r in self.results if r.verdict in bad]
