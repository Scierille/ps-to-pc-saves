#!/usr/bin/env python3
"""The Surge (2016) — PS4 -> PC save conversion.

The payload (zlib stream) is strictly identical between PS4 and PC.
Only 2 header bytes change between platforms:
  - offset 0x40: 0x01 (PS4) -> 0x00 (PC)
  - offset 0x4C: 0x00 (PS4) -> 0x01 (PC)

Usage: python3 convert_surge.py <ps4_save.sav> <pc_output.sav>
"""
import struct
import sys
import zlib

MAGIC = 0x535AB2FF  # sdbm("TheSurge-SaveGame")


def sdbm(data: bytes) -> int:
    h = 0
    for c in data:
        h = (c + (h << 6) + (h << 16) - h) & 0xFFFFFFFF
    return h


def main() -> None:
    src, dst = sys.argv[1], sys.argv[2]
    data = bytearray(open(src, "rb").read())

    magic, content_sdbm = struct.unpack_from("<II", data, 0x00)
    assert magic == MAGIC, f"unexpected magic: {magic:#x}"
    comp_size, decomp_size = struct.unpack_from("<II", data, 0x5C)
    payload = zlib.decompress(bytes(data[0x64 : 0x64 + comp_size]))
    assert len(payload) == decomp_size, "inconsistent decompressed size"
    assert sdbm(payload) == content_sdbm, "invalid content checksum"

    data[0x40] = 0x00  # platform flag: PC
    data[0x4C] = 0x01  # platform flag: PC

    open(dst, "wb").write(bytes(data))
    print(f"OK: {dst} ({len(data)} bytes), level sdbm={struct.unpack_from('<I', data, 0x44)[0]:#x}")


if __name__ == "__main__":
    main()
