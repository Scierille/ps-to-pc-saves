#!/usr/bin/env python3
"""Watch Dogs (2014) — PS4 -> PC save conversion.

The save payload (starting at the "nbCF" magic) is strictly identical between
PS4 and PC. A PC .save file is:

    [616-byte PC header][payload from the PS4 .dat, offset 0x40 onwards]

The 616-byte header must come from a native PC save of the SAME file kind
(the type tag at offset 0x228 differs: 0x802 for userdata -> 1.save,
0x82 for savegame -> 2.save). Pass that PC save as the template argument.

PS4 side: each .dat file has its own 64-byte header, then the payload at
offset 0x40 (magic "nbCF"). The active slot is the one listed first in
wdccinfo_ (here: slot b -> userdata_b.dat / savegame_b.dat).

Usage:
    python3 convert_wd.py <ps4.dat> <template_pc.save> <out.save>

Example (active slot b):
    python3 convert_wd.py userdata_b.dat  1.save.template 1.save
    python3 convert_wd.py savegame_b.dat 2.save.template 2.save
"""
import struct
import sys

HEADER_SIZE = 616
PS4_PAYLOAD_OFFSET = 0x40
PAYLOAD_MAGIC = b"nbCF"


def main() -> None:
    src, template, dst = sys.argv[1], sys.argv[2], sys.argv[3]
    dat = open(src, "rb").read()
    tpl = open(template, "rb").read()

    assert dat[PS4_PAYLOAD_OFFSET:PS4_PAYLOAD_OFFSET + 4] == PAYLOAD_MAGIC, \
        "PS4 payload magic 'nbCF' not found at 0x40"
    assert len(tpl) >= HEADER_SIZE, "template PC save too small"

    header = tpl[:HEADER_SIZE]
    tag = struct.unpack_from("<I", header, 0x228)[0]
    out = header + dat[PS4_PAYLOAD_OFFSET:]

    open(dst, "wb").write(out)
    print(f"OK: {dst} ({len(out)} bytes), template type tag={tag:#x}")


if __name__ == "__main__":
    main()
