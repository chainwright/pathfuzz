"""Layout, devctl-code evaluation and one-field generation (no SDK needed).

The same layout is also checked against the real compiler during the spike
(_Static_assert file compiled with qcc); these tests pin the host-side maths.
"""
import os
import struct
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from pathfuzz.campaign import Generator  # noqa: E402
from pathfuzz.extractor import extract_formats  # noqa: E402
from pathfuzz.layout import compute_layout, eval_dcmd, parse_dcmd_defs  # noqa: E402

HDR = """
struct sensor_config {
    uint16_t type; uint16_t version; uint32_t dcmd; uint32_t nbytes;
    uint32_t zero; uint8_t data[64];
};
struct sensor_read {
    uint32_t sample_offset; uint32_t sample_count; uint32_t sample_size; uint32_t reserved;
};
struct padded { uint8_t a; uint32_t b; uint16_t c; };
"""

# What qcc -E produces for __DIOT/__DIOTF (copied from the 11.11 spike output).
DCMD_I = """
# 1 "x.c"
unsigned pf_dcmd_config = (int)((unsigned)(sizeof( struct sensor_config )<<16)
  + ((unsigned)(0x05)<<8) + (unsigned)( 0x51 ) + (unsigned)(0x80000000)) ;
unsigned pf_dcmd_read = (int)((unsigned)(sizeof( struct sensor_read )<<16)
  + ((unsigned)(0x05)<<8) + (unsigned)( 0x52 ) + (unsigned)((0x80000000 | 0x40000000))) ;
"""


class LayoutTests(unittest.TestCase):
    def setUp(self):
        self.lay = {f.name: compute_layout(f) for f in extract_formats(HDR)}

    def test_sizes_and_offsets(self):
        c = self.lay["sensor_config"]
        self.assertEqual(c.size, 80)
        self.assertEqual(c.field("nbytes").offset, 8)
        self.assertEqual(c.field("data").offset, 16)
        self.assertEqual(self.lay["sensor_read"].size, 16)

    def test_natural_alignment_padding(self):
        p = self.lay["padded"]
        self.assertEqual(p.field("b").offset, 4)
        self.assertEqual(p.field("c").offset, 8)
        self.assertEqual(p.size, 12)

    def test_pack_little_endian_and_mask(self):
        raw = self.lay["sensor_config"].pack({"type": 0x5343, "nbytes": 0x1FFFFFFFF,
                                              "data": b"\x01\x02"})
        self.assertEqual(len(raw), 80)
        self.assertEqual(raw[:2], b"\x43\x53")
        self.assertEqual(struct.unpack_from("<I", raw, 8)[0], 0xFFFFFFFF)
        self.assertEqual(raw[16:18], b"\x01\x02")

    def test_dcmd_from_expanded_macros(self):
        d = {k: eval_dcmd(v, self.lay) for k, v in parse_dcmd_defs(DCMD_I).items()}
        self.assertEqual(d, {"config": 0x80500551, "read": 0xC0100552})

    def test_dcmd_rejects_unexpected_tokens(self):
        with self.assertRaises(ValueError):
            eval_dcmd("__import__('os')", self.lay)


class GeneratorTests(unittest.TestCase):
    def test_each_candidate_changes_exactly_one_field(self):
        lay = compute_layout(extract_formats(HDR)[0])
        seed = {"type": 0x5343, "version": 1, "nbytes": 4, "zero": 0, "data": b"\1\2\3\4"}
        base = lay.pack(seed)
        cands = list(Generator().candidates(lay, seed, 0x80500551))
        self.assertTrue(cands)
        for m in cands:
            self.assertEqual(len(m.raw), len(base))
            changed = {fl.field.name for fl in lay.fields
                       if m.raw[fl.offset:fl.offset + fl.size] != base[fl.offset:fl.offset + fl.size]}
            self.assertEqual(len(changed), 1, m.mutation)
        # the length field is tried first, starting at the governed region's size + 1
        self.assertTrue(cands[0].mutation.startswith("nbytes(length)=0x41"))


if __name__ == "__main__":
    unittest.main()
