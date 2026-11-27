"""Stateful multi-connection message sequences.

A single malformed message is one thing; many resource-manager defects only
appear across a *sequence* of operations over one or more open connections —
configure then read, write at an offset then read it back, open twice and
interleave, close mid-exchange. This module models such a sequence as an ordered
list of operations over a small set of connection slots, in a compact
line-oriented wire form the target agent executes verbatim.

Op wire form (one per line; a sequence ends at EOF or a line "."):

    O <slot> <path>              open <path> into connection <slot>
    C <slot>                     close connection <slot>
    D <slot> <dcmd-hex> <hex>    devctl <dcmd> with payload <hex> on <slot>
    W <slot> <offset> <hex>      io_write <hex> at byte <offset> on <slot>
    R <slot> <nbytes> <offset>   io_read <nbytes> at byte <offset> on <slot>

The agent reports a verdict for the whole sequence (crash / hang / ok) and the
new edges it reached. Mutation (for the coverage-guided loop) edits the op list
— insert / delete / duplicate / swap an op, or mutate the bytes inside a D/W op
— so coverage feedback can grow an interesting interaction, not just one message.
Nothing here decides a verdict; it only builds the program the target runs.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Optional


@dataclass
class Op:
    kind: str                       # "O" | "C" | "D" | "W" | "R"
    slot: int = 0
    path: str = ""                  # O
    dcmd: Optional[int] = None      # D
    offset: int = 0                 # W, R
    nbytes: int = 0                 # R
    data: bytes = b""               # D, W

    def to_line(self) -> str:
        if self.kind == "O":
            return f"O {self.slot} {self.path}"
        if self.kind == "C":
            return f"C {self.slot}"
        if self.kind == "D":
            return f"D {self.slot} {(self.dcmd or 0):08x} {self.data.hex() or '-'}"
        if self.kind == "W":
            return f"W {self.slot} {self.offset} {self.data.hex() or '-'}"
        if self.kind == "R":
            return f"R {self.slot} {self.nbytes} {self.offset}"
        raise ValueError(self.kind)

    @property
    def size(self) -> int:
        return len(self.data)


@dataclass
class Sequence:
    ops: list[Op]

    def to_wire(self) -> str:
        return "".join(op.to_line() + "\n" for op in self.ops) + ".\n"

    @property
    def size(self) -> int:
        """Total mutable payload bytes (used for favoured selection / minimise)."""
        return sum(op.size for op in self.ops)

    def copy(self) -> "Sequence":
        return Sequence([Op(**vars(op)) for op in self.ops])


def parse_wire(text: str) -> Sequence:
    """Inverse of `Sequence.to_wire` (used by tests and replay)."""
    ops: list[Op] = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line == ".":
            if line == ".":
                break
            continue
        parts = line.split()
        k = parts[0]
        if k == "O":
            ops.append(Op("O", int(parts[1]), path=parts[2]))
        elif k == "C":
            ops.append(Op("C", int(parts[1])))
        elif k == "D":
            data = b"" if parts[3] == "-" else bytes.fromhex(parts[3])
            ops.append(Op("D", int(parts[1]), dcmd=int(parts[2], 16), data=data))
        elif k == "W":
            data = b"" if parts[3] == "-" else bytes.fromhex(parts[3])
            ops.append(Op("W", int(parts[1]), offset=int(parts[2]), data=data))
        elif k == "R":
            ops.append(Op("R", int(parts[1]), nbytes=int(parts[2]), offset=int(parts[3])))
        else:
            raise ValueError(f"bad op {k!r}")
    return Sequence(ops)


class SequenceMutator:
    """Edits a sequence's op list for the coverage-guided loop."""

    def __init__(self, rng: Optional[random.Random] = None, max_slots: int = 4,
                 allow_write: bool = True) -> None:
        self.rng = rng or random.Random(0)
        self.max_slots = max_slots
        # False for a read_only target: no io_write is generated, and the
        # payload of an existing one is never the thing that is mutated
        self.allow_write = allow_write

    def _mutate_bytes(self, data: bytes) -> bytes:
        if not data:
            return bytes(self.rng.getrandbits(8) for _ in range(self.rng.randint(1, 8)))
        b = bytearray(data)
        i = self.rng.randrange(len(b))
        b[i] ^= 1 << self.rng.randrange(8)
        return bytes(b)

    def mutate(self, seq: Sequence) -> Sequence:
        """Return a new sequence with one structural or byte-level edit."""
        s = seq.copy()
        ops = s.ops
        choice = self.rng.random()
        if ops and choice < 0.3:                      # duplicate an op
            i = self.rng.randrange(len(ops))
            ops.insert(i, Op(**vars(ops[i])))
        elif ops and choice < 0.5:                    # delete an op
            del ops[self.rng.randrange(len(ops))]
        elif ops and choice < 0.65 and len(ops) > 1:  # swap two ops
            i, j = self.rng.sample(range(len(ops)), 2)
            ops[i], ops[j] = ops[j], ops[i]
        elif ops and choice < 0.9:                    # mutate a D/W payload
            dw = [o for o in ops if o.kind in (("D", "W") if self.allow_write else ("D",))]
            if dw:
                o = self.rng.choice(dw)
                o.data = self._mutate_bytes(o.data)
            else:
                ops.append(self._random_op())
        else:                                         # insert a new op
            ops.insert(self.rng.randrange(len(ops) + 1), self._random_op())
        return s

    def _random_op(self) -> Op:
        slot = self.rng.randrange(self.max_slots)
        k = self.rng.choice(("R", "W", "C") if self.allow_write else ("R", "C"))
        if k == "R":
            return Op("R", slot, nbytes=self.rng.choice((0, 4, 64, 65536)),
                      offset=self.rng.choice((0, 1, 0xffffffff)))
        if k == "W":
            return Op("W", slot, offset=self.rng.choice((0, 1, 0xffffffff)),
                      data=bytes(self.rng.getrandbits(8) for _ in range(self.rng.randint(0, 8))))
        return Op("C", slot)
