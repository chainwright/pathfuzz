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

from .extractor import MessageFormat, MessageField

# Scalar type -> (size, struct-module code)
_SCALARS = {
    "uint8_t": (1, "B"), "int8_t": (1, "b"), "char": (1, "b"),
    "unsigned char": (1, "B"), "signed char": (1, "b"),
    "uint16_t": (2, "H"), "int16_t": (2, "h"), "short": (2, "h"),
    "unsigned short": (2, "H"), "_Uint16t": (2, "H"),
    "uint32_t": (4, "I"), "int32_t": (4, "i"), "int": (4, "i"),
    "unsigned int": (4, "I"), "unsigned": (4, "I"), "_Uint32t": (4, "I"),
    "_Int32t": (4, "i"),
    "uint64_t": (8, "Q"), "int64_t": (8, "q"), "long": (8, "q"),
    "unsigned long": (8, "Q"), "size_t": (8, "Q"), "ssize_t": (8, "q"),
    "off_t": (8, "q"), "long long": (8, "q"), "unsigned long long": (8, "Q"),
}
_POINTER = (8, "Q")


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
            v = values.get(fl.field.name, 0)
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
        decl = tag if tag.endswith("_t") else f"struct {tag}"
        lines = [f"_Static_assert(sizeof({decl}) == {self.size}, \"size {tag}\");"]
        for fl in self.fields:
            lines.append(
                f"_Static_assert(offsetof({decl}, {fl.field.name}) == {fl.offset}, "
                f"\"offset {tag}.{fl.field.name}\");")
        return "\n".join(lines)


def compute_layout(fmt: MessageFormat) -> Layout:
    off = 0
    max_align = 1
    out: list[FieldLayout] = []
    for f in fmt.fields:
        if f.is_pointer:
            size, code = _POINTER
        elif f.type_name in _SCALARS:
            size, code = _SCALARS[f.type_name]
        else:
            raise ValueError(f"no size known for type {f.type_name!r} ({fmt.name}.{f.name})")
        count = f.array_len if f.is_array and f.array_len else 1
        align = size
        max_align = max(max_align, align)
        off = (off + align - 1) // align * align
        out.append(FieldLayout(f, off, size, count, code))
        off += size * count
    total = (off + max_align - 1) // max_align * max_align
    return Layout(fmt, out, total)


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


_SIZEOF = re.compile(r"sizeof\s*\(\s*struct\s+(\w+)\s*\)")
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
