"""Command-line entry point.

Day 0 only exposes the extractor, which needs no SDK:

    python3 -m pathfuzz.cli extract path/to/preprocessed_header.h

It prints the message formats and the role label guessed for each field. The
`campaign` and `report` subcommands are registered but report that they need the
QNX toolchain and a QEMU target (see docs/spike_go_no_go.md).
"""

from __future__ import annotations

import argparse
import json
import sys

from .extractor import extract_from_file


def _cmd_extract(args: argparse.Namespace) -> int:
    formats = extract_from_file(args.header, add_prelude=not args.no_prelude)
    if args.json:
        print(json.dumps([f.as_dict() for f in formats], indent=2))
        return 0
    for fmt in formats:
        print(f"message {fmt.name}")
        for f in fmt.fields:
            extra = []
            if f.is_array:
                extra.append(f"[{f.array_len}]")
            if f.describes_index is not None:
                extra.append(f"-> {fmt.fields[f.describes_index].name}")
            print(f"    {f.role.value:<9} {f.type_name:<16} {f.name} "
                  f"{' '.join(extra)}")
    return 0


def _cmd_needs_sdk(args: argparse.Namespace) -> int:
    print(f"'{args._name}' needs the QNX SDP toolchain and a QEMU target; "
          "see docs/spike_go_no_go.md and PLAN.md.", file=sys.stderr)
    return 2


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="pathfuzz")
    sub = p.add_subparsers(dest="cmd", required=True)

    e = sub.add_parser("extract", help="extract message formats from a header")
    e.add_argument("header", help="a PREPROCESSED C header (qcc -E output)")
    e.add_argument("--json", action="store_true", help="emit JSON")
    e.add_argument("--no-prelude", action="store_true",
                   help="do not prepend the fixed-width typedef prelude")
    e.set_defaults(func=_cmd_extract)

    for name in ("campaign", "report"):
        s = sub.add_parser(name, help=f"{name} (needs SDK + QEMU target)")
        s.set_defaults(func=_cmd_needs_sdk, _name=name)

    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
