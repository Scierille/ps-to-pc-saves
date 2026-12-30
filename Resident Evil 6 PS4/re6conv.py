#!/usr/bin/env python3
"""Convert the documented RE6 PS4 save layout to the PC Steam layout.

Usage:
    python3 re6conv.py <ps4-savedata.bin> <native-pc-reference.bin> <output.bin>

The PS4 input is the complete decrypted savedata.bin, including its 0x28-byte
outer wrapper. The native PC reference supplies the fixed-size header and the
machine/account tag required by the PC game. The output path must not exist.
"""

import hashlib
import struct
import sys

PS4_OUTER_SIZE = 0x28
PS4_INNER_SIZE = 0x7000
PS4_HEADER_SIZE = 0x10
PS4_BLOCK1_SIZE = 0x5500
PS4_MAGIC = 0x12071800

PC_SIZE = 0x99F8
PC_HEADER_SIZE = 0x20
PC_BLOCK1_SIZE = 0x7EE8
PC_MAGIC = 0x12071801
CHECKSUM_BODY_OFFSET = 0x18

BLOCK2_SIZE = 0x1AF0
PS4_BLOCK2_OFFSET = PS4_INNER_SIZE - BLOCK2_SIZE
PC_BLOCK2_OFFSET = PC_HEADER_SIZE + PC_BLOCK1_SIZE
PC_TAIL_OFFSET = PC_HEADER_SIZE + PS4_BLOCK1_SIZE
LOADOUT_SIZE = 8 * 112


def u32(data, offset):
    return struct.unpack_from("<I", data, offset)[0]


def put_u32(data, offset, value):
    struct.pack_into("<I", data, offset, value)


def word_sum(data, offset=CHECKSUM_BODY_OFFSET):
    if (len(data) - offset) % 4:
        raise ValueError("checksum body is not aligned to 4 bytes")
    total = 0
    for pos in range(offset, len(data), 4):
        total = (total + u32(data, pos)) & 0xFFFFFFFF
    return total


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def parse_ps4(data):
    if len(data) != PS4_OUTER_SIZE + PS4_INNER_SIZE:
        raise ValueError(f"unexpected PS4 file size {len(data):#x}")
    if u32(data, 0x20) != PS4_INNER_SIZE:
        raise ValueError("PS4 outer header does not declare the expected inner size")

    inner = data[PS4_OUTER_SIZE:]
    if u32(inner, 0) != PS4_MAGIC:
        raise ValueError(f"unexpected PS4 inner magic {u32(inner, 0):#x}")
    if u32(inner, 4) != len(inner):
        raise ValueError("PS4 inner size field does not match the payload")
    if u32(inner, 8) != word_sum(inner, PS4_HEADER_SIZE):
        raise ValueError("PS4 inner checksum mismatch")
    if PS4_BLOCK2_OFFSET != PS4_HEADER_SIZE + PS4_BLOCK1_SIZE:
        raise ValueError("invalid PS4 block constants")
    return inner


def parse_pc_reference(data):
    if len(data) != PC_SIZE:
        raise ValueError(f"unexpected PC reference size {len(data):#x}")
    if u32(data, 0) != PC_MAGIC:
        raise ValueError(f"unexpected PC magic {u32(data, 0):#x}")
    if u32(data, 4) != PC_SIZE:
        raise ValueError("PC reference does not declare the fixed PC size")
    if u32(data, 8) != word_sum(data):
        raise ValueError("PC reference checksum mismatch")
    if any(data[0x18:PC_HEADER_SIZE]):
        raise ValueError("nonzero PC reserved header bytes are not supported")
    if word_sum(data, PC_HEADER_SIZE) != u32(data, 8):
        raise ValueError("PC runtime and editor checksum ranges differ")
    return data


def convert(ps4_data, reference_data):
    inner = parse_ps4(ps4_data)
    reference = parse_pc_reference(reference_data)

    source_block1 = inner[PS4_HEADER_SIZE:PS4_BLOCK2_OFFSET]
    source_block2 = inner[PS4_BLOCK2_OFFSET:]
    reference_tail = reference[PC_TAIL_OFFSET:PC_BLOCK2_OFFSET]
    if len(source_block1) != PS4_BLOCK1_SIZE:
        raise ValueError("invalid PS4 block1 length")
    if len(source_block2) != BLOCK2_SIZE:
        raise ValueError("invalid PS4 block2 length")
    if len(reference_tail) != PC_BLOCK1_SIZE - PS4_BLOCK1_SIZE:
        raise ValueError("invalid PC tail length")

    output = bytearray(reference[:PC_HEADER_SIZE])
    output += source_block1
    output += reference_tail
    output += source_block2
    if len(output) != PC_SIZE:
        raise ValueError(f"internal error: output size is {len(output):#x}")

    put_u32(output, 4, len(output))
    put_u32(output, 8, word_sum(output))
    validate_output(output, inner, reference)
    return bytes(output)


def validate_output(output, inner, reference):
    if u32(output, 0) != PC_MAGIC or u32(output, 4) != PC_SIZE:
        raise ValueError("output PC header is invalid")
    if u32(output, 8) != word_sum(output):
        raise ValueError("output editor checksum mismatch")
    if u32(output, 8) != word_sum(output, PC_HEADER_SIZE):
        raise ValueError("output runtime checksum mismatch")
    if output[0x10:PC_HEADER_SIZE] != reference[0x10:PC_HEADER_SIZE]:
        raise ValueError("output did not preserve the PC machine tag and reserved bytes")
    if output[PC_HEADER_SIZE:PC_TAIL_OFFSET] != inner[PS4_HEADER_SIZE:PS4_BLOCK2_OFFSET]:
        raise ValueError("output block1 does not match the PS4 source")
    if output[PC_TAIL_OFFSET:PC_BLOCK2_OFFSET] != reference[PC_TAIL_OFFSET:PC_BLOCK2_OFFSET]:
        raise ValueError("output did not preserve the native PC tail")
    if output[PC_BLOCK2_OFFSET:] != inner[PS4_BLOCK2_OFFSET:]:
        raise ValueError("output block2 does not match the PS4 source")

    # Semantic anchors validated against the genuine PC editor and executable.
    if output[0x20:0x34] != inner[0x10:0x24]:
        raise ValueError("timestamp mapping self-check failed")
    if u32(output, 0x70C) != u32(inner, 0x6FC):
        raise ValueError("skill-points mapping self-check failed")
    if output[0x780:0x78C] != inner[0x770:0x77C]:
        raise ValueError("campaign-skills mapping self-check failed")
    if u32(output, 0x7F20) != u32(inner, 0x5528):
        raise ValueError("last-stage mapping self-check failed")
    if output[0x84EC:0x84EC + LOADOUT_SIZE] != inner[0x5AF4:0x5AF4 + LOADOUT_SIZE]:
        raise ValueError("loadout mapping self-check failed")


def main():
    if len(sys.argv) != 4:
        print("usage: python3 re6conv.py <ps4-savedata.bin> <native-pc-reference.bin> <output.bin>", file=sys.stderr)
        return 2
    source_path, reference_path, output_path = sys.argv[1:]
    with open(source_path, "rb") as handle:
        source = handle.read()
    with open(reference_path, "rb") as handle:
        reference = handle.read()
    output = convert(source, reference)
    with open(output_path, "xb") as handle:
        handle.write(output)
    print(f"source sha256:    {sha256(source)}")
    print(f"reference sha256: {sha256(reference)}")
    print(f"output sha256:    {sha256(output)}")
    print(f"output size:      {len(output):#x}")
    print(f"checksum:         {u32(output, 8):#010x}")
    print(f"skill points:     {u32(output, 0x70C)}")
    print(f"last campaign:    {u32(output, 0x7F0C)}")
    print(f"last stage:       {u32(output, 0x7F20)}")
    print(f"wrote:            {output_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
