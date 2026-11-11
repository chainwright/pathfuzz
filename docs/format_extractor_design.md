# Header-to-message-format extractor — design

## Problem

A QNX resource manager accepts messages whose layout is described by C structs
in the driver's own headers: a `devctl` message is a fixed header plus a command
(`dcmd`) and a trailing data region whose length the handler reads from the
message; `io_*` messages (`io_read`, `io_write`, `io_devctl`, ...) carry
offsets, counts and byte lengths. The platform guidance says the length and
offset fields are exactly where handlers go wrong.

To generate messages that probe those fields, we first need a **structured
description** of each message: its fields, their byte sizes, and which fields
play the role of length / offset / count / command / payload. That is this
module's job.

## Input

A **preprocessed** C header — the output of `qcc -E` run with the SDP include
paths. Preprocessing is essential because:

- the real structs pull in `<sys/iomsg.h>`, `<devctl.h>`, `dcmd_*.h`, etc.;
- macros like `__DIOF` / `__DIOT` (which encode devctl direction and size) must
  be expanded to see the real command constants and their payload sizes.

For self-contained headers (the unit-test fixture, small examples) the extractor
prepends a prelude of fixed-width typedefs and strips comments, so pycparser can
read the file directly without a preprocessor. `qcc -E` already strips comments
on a real target.

## Backend choice: pycparser vs libclang

- **pycparser** (chosen for day 0): pure Python, no system dependency, no SDK.
  It parses preprocessed C99. Limitation: it needs every type declared, hence
  the prelude / real `-E` output. Good enough to walk struct declarations and
  field types, which is all we need for the layout.
- **libclang** (optional backend, later): handles messier real-world headers and
  gives exact type sizes and bitfield offsets via the AST without a prelude, but
  needs a matching `libclang` install. We keep the extractor's public API
  (`extract_formats`) backend-agnostic so a libclang implementation can slot in
  behind it if pycparser stumbles on a real SDP header.

## Output

`list[MessageFormat]`, each with `MessageField`s carrying:

- `name`, `type_name`, `is_array` / `array_len`, `is_pointer`;
- `role` — one of: `length`, `offset`, `count`, `subtype`, `payload`,
  `pointer`, `reserved`, `scalar`;
- `describes_index` — for a length/offset/count, the index of the payload-ish
  field it most plausibly governs (a hint for the generator: vary the length
  while growing/shrinking that region).

## Field-role heuristic

Day 0 uses name substrings (case-insensitive), checked in a fixed order so that,
e.g., `xoffset` is OFFSET rather than LENGTH:

1. reserved: `reserved`, `rsvd`, `zero`, `pad`, `spare`, `unused`
2. offset: `offset`, `_off`, `off_`, `disp`, `index`, `idx`
3. length: `length`, `nbytes`, `nbyte`, `len`, `size`, `siz`, `bytes`
4. count: `count`, `cnt`, `nelem(s)`, `num`, `nentries`, `nmemb`
5. subtype: `dcmd`, `cmd`, `subtype`, `type`, `msg_type`, `opcode`, `op`, `verb`
6. payload: `payload`, `data`, `buffer`, `buf`, `body`, `content`
7. a pointer field -> `pointer`; an unlabelled array -> `payload`; else `scalar`.

This is deliberately simple and auditable. It only *orders* which fields the
generator varies first; every candidate is still executed and only execution
decides a finding.

## AI role (bounded)

Later, a model may read the header and its comments and propose field roles that
the name heuristic misses (e.g. a length field named `extent`). The model's
output is merged **as a hint only**: it can add a field to the "vary first" set,
never remove the execution check. The deterministic heuristic above is the
fallback and is what the unit tests pin, so the tool works with no model at all.
This keeps the "visibly agentic" pipeline honest: grammar -> generator -> runner
-> minimiser -> cost meter -> hardener, with the model at the grammar step only.

## Not in scope here

- Packing concrete bytes (that is `campaign.Generator`, post-spike — it needs the
  real per-field byte widths from `-E` output).
- Bitfields and unions: parsed structurally, but byte-exact bitfield handling is
  deferred to the libclang backend.
