"""Byte layout of an extracted message format, and devctl command evaluation.

The extractor gives field names, types, array lengths and role labels. To build
wire bytes the generator also needs each field's size and offset. This module
computes them for the target ABI (natural alignment, as GCC lays out plain
structs on x86_64 / aarch64 QNX) and can emit a C file of `_Static_assert`s so
the layout is checked against the real compiler (`qcc -c`), not just trusted.

It also evaluates a preprocessed devctl command expression such as
`(int)((unsigned)(sizeof( struct sensor_config )<<16) + ... )` by substituting
the computed struct sizes, so the command code also comes from the header.
"""

from __future__ import annotations

import re
import struct
from dataclasses import dataclass
from typing import Optional

from .extractor import MessageFormat, MessageField, Role, _infer_relationships

# Scalar type -> (size, struct-module code). x86_64 / aarch64le QNX (LP64).
_SCALARS = {
    "uint8_t": (1, "B"), "int8_t": (1, "b"), "char": (1, "b"),
    "unsigned char": (1, "B"), "signed char": (1, "b"), "_Bool": (1, "B"),
    "uint16_t": (2, "H"), "int16_t": (2, "h"), "short": (2, "h"),
    "unsigned short": (2, "H"), "_Uint16t": (2, "H"),
    "uint32_t": (4, "I"), "int32_t": (4, "i"), "int": (4, "i"),
    "unsigned int": (4, "I"), "unsigned": (4, "I"), "_Uint32t": (4, "I"),
    "_Int32t": (4, "i"), "float": (4, "I"),
    "uint64_t": (8, "Q"), "int64_t": (8, "q"), "long": (8, "q"),
    "unsigned long": (8, "Q"), "size_t": (8, "Q"), "ssize_t": (8, "q"),
    "off_t": (8, "q"), "long long": (8, "q"), "unsigned long long": (8, "Q"),
    "double": (8, "Q"),
}
_POINTER = (8, "Q")


class LayoutError(ValueError):
    """A member the tool does not lay out (bit-field, unknown type, flexible
    array). The format is skipped with this message; nothing is guessed."""


@dataclass
class FieldLayout:
    field: MessageField
    offset: int
    elem_size: int
    count: int          # 1 for scalars, N for arrays
    code: str           # struct-module code of one element

    @property
    def size(self) -> int:
        return self.elem_size * self.count

    @property
    def max_value(self) -> int:
        return (1 << (8 * self.elem_size)) - 1


@dataclass
class Layout:
    fmt: MessageFormat
    fields: list[FieldLayout]
    size: int

    def field(self, name: str) -> FieldLayout:
        for f in self.fields:
            if f.field.name == name:
                return f
        raise KeyError(name)

    def pack(self, values: dict) -> bytes:
        """Pack `values` (name -> int, or bytes for arrays) into wire bytes.
        Missing fields are zero. Little-endian (x86_64 / aarch64le)."""
        buf = bytearray(self.size)
        for fl in self.fields:
            if fl.field.name not in values:
                continue                 # zero already; the arms of a union overlap
            v = values[fl.field.name]
            if fl.count > 1 or fl.field.is_array:
                raw = v if isinstance(v, (bytes, bytearray)) else bytes(v or b"")
                raw = bytes(raw[: fl.size]).ljust(fl.size, b"\0")
                buf[fl.offset: fl.offset + fl.size] = raw
            else:
                # Mask to the field width and pack unsigned: a mutation such as
                # 0xFFFFFFFF is the same bit pattern whatever the C signedness.
                v &= fl.max_value
                buf[fl.offset: fl.offset + fl.size] = struct.pack("<" + fl.code.upper(), v)
        return bytes(buf)

    def static_asserts(self) -> str:
        """C11 assertions that the computed layout matches the compiler's."""
        tag = self.fmt.name
        decl = tag if tag.endswith("_t") else \
            f"{'union' if self.fmt.is_union else 'struct'} {tag}"
        lines = [f"_Static_assert(sizeof({decl}) == {self.size}, \"size {tag}\");"]
        for fl in self.fields:
            lines.append(
                f"_Static_assert(offsetof({decl}, {fl.field.name}) == {fl.offset}, "
                f"\"offset {tag}.{fl.field.name}\");")
        return "\n".join(lines)


def _measure(f: MessageField, where: str):
    """(size, alignment, struct code or None) of one member, recursively."""
    if f.bits is not None:
        raise LayoutError(f"bit-field {where} is not laid out by the tool")
    if f.is_pointer:
        size, align, code = _POINTER[0], _POINTER[0], _POINTER[1]
    elif f.agg:
        size, align = _agg_size(f.members or [], f.agg == "union", where)
        code = None
    elif f.type_name in _SCALARS:
        size, code = _SCALARS[f.type_name]
        align = size
    else:
        raise LayoutError(f"no size known for type {f.type_name!r} ({where})")
    if f.is_array:
        if not f.array_len:
            raise LayoutError(f"array {where} has no constant length (flexible or "
                              "computed); not laid out by the tool")
        return size * f.array_len, align, code
    return size, align, code


def _agg_size(members: list, is_union: bool, where: str):
    off, size, align = 0, 0, 1
    for m in members:
        s, a, _ = _measure(m, f"{where}.{m.name}")
        align = max(align, a)
        if is_union:
            size = max(size, s)
        else:
            off = (off + a - 1) // a * a + s
            size = off
    if not members:
        raise LayoutError(f"{where} has no members the tool can read")
    return (size + align - 1) // align * align, align


def _flatten(members: list, is_union: bool, base: int, prefix: str, fmt_name: str,
             out: list) -> tuple:
    """Append the leaf fields of `members` to `out` with absolute offsets and C
    access paths. Returns (size, alignment) of the aggregate."""
    off, size, align = 0, 0, 1
    for m in members:
        path = prefix if (m.anonymous and m.agg) else (f"{prefix}.{m.name}" if prefix else m.name)
        s, a, code = _measure(m, f"{fmt_name}.{path or m.name}")
        align = max(align, a)
        at = 0 if is_union else (off + a - 1) // a * a
        if m.agg and not m.is_array:
            _flatten(m.members or [], m.agg == "union", base + at, path, fmt_name, out)
        elif m.agg:
            # an array of records: one opaque byte region
            leaf = MessageField(name=path, type_name="unsigned char", role=Role.PAYLOAD,
                                is_array=True, array_len=s)
            out.append(FieldLayout(leaf, base + at, 1, s, "B"))
        else:
            leaf = m if path == m.name else MessageField(
                name=path, type_name=m.type_name, role=m.role, is_array=m.is_array,
                array_len=m.array_len, is_pointer=m.is_pointer)
            count = m.array_len if m.is_array else 1
            out.append(FieldLayout(leaf, base + at, s // count, count, code))
        if is_union:
            size = max(size, s)
        else:
            off = at + s
            size = off
    return (size + align - 1) // align * align, align


def compute_layout(fmt: MessageFormat, roles: Optional[dict] = None) -> Layout:
    """Byte layout of `fmt`. Nested structs and unions are flattened to leaf
    fields named by their C access path (`hdr.len`, `u.std.mask`); the arms of
    a union overlap. `roles` maps "format.field" to a role name and overrides
    the name heuristic (target.json `"roles"`): a length called `extent`
    becomes a length, with the same generation and guard as `nbytes`."""
    out: list[FieldLayout] = []
    if not fmt.fields:
        raise LayoutError(f"{fmt.name} has no members the tool can read")
    total, _ = _flatten(fmt.fields, fmt.is_union, 0, "", fmt.name, out)
    nested = any(fl.field is not f for fl, f in zip(out, fmt.fields)) or len(out) != len(fmt.fields)
    mine = {k.split(".", 1)[1]: v for k, v in (roles or {}).items()
            if k.split(".", 1)[0] == fmt.name and "." in k}
    if nested or mine:
        import copy
        leaves = [copy.copy(fl.field) for fl in out]
        for fl, leaf in zip(out, leaves):
            fl.field = leaf
            leaf.describes_index = None
        for name, role in mine.items():
            hit = [l for l in leaves if l.name == name]
            if not hit:
                raise ValueError(f"target.json roles: {fmt.name} has no field {name!r} "
                                 f"(fields: {', '.join(l.name for l in leaves)})")
            try:
                hit[0].role = Role(role)
            except ValueError:
                raise ValueError(f"target.json roles: {role!r} is not a role "
                                 f"({', '.join(r.value for r in Role)})") from None
        _infer_relationships(leaves)
        fmt = MessageFormat(name=fmt.name, fields=leaves, is_union=fmt.is_union)
    return Layout(fmt, out, total)


def layouts_for(formats: list, roles: Optional[dict] = None) -> tuple:
    """Layouts for every format that can be laid out, and one line per format
    that cannot (`skipped <format>: <reason>`), so one bit-field struct in a
    header does not stop the run."""
    layouts, skipped = {}, []
    for f in formats:
        try:
            layouts[f.name] = compute_layout(f, roles)
        except LayoutError as e:
            skipped.append(f"skipped {f.name}: {e}")
    return layouts, skipped


def layout_check_source(header: str, layouts: dict, dcmds: dict, dcmd_macros: dict) -> str:
    """A C file of `_Static_assert`s: every computed size, offset and devctl
    code must equal what the target compiler (`qcc -c`) gets from the header."""
    out = ["#include <stddef.h>", f'#include "{header}"']
    out += [l.static_asserts() for l in layouts.values()]
    for label, code in dcmds.items():
        if label in dcmd_macros:
            out.append(f'_Static_assert((unsigned){dcmd_macros[label]} == 0x{code:08x}u, '
                       f'"dcmd {label}");')
    return "\n".join(out) + "\n"


_SIZEOF = re.compile(r"sizeof\s*\(\s*(?:struct\s+|union\s+)?(\w+)\s*\)")
_CAST = re.compile(r"\(\s*(?:unsigned|int|unsigned int|signed)\s*\)")


def eval_dcmd(expr: str, layouts: dict[str, Layout]) -> int:
    """Evaluate a preprocessed devctl command expression to a 32-bit code."""
    def sub(m: re.Match) -> str:
        return str(layouts[m.group(1)].size)
    e = _SIZEOF.sub(sub, expr)
    e = _CAST.sub("", e)
    if not re.fullmatch(r"[\s0-9a-fA-FxX+|&<>()~]*", e):
        raise ValueError(f"unexpected tokens in dcmd expression: {e!r}")
    return eval(e, {"__builtins__": {}}, {}) & 0xFFFFFFFF  # noqa: S307 (digits/operators only)


def parse_dcmd_defs(preprocessed: str) -> dict[str, str]:
    """Pull `unsigned pf_dcmd_<name> = <expr> ;` lines out of a preprocessed file."""
    flat = re.sub(r"^#.*$", "", preprocessed, flags=re.M)
    flat = " ".join(flat.split())
    return {m.group(1): m.group(2).strip()
            for m in re.finditer(r"unsigned\s+pf_dcmd_(\w+)\s*=\s*(.*?)\s*;", flat)}


def find_layout(layouts: dict[str, Layout], name: str) -> Optional[Layout]:
    return layouts.get(name)
