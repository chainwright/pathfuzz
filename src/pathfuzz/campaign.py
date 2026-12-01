"""Campaign runner.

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

Layering:
    - `Generator`  turns one header-derived format + a valid seed into one-field
      mutations (pure host maths; no SDK; unit-tested in tests/test_layout.py).
    - `Transport`  delivers one message to one driver instance and returns a
      verdict. It is abstract so the campaign is testable on a stub; the live
      QNX/QEMU transport is `target.QemuTransport`.
    - `Campaign`   drives the generator over every format, runs the valid seeds
      (the negative control) and every candidate through a transport for each
      target driver, and returns a `TargetRun` per driver. It decides nothing by
      field label; a `TargetRun` only counts verdicts that execution produced.

`runner.Runner` wires `Campaign` to the live target, minimises each finding to a
one-message reproducer (`minimiser`), measures its real-time cost (`target`),
and writes the report (`report`). This one-field campaign builds devctl
messages only. The coverage-guided runner (`cov_runner`) also sends io_write
and io_read, as op sequences (`sequence`); header formats shape its devctl
messages, not its writes.
"""

from __future__ import annotations

from dataclasses import dataclass, field as dc_field
from enum import Enum
from typing import TYPE_CHECKING, Iterable, Iterator, Optional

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
            if fl.role in by_role and (fld.field.is_array or fld.count > 1):
                # A length/offset/count boundary is a scalar integer, and an
                # array field cannot carry one: layout.pack turns an int into
                # zero bytes, so the candidate comes out byte-identical to the
                # seed (a no-op). The name heuristic can label an array field
                # a length -- e.g. a member literally named `bytes`. Skip the
                # scalar-boundary mutation here; the field-aware mutator still
                # exercises the array. (judging r3 SUMMARY §4 and §6 P1-8.)
                continue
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


BAD_VERDICTS = (Verdict.CRASH, Verdict.HANG, Verdict.TIMEOUT)


class Transport:
    """Delivers one message to one driver instance and reads the verdict.

    Abstract on purpose: the campaign orchestration is testable on a stub
    (tests/test_campaign.py), while the live QNX 8.0 / QEMU transport
    (`target.QemuTransport`) starts a fresh driver per message over ssh.

    `run_message` MUST deliver `msg` to a *fresh* instance of `driver` and
    return a `CaseResult` whose verdict was decided by execution (the target
    exited / stopped answering / replied), never by a field label.
    """

    def run_message(self, driver: str, msg: Message) -> CaseResult:  # pragma: no cover
        raise NotImplementedError


@dataclass
class SeedSpec:
    """A valid message (the negative-control seed) for one format."""
    format_name: str
    dcmd: Optional[int]
    values: dict  # field name -> int, or bytes for array fields


@dataclass
class TargetRun:
    """Everything one target driver produced in a campaign pass."""
    driver: str
    seed_results: list[CaseResult] = dc_field(default_factory=list)
    case_results: list[CaseResult] = dc_field(default_factory=list)

    @property
    def seeds_ok(self) -> bool:
        """Negative control #2: every valid seed must reply OK."""
        return bool(self.seed_results) and all(
            r.verdict is Verdict.OK for r in self.seed_results)

    @property
    def crashes(self) -> int:
        return sum(r.verdict is Verdict.CRASH for r in self.case_results)

    @property
    def hangs(self) -> int:
        return sum(r.verdict is Verdict.HANG for r in self.case_results)

    @property
    def timeouts(self) -> int:
        return sum(r.verdict is Verdict.TIMEOUT for r in self.case_results)

    @property
    def harness_errors(self) -> int:
        return sum(r.verdict is Verdict.ERROR for r in self.case_results)

    @property
    def findings(self) -> int:
        return self.crashes + self.hangs + self.timeouts

    def finding_indices(self) -> list[int]:
        return [i for i, r in enumerate(self.case_results)
                if r.verdict in BAD_VERDICTS]


@dataclass
class Campaign:
    """Host-side campaign: header-derived formats + valid seeds -> candidates
    -> execution verdicts per target, through a `Transport`.

    `layouts` maps a format name to its byte `Layout` (layout.compute_layout);
    `seeds` maps a format name to a `SeedSpec`. The generator (and config)
    control which one-field mutations are tried first.
    """
    layouts: dict
    seeds: dict          # format name -> SeedSpec
    generator: Generator = dc_field(default_factory=Generator)

    def seed_messages(self) -> list[Message]:
        """One valid message per format (negative control #2)."""
        out = []
        for name, spec in self.seeds.items():
            out.append(Message(name, spec.dcmd,
                               self.layouts[name].pack(spec.values), "seed (valid)"))
        return out

    def candidates(self) -> Iterator[Message]:
        """Every one-field mutation of every seed, in generator order."""
        for name, spec in self.seeds.items():
            yield from self.generator.candidates(
                self.layouts[name], spec.values, spec.dcmd)

    def run_target(self, transport: Transport, driver: str) -> TargetRun:
        """Run the valid seeds then every candidate against one target driver.

        Each message goes to a fresh instance (the transport's contract). The
        result counts only verdicts that execution produced.
        """
        run = TargetRun(driver=driver)
        for m in self.seed_messages():
            run.seed_results.append(transport.run_message(driver, m))
        for m in self.candidates():
            run.case_results.append(transport.run_message(driver, m))
        return run
