"""Command-line entry point.

    python3 -m pathfuzz.cli extract  <preprocessed_header.h>   [--json]
    python3 -m pathfuzz.cli campaign --dry-run <preprocessed_header.h> [--seeds s.json]
    python3 -m pathfuzz.cli campaign --target <target.json>   (live: SDK + a running guest)
    python3 -m pathfuzz.cli report   <results.json> [--html out.html]

`extract` and `campaign --dry-run` and `report` need only Python 3 + pycparser.
A live campaign needs the QNX SDP toolchain (build/build_in_container.sh) and a
QEMU target up (build/qemu_run.sh start), and always a `--target`: the tool
never picks a driver for you.
"""

from __future__ import annotations

import argparse
import json
import sys

from .extractor import extract_from_file


def _cmd_extract(args: argparse.Namespace) -> int:
    formats = extract_from_file(args.header, add_prelude=not args.no_prelude, host_view=True)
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
            _print_members(f, 2)
    from .extractor import unlabelled_scalars
    loose = unlabelled_scalars(formats)
    if loose:
        print("unlabelled scalars: " + ", ".join(loose))
        print('    if one of them is a length, count or offset, name it in target.json: '
              '"roles": {"<format>.<field>": "length"}')
    return 0


def _print_members(f, depth: int) -> None:
    for m in (f.members or []) if f.agg and not f.is_array else []:
        tag = f"[{m.array_len}]" if m.is_array else ""
        print(f"{'    ' * depth}{m.role.value:<9} {m.type_name:<16} {m.name} {tag}".rstrip())
        _print_members(m, depth + 1)


def _dry_run_candidates(header: str, seeds_path: str | None) -> int:
    """List the one-field variants the generator would send. No SDK, no target.

    With --seeds, every variant is packed from the layout and shown with its
    bytes; without seeds, each format is packed from an all-zero seed so the
    field roles and mutation order are still visible.
    """
    from .campaign import Generator
    from .layout import layouts_for

    formats = extract_from_file(header, host_view=True)
    seeds = {}
    if seeds_path:
        raw = {k: v for k, v in json.load(open(seeds_path)).items()
               if not k.startswith("_")}
        for name, spec in raw.items():
            seeds[name] = {k: (bytes.fromhex(v) if isinstance(v, str) else v)
                           for k, v in spec["values"].items()}
    gen = Generator()
    total = 0
    layouts, skipped = layouts_for(formats)
    for line in skipped:
        print(line)
    for fmt in formats:
        if fmt.name not in layouts:
            continue
        layout = layouts[fmt.name]
        seed = seeds.get(fmt.name, {})
        cands = list(gen.candidates(layout, seed, None))
        print(f"message {fmt.name} ({layout.size} bytes): "
              f"{len(cands)} candidate messages")
        for m in cands:
            print(f"    {m.mutation:<40} {len(m.raw):>4}B  {m.raw.hex()}")
        total += len(cands)
    print(f"total: {total} candidate messages (each a one-field change from a "
          f"valid seed; every one would be decided by execution on the target)")
    return 0


def _cmd_campaign(args: argparse.Namespace) -> int:
    if args.dry_run and args.run:
        print("campaign: --dry-run and --run contradict each other; nothing was started.",
              file=sys.stderr)
        return 2
    if args.dry_run and args.target:
        from .cov_runner import describe_target
        from .target import REPO
        from .targetspec import load_target
        describe_target(load_target(args.target, REPO))
        return 0
    if args.target and not args.run:
        # P1-22: a bare `campaign --target X` used to go live. A live campaign
        # must be asked for with --run; --dry-run lists the variants offline.
        print("campaign --target needs --run to go live, or --dry-run to list the "
              "variants without contacting anything. Nothing was started.",
              file=sys.stderr)
        return 2
    if args.target:
        from .cov_runner import main as cov_main
        argv = ["--target", args.target]
        if args.execs is not None:
            argv += ["--execs", str(args.execs)]
        if args.rt_runs is not None:
            argv += ["--rt-runs", str(args.rt_runs)]
        return cov_main(argv)
    if args.run:
        # r4 P1-20: without a target file this used to start the one-field
        # campaign on our own demo driver, whatever the user meant to test
        print("campaign --run: give --target <target.json>; the tool does not pick a driver "
              "for you. Nothing was started. (Our demo driver: --target "
              "targets/sensor_rm.json.)", file=sys.stderr)
        return 2
    if not args.header:
        print("campaign --dry-run needs a preprocessed header "
              "(or use --run for a live campaign).", file=sys.stderr)
        return 2
    return _dry_run_candidates(args.header, args.seeds)


def _cmd_report(args: argparse.Namespace) -> int:
    from .report import load_results_json, render_report
    if args.html:
        from .html_report import write_html
        from .target import REPO
        with open(args.results, encoding="utf-8") as fh:
            result = json.load(fh)
        if "targets" not in result or "steps" in result:
            print("report --html needs a campaign results.json (runs/cov_*/ or "
                  "runs/campaign_*/).", file=sys.stderr)
            return 2
        write_html(args.html, result, repo=REPO)
        print(f"wrote {args.html}")
        return 0
    summaries, findings, meta = load_results_json(args.results)
    print(render_report(summaries, findings, meta))
    return 0


def _cmd_accept(args: argparse.Namespace) -> int:
    from .accept import main as accept_main
    return accept_main(args)


def _cmd_timeline(args: argparse.Namespace) -> int:
    from . import timeline
    panels = timeline.load_panels(args.lanes)
    color = sys.stdout.isatty() and not args.no_color
    print(timeline.render_terminal(panels, color=color))
    if args.html:
        with open(args.html, "w", encoding="utf-8") as fh:
            fh.write(timeline.render_page(panels))
        print(f"wrote {args.html}")
    return 0


def _cmd_secpol(args: argparse.Namespace) -> int:
    from .secpol import main as secpol_main
    return secpol_main(args)


def _cmd_regress(args: argparse.Namespace) -> int:
    from .regress import main as regress_main
    return regress_main(args)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="pathfuzz")
    sub = p.add_subparsers(dest="cmd", required=True)

    e = sub.add_parser("extract", help="extract message formats from a header")
    e.add_argument("header", help="a C header: preprocessed (qcc -E output), or as written "
                                  "(then its #include / #define lines are skipped)")
    e.add_argument("--json", action="store_true", help="emit JSON")
    e.add_argument("--no-prelude", action="store_true",
                   help="do not prepend the fixed-width typedef prelude")
    e.set_defaults(func=_cmd_extract)

    c = sub.add_parser("campaign", help="generate variants (--dry-run) or run live (--run)")
    c.add_argument("header", nargs="?", help="preprocessed header (for --dry-run)")
    c.add_argument("--dry-run", action="store_true",
                   help="no SDK, nothing is contacted: list the variants of a header, or "
                        "with --target show what a live run of that target would use")
    c.add_argument("--run", action="store_true",
                   help="run live (needs SDK + a running guest); refuses to start without "
                        "--target")
    c.add_argument("--target", help="a target.json: run the coverage-guided loop against it "
                                    "(relative paths in it are looked up beside the file "
                                    "first, then in the tool's folder)")
    c.add_argument("--execs", type=int, help="coverage-guided: execution budget (with --target)")
    c.add_argument("--rt-runs", type=int, help="coverage-guided: bystander cost repeats (with --target)")
    c.add_argument("--seeds", help="seeds.json (valid messages) for --dry-run")
    c.set_defaults(func=_cmd_campaign)

    r = sub.add_parser("report", help="render the Markdown or HTML report from a results.json")
    r.add_argument("results", help="a results.json from a spike or campaign run")
    r.add_argument("--html", metavar="OUT.html",
                   help="write the one-page HTML report instead of printing Markdown")
    r.set_defaults(func=_cmd_report)

    a = sub.add_parser("accept", help="acceptance pack + ACCEPT/REJECT exit code "
                                      "against a deadline budget")
    a.add_argument("--target", required=True, help="a target.json")
    a.add_argument("--budget", type=int, default=None,
                   help="max missed 1 ms bystander deadlines one message may cost (median "
                        "excess over the quiet baseline); default: budget."
                        "max_missed_per_message of the target file")
    a.add_argument("--out", default="acceptance", help="output folder (default: acceptance/)")
    a.add_argument("--execs", type=int, default=300, help="execution budget of the campaign")
    a.add_argument("--rt-runs", type=int, default=10, help="repeats per bystander measurement")
    a.add_argument("--from-run", metavar="RUN_DIR",
                   help="re-evaluate the recorded evidence of a run offline (no target)")
    a.add_argument("--allow-changed-inputs", action="store_true",
                   help="with --from-run: pack even if the header, seeds or target file "
                        "changed since the run (the record says which)")
    a.add_argument("--json", action="store_true",
                   help="print one JSON object on stdout (verdict, exit_code, reasons, "
                        "findings, pack paths); progress goes to stderr. See AGENTS.md")
    a.set_defaults(func=_cmd_accept)

    t = sub.add_parser("timeline", help="draw the per-tick deadline timeline of a run")
    t.add_argument("lanes", help="a lanes.json written by a live run (tick logs beside it)")
    t.add_argument("--html", metavar="OUT.html", help="also write the SVG timeline page")
    t.add_argument("--no-color", action="store_true", help="plain ASCII strip")
    t.set_defaults(func=_cmd_timeline)

    s = sub.add_parser("secpol", help="write the security-policy fragment for a target "
                                      "from the 'secpol' block of its target.json")
    s.add_argument("--target", required=True, help="a target.json with a 'secpol' block")
    s.add_argument("-o", "--out", help="write to this file instead of stdout")
    s.set_defaults(func=_cmd_secpol)

    g = sub.add_parser("regress", help="replay the stored reproducers of a pack on a new "
                                       "build: fixed / still affected / new",
                       description="Replay the stored reproducers of an acceptance pack on a "
                                   "new build. Exit 0 fixed, 1 still affected or new, 2 "
                                   "inconclusive. A counts-only pack (private_findings: true) "
                                   "has no reproducers: regress stops before anything is built "
                                   "or sent, prints one line and exits 2; give it the owner "
                                   "bundle written beside that pack (<pack>.owner).")
    g.add_argument("--pack", help="an acceptance pack with reproducers (the earlier build); "
                                  "for a counts-only pack, its owner bundle <pack>.owner")
    g.add_argument("--target", help="the target.json of the new build (live: SDK and guest)")
    g.add_argument("--new-pack", metavar="DIR",
                   help="the pack `accept` wrote for the new build; findings in it that are "
                        "not stored ones are reported as new")
    g.add_argument("--replays", type=int, default=3, help="replays per reproducer (default 3)")
    g.add_argument("--out", metavar="DIR", help="write regress.json and REGRESS.txt here")
    g.add_argument("--from", dest="from_file", metavar="regress.json",
                   help="re-read a recorded regress.json offline (no target)")
    g.add_argument("--json", action="store_true",
                   help="print one JSON object on stdout (verdict, exit_code, reasons, one "
                        "row per stored finding); the text goes to stderr. See AGENTS.md")
    g.set_defaults(func=_cmd_regress)

    return p


def main(argv: list[str] | None = None) -> int:
    """Run one command. A setup error (a target file that is missing or not
    valid, a seed file that is not there, a build or guest command that
    failed) is one line on stderr and exit 2, not a traceback; set
    PF_TRACEBACK=1 to see the traceback."""
    import os
    import subprocess
    args = build_parser().parse_args(argv)
    if os.environ.get("PF_TRACEBACK"):
        return args.func(args)
    try:
        return args.func(args)
    except subprocess.CalledProcessError as e:
        cmd = e.cmd if isinstance(e.cmd, str) else " ".join(map(str, e.cmd))
        print(f"pathfuzz {args.cmd}: a build or guest command failed (exit {e.returncode}): "
              f"{cmd[:160]}. Is the SDK container up and the guest running "
              "(build/qemu_run.sh status)? PF_TRACEBACK=1 shows more.", file=sys.stderr)
        return 2
    except (OSError, ValueError, RuntimeError, KeyError) as e:
        # KeyError (a missing target-file key) and RuntimeError (a failed
        # container/guest command raised by cov_runner._sh) are setup errors:
        # one line and exit 2, not a traceback (P0-9).
        msg = str(e) if not isinstance(e, KeyError) else f"missing key {e}"
        print(f"pathfuzz {args.cmd}: {' '.join(msg.split())} (PF_TRACEBACK=1 shows more)",
              file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
