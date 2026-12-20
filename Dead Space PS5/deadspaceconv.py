#!/usr/bin/env python3
"""Convert Dead Space (2023) decrypted PS5 saves to the PC FBCHUNKS container.

The converter validates every source checksum before writing anything. It keeps
the metadata and the first CRC-validated data payload, removes the PS5 chunk
wrapper, and rebuilds the PC container. Unreferenced trailing bytes are reported
but not copied to the candidate PC save.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
import zlib
from dataclasses import dataclass
from pathlib import Path

CRC_SEED = 0x12345678
RAW_HEADER_SIZE = 0x10
PC_HEADER_SIZE = 0x12
PC_MAGIC = b"FBCHUNKS"
PC_VERSION = 1
DEFAULT_FILES = (
    "AS-000.sav",
    "AS-001.sav",
    "AS-002.sav",
    "SG01-01.sav",
    "NGP1-0.ngp",
    "SaveSlots",
    "ProfileOptions",
)


class FormatError(ValueError):
    """Raised when a save does not match the validated container layout."""


@dataclass
class RawSave:
    metadata: bytes
    metadata_crc: int
    metadata_crc_tail_cut: int
    payload: bytes
    trailing: bytes
    chunk_header_size: int
    chunk_version: int
    chunk_data_size: int
    file_id: bytes


def u32le(data: bytes, offset: int) -> int:
    return struct.unpack_from("<I", data, offset)[0]


def save_crc(data: bytes) -> int:
    """CRC-32 used by the Frostbite save container."""
    return zlib.crc32(data, CRC_SEED) & 0xFFFFFFFF


def sha1(data: bytes) -> str:
    return hashlib.sha1(data).hexdigest()


def matching_crc_tail_cut(block: bytes, stored_crc: int) -> int:
    """Find trailing padding excluded from a metadata CRC."""
    matches = [
        cut
        for cut in range(0, min(4, len(block)) + 1)
        if save_crc(block[: len(block) - cut]) == stored_crc
    ]
    if len(matches) != 1:
        raise FormatError(
            f"metadata CRC mismatch or ambiguity: matches={matches}, "
            f"stored={stored_crc:#010x}"
        )
    return matches[0]


def parse_raw_save(data: bytes) -> RawSave:
    if len(data) < RAW_HEADER_SIZE + 4:
        raise FormatError("file is too small for the PS5 header")

    meta_size = u32le(data, 0x00)
    id_length = u32le(data, 0x04)
    if id_length != 8:
        raise FormatError(f"unexpected PS5 ID length: {id_length}")
    if meta_size < 4 or RAW_HEADER_SIZE + meta_size > len(data):
        raise FormatError(f"invalid PS5 metadata size: {meta_size}")

    file_id = data[0x08:0x10]
    metadata_crc = u32le(data, 0x10)
    metadata = data[0x14 : RAW_HEADER_SIZE + meta_size]
    metadata_tail_cut = matching_crc_tail_cut(metadata, metadata_crc)

    section = RAW_HEADER_SIZE + meta_size
    candidates: list[tuple[int, int, int, bytes, bytes]] = []

    # Observed chunk headers are 37 bytes, or 45 bytes when the eight-byte
    # "SaveData" name is present. CRC validation selects the correct layout.
    for header_size in (37, 45):
        if section + header_size > len(data):
            continue
        if u32le(data, section + 0x04) != 8:
            continue
        if data[section + 0x08 : section + 0x10] != file_id:
            continue

        if header_size == 37:
            flag_offset = 0x10
            size_offset = 0x11
            second_id_offset = 0x19
            crc_offset = 0x21
        else:
            flag_offset = 0x18
            size_offset = 0x19
            second_id_offset = 0x21
            crc_offset = 0x29

        if data[section + flag_offset] != 0:
            continue
        if u32le(data, section + size_offset + 0x04) != 8:
            continue
        if data[
            section + second_id_offset : section + second_id_offset + 8
        ] != file_id:
            continue

        chunk_data_size = u32le(data, section + size_offset)
        if chunk_data_size < 4:
            continue
        payload_start = section + header_size
        payload_end = payload_start + chunk_data_size - 4
        if payload_end > len(data):
            continue

        payload = data[payload_start:payload_end]
        stored_crc = u32le(data, section + crc_offset)
        if save_crc(payload) != stored_crc:
            continue

        chunk_version = u32le(data, section)
        candidates.append(
            (
                header_size,
                chunk_version,
                chunk_data_size,
                payload,
                data[payload_end:],
            )
        )

    if len(candidates) != 1:
        raise FormatError(
            f"expected one CRC-valid PS5 chunk, found {len(candidates)}"
        )

    header_size, version, chunk_data_size, payload, trailing = candidates[0]
    return RawSave(
        metadata=metadata,
        metadata_crc=metadata_crc,
        metadata_crc_tail_cut=metadata_tail_cut,
        payload=payload,
        trailing=trailing,
        chunk_header_size=header_size,
        chunk_version=version,
        chunk_data_size=chunk_data_size,
        file_id=file_id,
    )


def build_pc_save(raw: RawSave) -> bytes:
    meta_size = 4 + len(raw.metadata)
    data_size = 4 + len(raw.payload)
    header = b"".join(
        (
            PC_MAGIC,
            struct.pack("<H", PC_VERSION),
            struct.pack("<I", meta_size),
            struct.pack("<I", data_size),
            struct.pack("<I", raw.metadata_crc),
        )
    )
    result = b"".join(
        (
            header,
            raw.metadata,
            struct.pack("<I", save_crc(raw.payload)),
            raw.payload,
        )
    )
    if len(result) != PC_HEADER_SIZE + meta_size + data_size:
        raise AssertionError("internal PC container size mismatch")
    return result


def validate_pc_save(data: bytes) -> dict[str, int]:
    if len(data) < PC_HEADER_SIZE + 8 or data[:8] != PC_MAGIC:
        raise FormatError("invalid PC FBCHUNKS magic")
    if struct.unpack_from("<H", data, 0x08)[0] != PC_VERSION:
        raise FormatError("unsupported PC FBCHUNKS version")

    meta_size = u32le(data, 0x0A)
    data_size = u32le(data, 0x0E)
    if meta_size < 4 or data_size < 4:
        raise FormatError("invalid PC block size")
    if len(data) != PC_HEADER_SIZE + meta_size + data_size:
        raise FormatError("PC file size does not match its block sizes")

    metadata = data[0x16 : PC_HEADER_SIZE + meta_size]
    metadata_crc = u32le(data, 0x12)
    metadata_tail_cut = matching_crc_tail_cut(metadata, metadata_crc)

    data_crc_offset = PC_HEADER_SIZE + meta_size
    payload_start = data_crc_offset + 4
    payload = data[payload_start:]
    if len(payload) != data_size - 4:
        raise FormatError("PC payload length mismatch")
    if save_crc(payload) != u32le(data, data_crc_offset):
        raise FormatError("PC data CRC mismatch")

    return {
        "meta_size": meta_size,
        "data_size": data_size,
        "payload_size": len(payload),
        "metadata_crc_tail_cut": metadata_tail_cut,
    }


def convert_file(source: Path, destination: Path) -> dict[str, object]:
    source_data = source.read_bytes()
    raw = parse_raw_save(source_data)
    converted = build_pc_save(raw)
    pc_info = validate_pc_save(converted)

    if converted[0x16 : 0x16 + len(raw.metadata)] != raw.metadata:
        raise AssertionError("metadata changed during conversion")
    if converted[-len(raw.payload) :] != raw.payload:
        raise AssertionError("payload changed during conversion")

    destination.write_bytes(converted)
    return {
        "file": source.name,
        "source_size": len(source_data),
        "source_sha1": sha1(source_data),
        "file_id": raw.file_id.hex(),
        "chunk_version": raw.chunk_version,
        "chunk_header_size": raw.chunk_header_size,
        "chunk_data_size": raw.chunk_data_size,
        "payload_size": len(raw.payload),
        "payload_sha1": sha1(raw.payload),
        "ignored_trailing_size": len(raw.trailing),
        "ignored_trailing_sha1": sha1(raw.trailing),
        "metadata_crc_tail_cut": raw.metadata_crc_tail_cut,
        "pc_size": len(converted),
        "pc_sha1": sha1(converted),
        "pc_validation": pc_info,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path(__file__).resolve().parent / "pc-candidate",
    )
    parser.add_argument("--files", nargs="+", default=list(DEFAULT_FILES))
    args = parser.parse_args()

    args.output_dir.mkdir(parents=True, exist_ok=True)
    reports = []
    for name in args.files:
        source = args.input_dir / name
        destination = args.output_dir / name
        report = convert_file(source, destination)
        reports.append(report)
        print(
            f"{name}: payload={report['payload_size']} bytes, "
            f"ignored trailing={report['ignored_trailing_size']} bytes, "
            f"PC={report['pc_size']} bytes, sha1={report['pc_sha1']}"
        )

    report_path = args.output_dir / "conversion-report.json"
    report_path.write_text(json.dumps(reports, indent=2) + "\n", encoding="utf-8")
    print(f"Report: {report_path}")


if __name__ == "__main__":
    main()
