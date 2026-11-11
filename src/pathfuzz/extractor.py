"""Header-to-message-format extractor.

Reads plain C headers that describe the messages a QNX resource manager accepts
(resmgr `_IO_*` / `io_devctl` style structs) and produces a structured
description of each message: its fields, their sizes, and a best-effort label
for the role each field plays (length, offset, count, command/subtype, payload,
reserved, or a plain scalar).

The label is a *hint for generation only*. Nothing here decides whether a driver
has a defect. That decision is made later, by execution of the target on QNX
(crash / hang / timeout with a one-message reproducer). The label just tells the
generator which fields are worth varying first when it builds robustness-test
messages.

Design note: this module does no preprocessing of its own beyond an optional
prelude of fixed-width typedefs. For real QNX headers the host side runs the C
preprocessor first (qcc -E with the SDP include paths) and feeds the result in.
pycparser cannot see `#include`, so the caller supplies already-preprocessed
text. libclang is an optional alternative backend (see `docs/format_extractor_design.md`);
this implementation uses pycparser because it is pure-Python and needs no SDK.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field as dc_field
from enum import Enum
from typing import Optional

from pycparser import c_parser, c_ast


_BLOCK_COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)
_LINE_COMMENT = re.compile(r"//[^\n]*")


def strip_comments(source: str) -> str:
    """Remove C comments, as the preprocessor would.

    A real target is fed through `qcc -E`, which already strips comments, so
    this only matters for self-contained headers read directly. Replace block
    comments with a space to avoid gluing tokens together.
    """
    source = _BLOCK_COMMENT.sub(" ", source)
    source = _LINE_COMMENT.sub("", source)
    return source


# A small prelude so a self-contained header that uses the usual fixed-width
# and QNX-ish integer type names parses without the system headers present.
# These are only *names* for the parser; the real widths come from the SDP
# headers when the host preprocesses a real target.
DEFAULT_PRELUDE = """
typedef unsigned char uint8_t;
typedef unsigned short uint16_t;
typedef unsigned int uint32_t;
typedef unsigned long long uint64_t;
typedef signed char int8_t;
typedef short int16_t;
typedef int int32_t;
typedef long long int64_t;
typedef unsigned long size_t;
typedef long ssize_t;
typedef unsigned short _Uint16t;
typedef unsigned int _Uint32t;
typedef int _Int32t;
typedef long off_t;
"""


class Role(str, Enum):
    """Best-effort role of a field, used to steer message generation."""

    LENGTH = "length"      # a byte/element count the handler may trust blindly
    OFFSET = "offset"      # an index/displacement into the message or a buffer
    COUNT = "count"        # number of repeated elements
    SUBTYPE = "subtype"    # command / message discriminator (dcmd, type, subtype)
    PAYLOAD = "payload"    # variable data region (array or buffer)
    POINTER = "pointer"    # pointer field
    RESERVED = "reserved"  # must-be-zero / padding / reserved
    SCALAR = "scalar"      # a plain fixed-size value with no special handling hint


# Substring heuristics, checked in this order against the lower-cased field name.
# Order matters: "noffset" should be OFFSET, not LENGTH, so OFFSET is tried on a
# word-boundary basis before the generic length check.
_NAME_HINTS = [
    (Role.RESERVED, ("reserved", "rsvd", "zero", "pad", "spare", "unused")),
    (Role.OFFSET, ("offset", "_off", "off_", "disp", "index", "idx")),
    (Role.LENGTH, ("length", "nbytes", "nbyte", "len", "size", "siz", "bytes")),
    (Role.COUNT, ("count", "cnt", "nelem", "nelems", "num", "nentries", "nmemb")),
    (Role.SUBTYPE, ("dcmd", "cmd", "subtype", "msg_type", "msgtype", "mtype",
                    "command", "opcode", "op", "verb", "type")),
    (Role.PAYLOAD, ("payload", "data", "buffer", "buf", "body", "content")),
]


@dataclass
class MessageField:
    name: str
    type_name: str
    role: Role
    is_array: bool = False
    array_len: Optional[int] = None
    is_pointer: bool = False
    # Index of the field this one most plausibly describes the size/position of
    # (a length/offset/count that refers to a later payload field). None if
    # no relationship was inferred.
    describes_index: Optional[int] = None

    def as_dict(self) -> dict:
        return {
            "name": self.name,
            "type": self.type_name,
            "role": self.role.value,
            "is_array": self.is_array,
            "array_len": self.array_len,
            "is_pointer": self.is_pointer,
            "describes_index": self.describes_index,
        }


@dataclass
class MessageFormat:
    name: str
    fields: list[MessageField] = dc_field(default_factory=list)

    @property
    def length_fields(self) -> list[MessageField]:
        return [f for f in self.fields if f.role is Role.LENGTH]

    @property
    def offset_fields(self) -> list[MessageField]:
        return [f for f in self.fields if f.role is Role.OFFSET]

    def as_dict(self) -> dict:
        return {"name": self.name, "fields": [f.as_dict() for f in self.fields]}


def _type_name(node) -> tuple[str, bool, bool, Optional[int]]:
    """Return (type_name, is_pointer, is_array, array_len) for a declaration's type."""
    is_pointer = False
    is_array = False
    array_len = None

    t = node
    # Unwrap one level of array or pointer for classification.
    if isinstance(t, c_ast.ArrayDecl):
        is_array = True
        if isinstance(t.dim, c_ast.Constant):
            try:
                array_len = int(t.dim.value, 0)
            except ValueError:
                array_len = None
        t = t.type
    if isinstance(t, c_ast.PtrDecl):
        is_pointer = True
        t = t.type

    name = "?"
    if isinstance(t, c_ast.TypeDecl):
        inner = t.type
        if isinstance(inner, c_ast.IdentifierType):
            name = " ".join(inner.names)
        elif isinstance(inner, c_ast.Struct):
            name = f"struct {inner.name or '<anon>'}"
        elif isinstance(inner, c_ast.Union):
            name = f"union {inner.name or '<anon>'}"
    return name, is_pointer, is_array, array_len


def _classify(name: str, type_name: str, is_pointer: bool, is_array: bool) -> Role:
    lname = name.lower()
    if is_pointer:
        return Role.POINTER
    for role, needles in _NAME_HINTS:
        for n in needles:
            if n in lname:
                return role
    if is_array:
        # An unlabelled array is almost always the variable data region.
        return Role.PAYLOAD
    return Role.SCALAR


def _infer_relationships(fields: list[MessageField]) -> None:
    """Link a length/offset/count to the payload-ish field it most likely governs.

    Simple, conservative rule: a size/offset/count field is linked to the first
    PAYLOAD or array field that appears after it. This is only a hint for the
    generator (vary the length while keeping / growing / shrinking the payload).
    """
    payload_indices = [i for i, f in enumerate(fields) if f.role is Role.PAYLOAD or f.is_array]
    for i, f in enumerate(fields):
        if f.role in (Role.LENGTH, Role.OFFSET, Role.COUNT):
            later = [p for p in payload_indices if p > i]
            if later:
                f.describes_index = later[0]


class _StructCollector(c_ast.NodeVisitor):
    def __init__(self) -> None:
        self.formats: list[MessageFormat] = []
        self._seen: set[str] = set()

    def _handle_struct(self, name: Optional[str], struct: c_ast.Struct) -> None:
        if struct.decls is None:
            return  # forward declaration, no body
        fmt_name = name or struct.name or "<anonymous>"
        if fmt_name in self._seen:
            return
        self._seen.add(fmt_name)
        fmt = MessageFormat(name=fmt_name)
        for decl in struct.decls:
            if not isinstance(decl, c_ast.Decl):
                continue
            type_name, is_ptr, is_arr, arr_len = _type_name(decl.type)
            role = _classify(decl.name or "", type_name, is_ptr, is_arr)
            fmt.fields.append(
                MessageField(
                    name=decl.name or "<unnamed>",
                    type_name=type_name,
                    role=role,
                    is_array=is_arr,
                    array_len=arr_len,
                    is_pointer=is_ptr,
                )
            )
        _infer_relationships(fmt.fields)
        self.formats.append(fmt)

    def visit_Typedef(self, node: c_ast.Typedef) -> None:
        # typedef struct {...} name_t;  -> record under the typedef name.
        t = node.type
        if isinstance(t, c_ast.TypeDecl) and isinstance(t.type, c_ast.Struct):
            self._handle_struct(node.name, t.type)
            return  # do not recurse into the struct (avoids an anon duplicate)

    def visit_Decl(self, node: c_ast.Decl) -> None:
        # struct Name {...};  (no declarator)  -> record under the struct tag.
        t = node.type
        if isinstance(t, c_ast.Struct):
            self._handle_struct(node.name, t)
            return


def extract_formats(source: str, add_prelude: bool = True) -> list[MessageFormat]:
    """Parse preprocessed C `source` and return the message formats it defines.

    `source` must be already preprocessed (no `#include`, no macros). For real
    QNX headers, run `qcc -E` with the SDP include paths first. For self-contained
    headers, `add_prelude=True` supplies the common fixed-width typedefs.
    """
    source = strip_comments(source)
    text = (DEFAULT_PRELUDE + "\n" + source) if add_prelude else source
    parser = c_parser.CParser()
    ast = parser.parse(text, filename="<header>")
    collector = _StructCollector()
    collector.visit(ast)
    return collector.formats


def extract_from_file(path: str, add_prelude: bool = True) -> list[MessageFormat]:
    with open(path, "r", encoding="utf-8") as fh:
        return extract_formats(fh.read(), add_prelude=add_prelude)
