"""Field-aware havoc mutation over a header-derived layout.

The one-field `campaign.Generator` is deterministic and explainable (every
candidate differs from a valid seed in exactly one field) and stays as the
default for the "explain every finding" mode. This module is the havoc engine
for the coverage-guided loop: it stacks several mutations per step, biased
towards the fields the extractor labelled (length/offset/count), so it reaches
states a single one-field change never will, while still packing through the
compiler-proved `Layout` so every message is a valid struct image on the wire.

Operators (all respect field byte widths; see `Layout.pack`):
  - set a length/offset/count field to a boundary / interesting value;
  - flip a bit inside a chosen field;
  - add or subtract a small delta to a field (wrapping at its width);
  - overwrite the payload region with a repeated or random byte run;
  - copy one field's bytes over another of the same width (splice).

Nothing here decides a finding: it only produces bytes; execution on the target
decides the verdict. Seeded `random.Random` so a run is reproducible.
"""

from __future__ import annotations

import random
from typing import Optional

from .campaign import Message
from .extractor import Role
from .layout import Layout

# Width-indexed "interesting" values (boundaries where length/offset handling
# tends to go wrong): extremes, powers of two, small positives.
_INTERESTING = {
    1: (0x00, 0x01, 0x7f, 0x80, 0xff),
    2: (0x0000, 0x0001, 0x7fff, 0x8000, 0xffff),
    4: (0x00000000, 0x00000001, 0x00010000, 0x7fffffff, 0x80000000, 0xffffffff),
    8: (0x0, 0x1, 0x7fffffffffffffff, 0x8000000000000000, 0xffffffffffffffff),
}
_PRIORITY = (Role.LENGTH, Role.OFFSET, Role.COUNT, Role.PAYLOAD,
             Role.RESERVED, Role.SUBTYPE, Role.SCALAR)


class Mutator:
    def __init__(self, layout: Layout, seed_values: dict,
                 rng: Optional[random.Random] = None,
                 max_stack: int = 6, dcmd: Optional[int] = None) -> None:
        self.layout = layout
        self.seed = dict(seed_values)
        self.rng = rng or random.Random(0)
        self.max_stack = max_stack
        self.dcmd = dcmd
        # fields worth hitting first, length/offset/count before the rest
        order = {r: i for i, r in enumerate(_PRIORITY)}
        self._fields = sorted(
            layout.fields, key=lambda fl: order.get(fl.field.role, 99))

    def _interesting(self, width: int) -> int:
        vals = _INTERESTING.get(width, _INTERESTING[4])
        return self.rng.choice(vals)

    def _mutate_values(self, values: dict) -> tuple[dict, str]:
        """Apply one operator to a working field-value dict; return (dict, note)."""
        fl = self.rng.choice(self._fields[: max(3, len(self._fields))]
                             if self.rng.random() < 0.7 else self._fields)
        name, width = fl.field.name, fl.elem_size
        if fl.field.is_array or fl.count > 1:
            # payload operator: a repeated or random byte run up to the region
            n = self.rng.randint(0, fl.size)
            if self.rng.random() < 0.5:
                run = bytes([self.rng.getrandbits(8)]) * n
            else:
                run = bytes(self.rng.getrandbits(8) for _ in range(n))
            values[name] = run
            return values, f"{name}(payload)=<{n}B>"
        cur = values.get(name, 0)
        if not isinstance(cur, int):
            cur = 0
        op = self.rng.random()
        if op < 0.5:
            v = self._interesting(width)
            note = f"{name}={v:#x}"
        elif op < 0.8:
            bit = self.rng.randrange(width * 8)
            v = cur ^ (1 << bit)
            note = f"{name}^=bit{bit}"
        else:
            delta = self.rng.choice((-16, -4, -1, 1, 4, 16))
            v = (cur + delta) & ((1 << (width * 8)) - 1)
            note = f"{name}{'+' if delta >= 0 else ''}{delta}"
        values[name] = v
        return values, note

    def mutate(self) -> Message:
        """One havoc step: 1..max_stack operators stacked on a copy of the seed."""
        values = dict(self.seed)
        n = self.rng.randint(1, self.max_stack)
        notes = []
        for _ in range(n):
            values, note = self._mutate_values(values)
            notes.append(note)
        raw = self.layout.pack(values)
        return Message(self.layout.fmt.name, self.dcmd, raw,
                       "havoc[" + ",".join(notes) + "]")
