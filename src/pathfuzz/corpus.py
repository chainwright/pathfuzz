"""Corpus with favoured selection for the coverage-guided loop.

An input earns a place in the corpus only if executing it reached at least one
new edge bucket (coverage feedback decides membership). Among the corpus, the
loop spends more of its budget on *favoured* entries: the ones on the Pareto
front of "reached the most new edges, for the fewest bytes, in the least time".
That is a small, auditable stand-in for AFL's favoured/rare-edge heuristic — we
do not have per-edge ids on the host (see `coverage.py`), so we favour by the
(new_edges, size, exec_ms) trade-off instead of by which specific edges are rare.

Selection is least-recently-used within the favoured set, so every favoured
entry is mutated before any is revisited; non-favoured entries are still reached
occasionally so nothing is starved.
"""

from __future__ import annotations

from dataclasses import dataclass, field as dc_field
from typing import Generic, Optional, TypeVar

T = TypeVar("T")


@dataclass
class CorpusEntry(Generic[T]):
    data: T                 # the input (a Message or a Sequence)
    new_edges: int          # edges this input introduced when first seen
    size: int               # bytes (smaller is cheaper to replay/minimise)
    exec_ms: float = 0.0
    hits: int = 0           # times selected for mutation
    favoured: bool = False


class Corpus(Generic[T]):
    def __init__(self, favoured_ratio: int = 5) -> None:
        self.entries: list[CorpusEntry[T]] = []
        # 1 in `favoured_ratio` selections may fall to a non-favoured entry.
        self.favoured_ratio = favoured_ratio
        self._tick = 0

    def __len__(self) -> int:
        return len(self.entries)

    def add(self, data: T, new_edges: int, size: int,
            exec_ms: float = 0.0) -> Optional[CorpusEntry[T]]:
        """Add `data` iff it reached new edges. Returns the entry, or None."""
        if new_edges <= 0:
            return None
        e = CorpusEntry(data=data, new_edges=new_edges, size=size, exec_ms=exec_ms)
        self.entries.append(e)
        self._recompute_favoured()
        return e

    def _recompute_favoured(self) -> None:
        """Favour the Pareto front: an entry is favoured unless another entry
        reaches at least as many new edges while being no larger and no slower
        (and strictly better on one axis)."""
        for e in self.entries:
            e.favoured = True
        for e in self.entries:
            for o in self.entries:
                if o is e:
                    continue
                not_worse = (o.new_edges >= e.new_edges and o.size <= e.size
                             and o.exec_ms <= e.exec_ms)
                strictly = (o.new_edges > e.new_edges or o.size < e.size
                            or o.exec_ms < e.exec_ms)
                if not_worse and strictly:
                    e.favoured = False
                    break

    def favoured(self) -> list[CorpusEntry[T]]:
        return [e for e in self.entries if e.favoured]

    def select(self) -> Optional[CorpusEntry[T]]:
        """Pick the next entry to mutate: least-hit favoured entry most of the
        time, occasionally the least-hit entry overall so nothing starves."""
        if not self.entries:
            return None
        self._tick += 1
        pool = self.favoured()
        if not pool or self._tick % self.favoured_ratio == 0:
            pool = self.entries
        e = min(pool, key=lambda x: (x.hits, x.size))
        e.hits += 1
        return e
