"""Every target file in targets/ yields a guard that compiles (no SDK).

The live `accept` writes `pf_guard.h` from the findings and the contracts of
the target file and builds it into the driver. A guard that does not compile
stops `accept` at exit 2 with no verdict (seen on 3 Dec 2026: the `limit_name`
"sizeof data[]" of targets/sensor_rm.json was pasted into the guard as C).

So, for every target in targets/ that has a header, this test emits the guard
the way `accept` does, from messages that break each declared `max` and
`window` contract and each length field of the header, and compiles it with a
host C compiler against the target's own header. The QNX headers the message
headers include (`devctl.h`) are stubbed in a temporary folder; the
PATHFUZZ_HOST_EXTRACT shortcut is not used, so the header is read as the
driver reads it. The compiled guard must turn down every one of those messages
and pass the valid seed. A second test does the same for every form a
`limit_name` can take (targets/README.md).

With qcc in reach (PF_GUARD_QCC=1 and build/build_in_container.sh working),
the target-file guards are also compiled with `qcc -Vgcc_ntox86_64` against
the real SDP headers.
"""

import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from pathfuzz import contracts as C  # noqa: E402
from pathfuzz import harden  # noqa: E402
from pathfuzz.extractor import extract_formats  # noqa: E402
from pathfuzz.layout import compute_layout  # noqa: E402
from pathfuzz.targetspec import load_seeds, load_target  # noqa: E402

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
CC = next((c for c in (os.environ.get("PF_GUARD_CC", "").split(":")[0] or None, "cc", "gcc",
                       "clang") if c and shutil.which(c)), None)

DEVCTL_STUB = """\
/* stub of the QNX <devctl.h> for host compiles of the generated guard */
#ifndef PF_STUB_DEVCTL_H
#define PF_STUB_DEVCTL_H
#define _DCMD_MISC 0x05
#define __DIOT(c, n, t)  ((unsigned)(((c) << 8) | (n)) | (unsigned)(sizeof(t) << 16))
#define __DIOTF(c, n, t) ((unsigned)(((c) << 8) | (n)) | (unsigned)(sizeof(t) << 16))
#define __DIOF(c, n, t)  ((unsigned)(((c) << 8) | (n)) | (unsigned)(sizeof(t) << 16))
#define __DION(c, n)     ((unsigned)(((c) << 8) | (n)))
#endif
"""


def target_files():
    return sorted(p for p in glob.glob(os.path.join(REPO, "targets", "*.json"))
                  if not p.endswith(".seeds.json"))


def layouts_of(header):
    with open(header) as fh:
        src = "\n".join(ln for ln in fh.read().splitlines() if not ln.lstrip().startswith("#"))
    return {f.name: compute_layout(f) for f in extract_formats(src)}


def seed_values(seed):
    return {k: (bytes.fromhex(v) if isinstance(v, str) else v)
            for k, v in seed["values"].items()}


def breaking_messages(layouts, seeds, contracts):
    """[(format, raw)] that break a declared max/window contract or a length
    field of the header: what a finding of `accept` would carry."""
    out = []
    for c in contracts:
        if c["kind"] in ("max", "window") and c["format"] in seeds:
            for m in C.probe_messages(c, layouts[c["format"]], seed_values(seeds[c["format"]])):
                out.append((c["format"], m["raw"]))
    for fmt, seed in seeds.items():
        lay = layouts.get(fmt)
        if lay is None:
            continue
        for fl, gov in harden._governing_fields(lay):
            unit = 1 if fl.field.role.value == "length" else gov.elem_size
            vals = seed_values(seed)
            vals[fl.field.name] = gov.size // unit + 1
            raw = lay.pack(vals)
            out.append((fmt, raw + bytes(max(0, gov.offset + gov.size + 8 - len(raw)))))
    return out


def c_bytes(b):
    return "{" + ", ".join(str(x) for x in b) + "}" if b else "{0}"


def program(header, cases):
    """A main() that sends each case through pf_guard_devctl and prints
    `<want>=<got>` per case (1 = EINVAL, 0 = EOK)."""
    body = []
    for i, (dcmd, raw, want) in enumerate(cases):
        body.append(f"    {{ static const unsigned char b[] = {c_bytes(raw)};\n"
                    f"      static unsigned char buf[4096];\n"
                    f"      memcpy(buf, b, sizeof b);\n"
                    f"      int rc = pf_guard_devctl(0x{dcmd:08x}u, buf, {len(raw)});\n"
                    f"      printf(\"{want}=%d\\n\", rc == EINVAL ? 1 : rc == EOK ? 0 : -1); }}")
    return ("#include <stdint.h>\n#include <stdio.h>\n#include <string.h>\n#include <errno.h>\n"
            "#ifndef EOK\n#define EOK 0\n#endif\n"
            f"#include \"{header}\"\n#include \"pf_guard.h\"\n"
            "int main(void) {\n" + "\n".join(body) + "\n    return 0;\n}\n")


def compile_and_run(test, header, guard_text, cases):
    with tempfile.TemporaryDirectory() as d:
        os.makedirs(os.path.join(d, "stub"))
        with open(os.path.join(d, "stub", "devctl.h"), "w") as fh:
            fh.write(DEVCTL_STUB)
        with open(os.path.join(d, "pf_guard.h"), "w") as fh:
            fh.write(guard_text)
        with open(os.path.join(d, "t.c"), "w") as fh:
            fh.write(program(header, cases))
        exe = os.path.join(d, "t")
        p = subprocess.run([CC, "-std=c11", "-Wall", "-Wextra", "-Werror", "-I",
                            os.path.join(d, "stub"), "-o", exe, os.path.join(d, "t.c")],
                           capture_output=True, text=True, cwd=d)
        test.assertEqual(p.returncode, 0, f"guard does not compile:\n{p.stderr}\n{guard_text}")
        r = subprocess.run([exe], capture_output=True, text=True)
        test.assertEqual(r.returncode, 0)
        for line in r.stdout.split():
            want, got = line.split("=")
            test.assertEqual(want, got, f"guard answer differs: {r.stdout}\n{guard_text}")


def guard_for(path):
    """(header, guard text, cases) for one target file, or None when the
    target has no header (a binary-only or third-party target: no guard)."""
    spec = load_target(path, REPO)
    if not spec.header:
        return None
    lay = layouts_of(spec.header)
    seeds = load_seeds(spec.seeds)
    dcmd_of = {fmt: 0x1000 + i for i, fmt in enumerate(sorted(lay))}
    msgs = breaking_messages(lay, seeds, spec.contracts)
    inputs = [harden.GuardInput(i, "crash", fmt, dcmd_of[fmt], raw)
              for i, (fmt, raw) in enumerate(msgs, 1)]
    g = harden.emit_guard(lay, inputs, target=spec.name, run="test", contracts=spec.contracts,
                          macros=harden.header_macros(spec.header))
    cases = [(dcmd_of[fmt], raw, 1) for fmt, raw in msgs]
    cases += [(dcmd_of[fmt], lay[fmt].pack(seed_values(s)), 0)
              for fmt, s in seeds.items() if fmt in lay]
    return spec.header, g, cases


@unittest.skipUnless(CC, "no host C compiler")
class EveryTargetGuardCompiles(unittest.TestCase):
    def test_every_target_in_targets_yields_a_compilable_guard(self):
        compiled = []
        for path in target_files():
            name = os.path.basename(path)
            with self.subTest(target=name):
                got = guard_for(path)
                if got is None:
                    with open(path) as fh:
                        self.assertNotIn("guard", json.load(fh), f"{name}: guard without header")
                    continue
                header, g, cases = got
                with open(path) as fh:
                    declared = json.load(fh).get("contracts") or []
                if any(c["kind"] in ("max", "window") for c in declared):
                    self.assertTrue(g.covered, f"{name}: no message was covered")
                compile_and_run(self, header, g.text, cases)
                compiled.append(name)
        # the three planted drivers and their twins
        self.assertGreaterEqual(len(compiled), 6, compiled)

    @unittest.skipUnless(os.environ.get("PF_GUARD_QCC") == "1", "PF_GUARD_QCC=1 not set")
    def test_every_target_guard_compiles_with_qcc(self):
        bic = os.path.join(REPO, "build", "build_in_container.sh")
        work = os.path.join(REPO, "build", "out", "guard_qcc_check")
        os.makedirs(work, exist_ok=True)
        for path in target_files():
            got = guard_for(path)
            if got is None:
                continue
            header, g, cases = got
            name = os.path.splitext(os.path.basename(path))[0]
            with self.subTest(target=name):
                gp = os.path.join(work, f"{name}_pf_guard.h")
                cp = os.path.join(work, f"{name}_t.c")
                with open(gp, "w") as fh:
                    fh.write(g.text)
                with open(cp, "w") as fh:
                    fh.write(program(header, cases).replace('"pf_guard.h"', f'"{gp}"'))
                p = subprocess.run([bic, f"qcc -Vgcc_ntox86_64 -std=gnu11 -Wall -Wextra -Werror "
                                         f"-c -o {cp[:-2]}.o {cp}"],
                                   capture_output=True, text=True)
                self.assertEqual(p.returncode, 0, p.stdout + p.stderr)


@unittest.skipUnless(CC, "no host C compiler")
class EveryLimitNameFormCompiles(unittest.TestCase):
    """Each form a `limit_name` can take, on the sensor_rm header."""

    HEADER = os.path.join(REPO, "drivers", "sensor_rm", "sensor_msg.h")

    FORMS = [
        "",                                  # no name: the number
        "sizeof data[]", "sizeof data", "sizeof(data)", "sizeof (data[])", "sizeof(m->data)",
        "SENSOR_RING_SAMPLES",               # a macro of the header (value 16: a window limit)
        "NOT_IN_THE_HEADER",                 # an identifier the header does not define
        "64", "the 64-byte data buffer", 'odd */ "text" \\ here', "sizeof data[] + 1",
    ]

    def _one(self, contract, raw, fmt):
        lay = layouts_of(self.HEADER)
        dc = 0x80500551
        g = harden.emit_guard(lay, [harden.GuardInput(1, "crash", fmt, dc, raw)],
                              target="t */ x", run="r", contracts=[contract],
                              macros=harden.header_macros(self.HEADER))
        self.assertEqual(g.covered, [1])
        seed = {"sensor_config": {"type": 21315, "version": 1, "dcmd": 0, "nbytes": 4,
                                  "zero": 0, "data": b"\x01\x02\x03\x04"},
                "sensor_read": {"sample_offset": 0, "sample_count": 1, "sample_size": 4,
                                "reserved": 0}}[fmt]
        compile_and_run(self, self.HEADER, g.text,
                        [(dc, raw, 1), (dc, lay[fmt].pack(seed), 0)])
        return g.text

    def test_max_with_every_limit_name_form(self):
        lay = layouts_of(self.HEADER)["sensor_config"]
        raw = lay.pack({"type": 21315, "version": 1, "nbytes": 65}) + bytes(70)
        for form in self.FORMS:
            limit = 16 if form == "SENSOR_RING_SAMPLES" else 64
            with self.subTest(limit_name=form):
                c = {"format": "sensor_config", "kind": "max", "field": "nbytes",
                     "limit": limit, "limit_name": form}
                if limit == 16:
                    raw16 = lay.pack({"type": 21315, "version": 1, "nbytes": 17}) + bytes(70)
                    text = self._one(c, raw16, "sensor_config")
                else:
                    text = self._one(c, raw, "sensor_config")
                if form.startswith("sizeof") and "+" not in form:
                    self.assertIn("_Static_assert(sizeof(", text)
                if form == "SENSOR_RING_SAMPLES":
                    self.assertIn("_Static_assert(SENSOR_RING_SAMPLES == 16", text)
                    self.assertIn("m->nbytes > SENSOR_RING_SAMPLES", text)

    def test_window_with_every_limit_name_form(self):
        lay = layouts_of(self.HEADER)["sensor_read"]
        raw = lay.pack({"sample_offset": 16, "sample_count": 1, "sample_size": 4})
        for form in self.FORMS:
            if form.startswith("sizeof"):
                continue      # sensor_read has no array; a sizeof form is tested on max
            with self.subTest(limit_name=form):
                c = {"format": "sensor_read", "kind": "window", "offset": "sample_offset",
                     "length": "sample_count", "limit": 16, "limit_name": form}
                self._one(c, raw, "sensor_read")

    def test_sizeof_form_that_disagrees_with_the_header_is_named(self):
        lay = layouts_of(self.HEADER)
        raw = lay["sensor_config"].pack({"type": 21315, "version": 1, "nbytes": 65}) + bytes(70)
        c = {"format": "sensor_config", "kind": "max", "field": "nbytes",
             "limit": 63, "limit_name": "sizeof data[]"}
        with self.assertRaisesRegex(ValueError, "sizeof data.* 64"):
            harden.emit_guard(lay, [harden.GuardInput(1, "crash", "sensor_config", 1, raw)],
                              contracts=[c])


if __name__ == "__main__":
    unittest.main()
