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


_MODE_TYPEDEF = re.compile(
    r"typedef\s+((?:(?:unsigned|signed|int|char|short|long)\s+)+)(\w+)\s*"
    r"__attribute__\s*\(\(\s*_*mode_*\s*\(\s*_*([A-Za-z]+?)_*\s*\)\s*\)\)\s*;")
_MODE_BASE = {"QI": "char", "HI": "short", "SI": "int", "DI": "long long"}


def neutralise_gnu(source: str) -> str:
    """Make compiler output readable for the parser without losing widths.

    The SDP declares its sized integers as `typedef unsigned int X
    __attribute__((__mode__(__HI__)));`: the mode attribute, not the base type,
    gives the width. Those typedefs are rewritten to the plain type of that
    width; every other `__attribute__((...))` is removed."""
    def mode(m):
        base = _MODE_BASE.get(m.group(3).upper())
        if base is None:
            return m.group(0)
        sign = "unsigned " if "unsigned" in m.group(1) else ""
        return f"typedef {sign}{base} {m.group(2)};"
    source = _MODE_TYPEDEF.sub(mode, source)
    out, i = [], 0
    while True:
        j = source.find("__attribute__", i)
        if j < 0:
            out.append(source[i:])
            break
        out.append(source[i:j])
        k = j + len("__attribute__")
        while k < len(source) and source[k].isspace():
            k += 1
        if k < len(source) and source[k] == "(":
            depth = 0
            while k < len(source):
                depth += source[k] == "("
                depth -= source[k] == ")"
                k += 1
                if depth == 0:
                    break
        i = k
    return "".join(out)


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
    # A member that is itself a struct or a union: agg is "struct" / "union"
    # and `members` holds its fields (layout.py flattens them to C access
    # paths such as `hdr.len` or `u.std.mask`). anonymous = C11 anonymous
    # member, reached without a name.
    agg: str = ""
    members: Optional[list] = None
    anonymous: bool = False
    bits: Optional[int] = None        # bit-field width; not laid out (reported)

    def as_dict(self) -> dict:
        d = {
            "name": self.name,
            "type": self.type_name,
            "role": self.role.value,
            "is_array": self.is_array,
            "array_len": self.array_len,
            "is_pointer": self.is_pointer,
            "describes_index": self.describes_index,
        }
        if self.agg:
            d["agg"] = self.agg
            d["members"] = [m.as_dict() for m in (self.members or [])]
        if self.bits is not None:
            d["bits"] = self.bits
        return d


@dataclass
class MessageFormat:
    name: str
    fields: list[MessageField] = dc_field(default_factory=list)
    is_union: bool = False            # a top-level union: every field at offset 0

    @property
    def length_fields(self) -> list[MessageField]:
        return [f for f in self.fields if f.role is Role.LENGTH]

    @property
    def offset_fields(self) -> list[MessageField]:
        return [f for f in self.fields if f.role is Role.OFFSET]

    def as_dict(self) -> dict:
        d = {"name": self.name, "fields": [f.as_dict() for f in self.fields]}
        if self.is_union:
            d["is_union"] = True
        return d


_BASE_WORDS = ("char", "short", "int", "long", "signed", "unsigned", "float", "double",
               "_Bool", "void", "__int128")


def canonical_type(names) -> str:
    """One spelling per C base type: `long unsigned int` -> `unsigned long`."""
    if isinstance(names, str):
        names = names.split()
    w = list(names)
    if not w or any(x not in _BASE_WORDS for x in w):
        return " ".join(w)
    uns = "unsigned" in w
    longs = w.count("long")
    if "char" in w:
        return "unsigned char" if uns else ("signed char" if "signed" in w else "char")
    if "short" in w:
        base = "short"
    elif "double" in w:
        return "long double" if longs else "double"
    elif "float" in w or "_Bool" in w or "void" in w or "__int128" in w:
        return " ".join(x for x in w if x not in ("signed",))
    elif longs >= 2:
        base = "long long"
    elif longs == 1:
        base = "long"
    else:
        base = "int"
    return ("unsigned " + base) if uns else base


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


def _const_int(node) -> Optional[int]:
    """Array dimension: a constant, or a small constant expression."""
    if node is None:
        return None
    if isinstance(node, c_ast.Constant):
        try:
            return int(node.value.rstrip("uUlL"), 0)
        except ValueError:
            return None
    if isinstance(node, c_ast.BinaryOp):
        l, r = _const_int(node.left), _const_int(node.right)
        if l is None or r is None:
            return None
        try:
            return {"+": l + r, "-": l - r, "*": l * r, "/": l // r if r else None,
                    "<<": l << r, ">>": l >> r}.get(node.op)
        except (ValueError, OverflowError):
            return None
    if isinstance(node, c_ast.UnaryOp) and node.op == "-":
        v = _const_int(node.expr)
        return None if v is None else -v
    return None


class _StructCollector(c_ast.NodeVisitor):
    """Collects every struct / union defined at file scope as a message format.

    Typedef chains are followed (`can_id_t` -> `uint32_t` -> `unsigned int`),
    so a header preprocessed together with the system headers resolves to base
    types whose sizes are known. Members that are structs or unions keep their
    structure (`MessageField.members`). With `only_file`, formats are kept only
    when their definition comes from a file whose name ends with it (the
    preprocessor's line markers say which), so the system structs of a
    non-guarded header are parsed but not listed."""

    def __init__(self, only_file: Optional[str] = None) -> None:
        self.formats: list[MessageFormat] = []
        self._seen: set[str] = set()
        self._typedefs: dict = {}        # name -> type node
        self._tags: dict = {}            # ("struct"|"union", tag) -> node with decls
        self.only_file = only_file

    # -- type resolution ---------------------------------------------------
    def _agg_node(self, inner):
        """A Struct/Union node with a body, following a bare tag reference."""
        kind = "union" if isinstance(inner, c_ast.Union) else "struct"
        if inner.decls is None and inner.name:
            inner = self._tags.get((kind, inner.name), inner)
        return kind, inner

    def _resolve(self, t, depth: int = 0):
        """(type_name, agg kind or "", agg node or None) for a TypeDecl's inner type."""
        if isinstance(t, c_ast.IdentifierType):
            name = " ".join(t.names)
            if len(t.names) == 1 and name in self._typedefs and depth < 32:
                td = self._typedefs[name]
                if isinstance(td, c_ast.TypeDecl):
                    return self._resolve(td.type, depth + 1)
                if isinstance(td, c_ast.PtrDecl):
                    return "pointer", "", None
                return name, "", None           # typedef of an array / function: opaque
            return canonical_type(t.names), "", None
        if isinstance(t, (c_ast.Struct, c_ast.Union)):
            kind, node = self._agg_node(t)
            return f"{kind} {t.name or '<anon>'}", kind, node
        if isinstance(t, c_ast.Enum):
            return "int", "", None              # an enum is an int on this ABI
        return "?", "", None

    def _field(self, decl: c_ast.Decl) -> MessageField:
        t = decl.type
        is_array, array_len, is_pointer = False, None, False
        dims = 1
        while isinstance(t, c_ast.ArrayDecl):   # a[2][3] -> 6 elements
            is_array = True
            n = _const_int(t.dim)
            dims = dims * n if (n is not None and dims is not None) else None
            t = t.type
        if is_array:
            array_len = dims
        if isinstance(t, c_ast.PtrDecl):
            is_pointer = True
        name, agg, node = ("?", "", None)
        if isinstance(t, (c_ast.Struct, c_ast.Union)):      # C11 anonymous member
            name, agg, node = self._resolve(t)
        elif isinstance(t, c_ast.TypeDecl):
            name, agg, node = self._resolve(t.type)
            if name == "pointer":
                is_pointer, name = True, "?"
        elif is_pointer:
            inner = t.type
            if isinstance(inner, c_ast.TypeDecl):
                name = self._resolve(inner.type)[0]
        bits = _const_int(decl.bitsize) if decl.bitsize is not None else None
        fname = decl.name or "<unnamed>"
        f = MessageField(name=fname, type_name=name,
                         role=_classify(decl.name or "", name, is_pointer, is_array),
                         is_array=is_array, array_len=array_len, is_pointer=is_pointer,
                         bits=bits)
        if agg and not is_pointer:
            f.agg = agg
            f.anonymous = decl.name is None
            f.members = [self._field(d) for d in (node.decls or [])
                         if isinstance(d, c_ast.Decl)] if node is not None else []
            if is_array:
                f.role = Role.PAYLOAD            # an array of records: opaque bytes
        return f

    # -- collection --------------------------------------------------------
    def _wanted(self, node) -> bool:
        if not self.only_file:
            return True
        coord = getattr(node, "coord", None)
        return bool(coord and coord.file and str(coord.file).endswith(self.only_file))

    def _handle(self, name: Optional[str], node, origin) -> None:
        kind = "union" if isinstance(node, c_ast.Union) else "struct"
        if node.name and node.decls is not None:
            self._tags.setdefault((kind, node.name), node)
        if node.decls is None:
            return  # forward declaration, no body
        fmt_name = name or node.name or "<anonymous>"
        if fmt_name in self._seen or not self._wanted(origin):
            return
        self._seen.add(fmt_name)
        fmt = MessageFormat(name=fmt_name, is_union=(kind == "union"))
        for decl in node.decls:
            if isinstance(decl, c_ast.Decl):
                fmt.fields.append(self._field(decl))
        _infer_relationships(fmt.fields)
        self.formats.append(fmt)

    def _note_tags(self, t) -> None:
        """Remember tagged struct/union bodies declared inside another type."""
        for _, child in (t.children() if t is not None else []):
            if isinstance(child, (c_ast.Struct, c_ast.Union)) and child.name \
                    and child.decls is not None:
                kind = "union" if isinstance(child, c_ast.Union) else "struct"
                self._tags.setdefault((kind, child.name), child)
            self._note_tags(child)

    def visit_Typedef(self, node: c_ast.Typedef) -> None:
        self._typedefs[node.name] = node.type
        self._note_tags(node.type)
        t = node.type
        if isinstance(t, c_ast.TypeDecl) and isinstance(t.type, (c_ast.Struct, c_ast.Union)):
            inner = t.type
            if inner.decls is not None:
                # typedef struct {...} name_t;  -> the typedef name; a tagged
                # struct is listed under its tag (as `struct tag {...};` is)
                self._handle(inner.name or node.name, inner, node)
            return  # do not recurse into the struct (avoids an anon duplicate)

    def visit_Decl(self, node: c_ast.Decl) -> None:
        # struct Name {...};  (no declarator)  -> record under the struct tag.
        t = node.type
        if isinstance(t, (c_ast.Struct, c_ast.Union)):
            self._note_tags(t)
            self._handle(node.name, t, node)
            return
        self._note_tags(t)


def extract_formats(source: str, add_prelude: bool = True,
                    only_file: Optional[str] = None) -> list[MessageFormat]:
    """Parse preprocessed C `source` and return the message formats it defines.

    `source` must be already preprocessed (no `#include`, no macros). For real
    QNX headers, run `qcc -E` with the SDP include paths first
    (build/extract_header.sh). For self-contained headers, `add_prelude=True`
    supplies the common fixed-width typedefs. `only_file` keeps the formats
    defined in that file (by the preprocessor's line markers) and drops those
    of the headers it includes.
    """
    source = neutralise_gnu(strip_comments(source))
    text = (DEFAULT_PRELUDE + "\n" + source) if add_prelude else source
    parser = c_parser.CParser()
    ast = parser.parse(text, filename="<header>")
    collector = _StructCollector(only_file=only_file)
    collector.visit(ast)
    return collector.formats


def unlabelled_scalars(formats: list[MessageFormat]) -> list[str]:
    """`format.field` of every integer field the name heuristic left as a plain
    scalar: candidates for a `"roles"` entry in target.json (a length called
    `extent` is one)."""
    out = []

    def walk(prefix, fields):
        for f in fields:
            path = prefix if f.anonymous else (f"{prefix}.{f.name}" if prefix else f.name)
            if f.agg and not f.is_array:
                walk(path, f.members or [])
            elif f.role is Role.SCALAR and not f.is_pointer and f.bits is None:
                out.append(path)

    for fmt in formats:
        mine = []
        cur = out
        out = mine
        walk("", fmt.fields)
        out = cur
        out += [f"{fmt.name}.{p}" for p in mine]
    return out


_PP_LINE = re.compile(r"^[ \t]*#(?:[^\n]*\\\n)*[^\n]*$", re.M)


def extract_from_file(path: str, add_prelude: bool = True,
                      only_file: Optional[str] = None,
                      host_view: bool = False) -> list[MessageFormat]:
    """Formats of a header file. `host_view=True` is for looking at a header
    on a machine without the SDK: if it is not preprocessed, its preprocessor
    lines (`#include`, `#define`, `#if`) are dropped and the structs are read
    as written. Macros are then not expanded, so the live run never uses it:
    there the header goes through `qcc -E` and the layout is checked by qcc."""
    with open(path, "r", encoding="utf-8") as fh:
        text = fh.read()
    try:
        return extract_formats(text, add_prelude=add_prelude, only_file=only_file)
    except Exception:
        if not host_view:
            raise
        return extract_formats(_PP_LINE.sub("", strip_comments(text)), add_prelude=add_prelude)
