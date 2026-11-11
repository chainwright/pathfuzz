"""Unit tests for the header-to-message-format extractor.

Run: python3 -m unittest discover -s tests -v   (from the repo root)
or:  make test
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from pathfuzz.extractor import (  # noqa: E402
    Role,
    extract_formats,
    extract_from_file,
)

FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "sensor_msg.h")


def fmt_by_name(formats, name):
    for f in formats:
        if f.name == name:
            return f
    raise AssertionError(f"format {name!r} not found in {[f.name for f in formats]}")


def role_of(fmt, field_name):
    for f in fmt.fields:
        if f.name == field_name:
            return f.role
    raise AssertionError(f"field {field_name!r} not in {fmt.name}")


class TestExtractFixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.formats = extract_from_file(FIXTURE)

    def test_all_four_formats_found(self):
        names = {f.name for f in self.formats}
        self.assertEqual(
            names,
            {"_sensor_devctl", "_sensor_write", "sensor_read_t", "_sensor_map"},
        )

    def test_devctl_field_roles(self):
        fmt = fmt_by_name(self.formats, "_sensor_devctl")
        self.assertIs(role_of(fmt, "type"), Role.SUBTYPE)
        self.assertIs(role_of(fmt, "dcmd"), Role.SUBTYPE)
        self.assertIs(role_of(fmt, "combine_len"), Role.LENGTH)
        self.assertIs(role_of(fmt, "nbytes"), Role.LENGTH)
        self.assertIs(role_of(fmt, "zero"), Role.RESERVED)
        self.assertIs(role_of(fmt, "data"), Role.PAYLOAD)

    def test_write_offset_not_mislabelled_as_length(self):
        fmt = fmt_by_name(self.formats, "_sensor_write")
        self.assertIs(role_of(fmt, "xoffset"), Role.OFFSET)
        self.assertIs(role_of(fmt, "nbytes"), Role.LENGTH)
        self.assertIs(role_of(fmt, "reserved"), Role.RESERVED)
        self.assertIs(role_of(fmt, "payload"), Role.PAYLOAD)

    def test_count_and_scalar(self):
        fmt = fmt_by_name(self.formats, "sensor_read_t")
        self.assertIs(role_of(fmt, "sample_count"), Role.COUNT)
        self.assertIs(role_of(fmt, "sample_size"), Role.LENGTH)
        self.assertIs(role_of(fmt, "gain"), Role.SCALAR)
        self.assertIs(role_of(fmt, "samples"), Role.PAYLOAD)

    def test_pointer_detected(self):
        fmt = fmt_by_name(self.formats, "_sensor_map")
        self.assertIs(role_of(fmt, "base"), Role.POINTER)
        self.assertIs(role_of(fmt, "length"), Role.LENGTH)
        self.assertIs(role_of(fmt, "flags"), Role.SCALAR)

    def test_array_length_recorded(self):
        fmt = fmt_by_name(self.formats, "_sensor_devctl")
        data = next(f for f in fmt.fields if f.name == "data")
        self.assertTrue(data.is_array)
        self.assertEqual(data.array_len, 64)

    def test_length_links_to_payload(self):
        # nbytes should be inferred to describe the trailing data[] region.
        fmt = fmt_by_name(self.formats, "_sensor_devctl")
        nbytes = next(f for f in fmt.fields if f.name == "nbytes")
        self.assertIsNotNone(nbytes.describes_index)
        self.assertEqual(fmt.fields[nbytes.describes_index].name, "data")

    def test_length_fields_helper(self):
        fmt = fmt_by_name(self.formats, "_sensor_devctl")
        lens = {f.name for f in fmt.length_fields}
        self.assertEqual(lens, {"combine_len", "nbytes"})


class TestExtractInline(unittest.TestCase):
    def test_minimal_struct(self):
        src = "struct m { uint32_t len; uint8_t buf[16]; };"
        formats = extract_formats(src)
        self.assertEqual(len(formats), 1)
        fmt = formats[0]
        self.assertEqual(fmt.name, "m")
        self.assertIs(role_of(fmt, "len"), Role.LENGTH)
        self.assertIs(role_of(fmt, "buf"), Role.PAYLOAD)

    def test_as_dict_roundtrip_shape(self):
        src = "struct m { uint32_t nbytes; };"
        d = extract_formats(src)[0].as_dict()
        self.assertEqual(d["name"], "m")
        self.assertEqual(d["fields"][0]["role"], "length")


if __name__ == "__main__":
    unittest.main(verbosity=2)
