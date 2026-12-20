#!/usr/bin/env python3
"""Convert validated Zombie Army 4: Dead War PS4 saves to PC slot files.

Validated mapping:
  Save00 (profile/progression) -> slot0.sav and slot1.sav
  Save03 (checkpoint)          -> slot3.sav

Both inputs are required. Injecting Save03 alone did not restore the PS4
progression through the game's Resume command. Save04 has not been validated
and is intentionally not handled by this converter.

The validated transformation is a direct byte copy. This script validates the
container, the recovered profile/checkpoint structures, and the checksum before
writing anything. Input files are never modified.

Usage:
    python3 za4conv.py Save00 Save03 OUTPUT_DIR
    python3 za4conv.py Save00 Save03 OUTPUT_DIR --force

--force allows existing output files to be replaced. Use a new output directory
by default, and back up the live PC save directory before any manual injection.
"""

import argparse
import hashlib
import os
import struct
import sys
import tempfile
from pathlib import Path

FILE_SIZE = 0xA00000
DATA_END = 0x9FFFFC
TRAILER_XOR = 0x312E3031
PROFILE_MAGIC = 0x00030D57
CHECKPOINT_MAGIC = b"Asura   "
CPNF_VERSION = 0x23
MAX_CHUNKS = 100000

KNOWN_CHUNK_TAGS = {
    b"cpnf", b"SMGM", b"ENTI", b"DYMG", b"DLIG", b"SMXG",
    b"ADAG", b"ATIG", b"AITG", b"inpt", b"rwrd", b"aisd",
    b"codi", b"spwn", b"area",
}


class SaveFormatError(ValueError):
    """Raised when an input does not match the validated save format."""


def require(condition, message):
    if not condition:
        raise SaveFormatError(message)


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def check_file_size(data, kind):
    require(len(data) == FILE_SIZE,
            f"{kind}: expected {FILE_SIZE:#x} bytes, got {len(data):#x}")


def need(data, offset, size, label):
    require(offset >= 0 and size >= 0 and offset + size <= DATA_END,
            f"{label}: range {offset:#x}+{size:#x} exceeds data end {DATA_END:#x}")


def u32(data, offset, label):
    need(data, offset, 4, label)
    return struct.unpack_from("<I", data, offset)[0]


def validate_checksum(data, kind):
    value = 0x9E3779B9
    for byte in data[:DATA_END]:
        value = (value * 31 + byte) & 0xFFFFFFFF
    stored = struct.unpack_from("<I", data, DATA_END)[0]
    require(stored in (value, value ^ TRAILER_XOR),
            f"{kind}: checksum mismatch (computed {value:#010x}, stored {stored:#010x})")
    return value, stored


def validate_profile(data):
    """Validate the recovered profile header and first two sections."""
    check_file_size(data, "profile")
    validate_checksum(data, "profile")
    require(u32(data, 0x00, "profile magic") == PROFILE_MAGIC,
            "profile: bad magic")
    require(u32(data, 0x04, "profile marker") == 0x72,
            "profile: unsupported marker")
    require(data[8] == 1 and data[9] == 0,
            "profile: unsupported version bytes")
    require(u32(data, 0x0A, "profile version") == 3,
            "profile: unsupported version")

    offset = 0x0E
    record_keys = []
    for index in range(30):
        mode = u32(data, offset, f"record {index} mode")
        key = u32(data, offset + 4, f"record {index} key")
        record_keys.append((mode, key))
        offset += 8

        need(data, offset, 1, f"record {index} valid flag")
        offset += 1
        offset += 4  # difficulty hash
        constant = u32(data, offset, f"record {index} constant")
        offset += 4
        require(constant == 4, f"record {index}: expected constant 4")
        need(data, offset, 5, f"record {index} flags")
        offset += 5  # four flag bytes and one extra byte

        for group in range(3):
            count = u32(data, offset, f"record {index} group {group} count")
            offset += 4
            need(data, offset, count * 16, f"record {index} group {group} entries")
            offset += count * 16

    first_section_end = offset
    marker = u32(data, offset, "profile section marker")
    offset += 4
    require(marker == 2, f"profile: expected section marker 2, got {marker}")

    # Four records containing five little-endian uint32 values each.
    need(data, offset, 4 * 5 * 4, "profile second-section records")
    offset += 4 * 5 * 4
    constant = u32(data, offset, "profile second-section constant")
    offset += 4
    require(constant == 4, "profile: bad second-section constant")
    need(data, offset, 4, "profile second-section flags")
    offset += 4
    entry_count = u32(data, offset, "profile second-section entry count")
    offset += 4
    require(entry_count == 78,
            f"profile: expected 78 second-section entries, got {entry_count}")
    need(data, offset, entry_count * 6, "profile second-section entries")
    offset += entry_count * 6

    return {
        "record_keys": record_keys,
        "first_section_end": first_section_end,
        "second_section_end": offset,
    }


def validate_checkpoint(data):
    """Validate the Asura chunk stream and its zero padding."""
    check_file_size(data, "checkpoint")
    validate_checksum(data, "checkpoint")
    require(data[:8] == CHECKPOINT_MAGIC, "checkpoint: bad Asura magic")

    offset = 8
    tag_counts = {}
    first_tag = None
    for _ in range(MAX_CHUNKS):
        need(data, offset, 8, "checkpoint chunk header")
        tag = data[offset:offset + 4]
        size = u32(data, offset + 4, "checkpoint chunk size")
        if tag == b"\0\0\0\0" and size == 0:
            require(not any(data[offset:DATA_END]),
                    "checkpoint: non-zero data found in padding")
            break

        require(size >= 8, f"checkpoint: invalid chunk size {size} at {offset:#x}")
        need(data, offset, size, "checkpoint chunk")
        require(tag in KNOWN_CHUNK_TAGS,
                f"checkpoint: unvalidated chunk tag {tag!r} at {offset:#x}")
        if first_tag is None:
            require(tag == b"cpnf", "checkpoint: first chunk is not cpnf")
            require(size >= 0x14, "checkpoint: cpnf chunk is too small")
            version = u32(data, offset + 8, "cpnf version")
            require(version == CPNF_VERSION,
                    f"checkpoint: unsupported cpnf version {version:#x}")
            first_tag = tag
        tag_counts[tag] = tag_counts.get(tag, 0) + 1
        offset += size
    else:
        raise SaveFormatError(f"checkpoint: more than {MAX_CHUNKS} chunks")

    require(first_tag is not None, "checkpoint: no chunks found")
    return {
        "chunk_count": sum(tag_counts.values()),
        "data_end": offset,
        "tag_counts": tag_counts,
    }


def write_outputs(output_dir, outputs, force):
    output_dir.mkdir(parents=True, exist_ok=True)
    destinations = {name: output_dir / name for name in outputs}
    if not force:
        for name, destination in destinations.items():
            require(not destination.exists(),
                    f"output exists: {destination} (use --force to replace it)")

    temporary = {}
    try:
        for name, data in outputs.items():
            with tempfile.NamedTemporaryFile(
                    prefix=name + ".", suffix=".tmp",
                    dir=output_dir, delete=False) as handle:
                handle.write(data)
                temp_path = Path(handle.name)
            temporary[name] = temp_path
            os.chmod(temp_path, 0o644)
            require(sha256(temp_path.read_bytes()) == sha256(data),
                    f"temporary output mismatch for {name}")

        for name, temp_path in temporary.items():
            os.replace(temp_path, destinations[name])
    finally:
        for temp_path in temporary.values():
            if temp_path.exists():
                temp_path.unlink()

    for name, data in outputs.items():
        require(sha256(destinations[name].read_bytes()) == sha256(data),
                f"output verification failed for {name}")
    return destinations


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", type=Path, help="decrypted PS4 Save00 file")
    parser.add_argument("checkpoint", type=Path, help="decrypted PS4 Save03 file")
    parser.add_argument("output_dir", type=Path)
    parser.add_argument("--force", action="store_true",
                        help="replace existing output files")
    args = parser.parse_args()

    try:
        profile = args.profile.read_bytes()
        checkpoint = args.checkpoint.read_bytes()
        profile_info = validate_profile(profile)
        checkpoint_info = validate_checkpoint(checkpoint)
        outputs = {
            "slot0.sav": profile,
            "slot1.sav": profile,
            "slot3.sav": checkpoint,
        }
        input_paths = {args.profile.resolve(), args.checkpoint.resolve()}
        output_paths = {(args.output_dir / name).resolve() for name in outputs}
        require(input_paths.isdisjoint(output_paths),
                "refusing to overwrite an input file")
        destinations = write_outputs(args.output_dir, outputs, args.force)
    except (OSError, SaveFormatError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1

    print(f"Profile valid: 30 records, first section end "
          f"{profile_info['first_section_end']:#x}, second section end "
          f"{profile_info['second_section_end']:#x}")
    print(f"Checkpoint valid: {checkpoint_info['chunk_count']} chunks, "
          f"data end {checkpoint_info['data_end']:#x}")
    for name, destination in destinations.items():
        data = destination.read_bytes()
        print(f"{name}: {len(data)} bytes, sha256={sha256(data)} -> {destination}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
