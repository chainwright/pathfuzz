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

Status (spike, 11.11): the generator emits one-field mutations of a valid seed
using the header-derived layout (layout.py). The transport for the QNX QEMU
guest lives in target.py; the spike loop in spike.py. Only the devctl path is
wired so far; io_write/io_read builders come next (PLAN 16-19.11).
"""

from __future__ import annotations

from dataclasses import dataclass, field as dc_field
from enum import Enum
from typing import TYPE_CHECKING, Iterable, Optional

from .extractor import MessageFormat, Role

if TYPE_CHECKING:  # pragma: no cover
    from .layout import Layout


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
    length_values: tuple[int, ...] = (0xFFFFFFFF, 0x7FFFFFFF, 0x10000, 0, 1)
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

    def candidates(self, layout: "Layout", seed: dict,
                   dcmd: Optional[int] = None) -> Iterable[Message]:
        """Yield malformed-but-well-formed messages for one format.

        "Well-formed": every message is exactly the struct size, packed with
        the header-derived layout, and starts from a valid `seed` (field values
        of one message the driver accepts). "Malformed": exactly ONE field,
        chosen by its role label (length/offset/count first), is set to a
        boundary value. So every candidate is already a one-field change from a
        known-good message, which keeps reproducers small and attributable.
        """
        c = self.config
        by_role = {
            Role.LENGTH: c.length_values,
            Role.OFFSET: c.offset_values,
            Role.COUNT: c.count_values,
        }
        for fl in self._targets(layout.fmt):
            fld = layout.field(fl.name)
            if fl.role in by_role:
                vals = list(by_role[fl.role])
                # boundary values derived from the governed region's size
                if fl.describes_index is not None:
                    gov = layout.fields[fl.describes_index]
                    vals = [gov.size + 1, gov.size * 2, gov.size] + vals
                seen: set[int] = set()
                for v in vals:
                    v &= fld.max_value
                    if v in seen or v == seed.get(fl.name):
                        continue
                    seen.add(v)
                    vals_msg = dict(seed, **{fl.name: v})
                    yield Message(layout.fmt.name, dcmd, layout.pack(vals_msg),
                                  mutation=f"{fl.name}({fl.role.value})={v:#x}")
            elif fl.role is Role.RESERVED and c.flip_reserved:
                for v in (1, fld.max_value):
                    yield Message(layout.fmt.name, dcmd,
                                  layout.pack(dict(seed, **{fl.name: v})),
                                  mutation=f"{fl.name}({fl.role.value})={v:#x}")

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
