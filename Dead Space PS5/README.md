# Dead Space (2023) — PS5 save -> PC conversion

Technical documentation for converting a decrypted PS5 save into the PC (Steam)
format for **Dead Space (2023)**, Steam app **1693980**, PS5 save **PPSA03846**.

This folder is self-contained: `deadspaceconv.py` implements the container
conversion and this README records the format, validation, and pitfalls needed
to reproduce or resume the work.

---

## 1. Goal and result

Convert the decrypted PS5 files into PC FBCHUNKS files that the PC game lists
and loads with the console playthrough's campaign state.

**Validated method:** `deadspaceconv.py` preserves the source metadata and the
first CRC-valid data payload, removes the PS5 chunk wrapper, and rebuilds the PC
FBCHUNKS container with a new payload CRC. It uses only the Python standard
library.

The user confirmed in-game that this first-payload conversion was the correct
PS5 playthrough from the beginning. The PC game also rewrote some files
natively while preserving the PS5 quest and objective state. Menu titles,
credits, or an early-chapter location alone are not reliable ways to distinguish
that state from a new PC save; use the objective checks in §7.

## 2. Save files and their roles

| File | Role |
|---|---|
| `AS-000.sav`, `AS-001.sav`, `AS-002.sav` | Autosave campaign slots |
| `SG01-01.sav` | Manual campaign slot in the inspected source |
| `SaveSlots` | Bit-packed slot index and menu metadata |
| `NGP1-0.ngp` | Global New Game Plus progression data |
| `ProfileOptions` | Settings/profile data |

Also preserve the target PC directory's `ProfileOptions_profile`,
`ProfileOptions_profile_synced`, `steam_autocloud.vdf`, launcher manifests, and
any existing `backup-PC-original` directory. They are not produced by this
converter and must be included in backups.

## 3. Outer container formats

### PC FBCHUNKS

```text
0x00  char[8]   "FBCHUNKS"
0x08  u16le     version = 1
0x0A  u32le     meta_size
0x0E  u32le     data_size
0x12  u32le     metadata_crc
0x16  byte[]    metadata, length meta_size - 4
...   u32le     data_crc at 0x12 + meta_size
...   byte[]    payload, length data_size - 4

file_size = 0x12 + meta_size + data_size
```

Both size fields include their own four-byte CRC. The CRC is standard CRC-32
continued from seed `0x12345678`:

```python
crc = zlib.crc32(data, 0x12345678) & 0xffffffff
```

For the inspected large `.sav` files, the final two metadata bytes are padding
excluded from the metadata CRC. The converter detects the unique valid CRC
coverage instead of hard-coding that padding length.

### Decrypted PS5 container

```text
0x00  u32le     meta_size
0x04  u32le     8 (file ID length)
0x08  char[8]   file_id
0x10  u32le     metadata_crc
0x14  byte[]    metadata, length meta_size - 4
...   data chunk at 0x10 + meta_size
```

The inspected `.sav`, `SaveSlots`, and `NGP1-0.ngp` files use a 37-byte chunk
header:

```text
+0x00  u32le     version (1 observed)
+0x04  u32le     8
+0x08  char[8]   file_id
+0x10  u8        flags = 0
+0x11  u32le     data_size, CRC included
+0x15  u32le     8
+0x19  char[8]   file_id repeated
+0x21  u32le     payload_crc
+0x25  byte[]    payload, length data_size - 4
```

`ProfileOptions` uses a 45-byte header with an eight-byte `SaveData` name.
The converter tries both layouts and requires exactly one candidate whose ID,
sizes, and CRC all validate.

## 4. Metadata and payload layers

- Metadata is an **LSB-first bitstream**, not a byte-aligned C structure. It
  contains the level path and decompressed size among other fields.
- `SaveSlots` is an **uncompressed bit-packed stream**. Do not treat it as raw
  LZ4 or as byte-aligned strings.
- Campaign `.sav` payloads contain LZ4-compressed BJSON data. The converter
  copies the validated compressed payload bytes unchanged; it does not need to
  deserialize and re-emit BJSON for the validated conversion.
- Large PS5 files have additional bytes after the first CRC-valid chunk. The
  minimal converter reports but does not copy this trailing region.

The first payload ends with the same `Records\0\x01\0\0\0\0` footer pattern as
the genuine PC reference. The user-validated save shows that this first payload
is sufficient for the inspected campaign state.

## 5. Path casing and slot names

Preserve the source metadata and `SaveSlots` entries unless a separate,
evidence-backed patch is required.

- A genuine round-1 PC intro uses `game/levels/root/ishimura_connected`.
- The inspected round-2 PS5 files use `Game/Levels/Root/ishimura_connected`.
- Public native PC round-2 references also use the uppercase path.

Path casing therefore correlates with campaign round/identity, not simply with
PC versus PS5. **Do not lowercase round-2 paths as a universal conversion rule.**

A later `SG01-01` -> `SG02-01` manual-slot rename was investigated for round-2
filename consistency. It is not part of this minimal converter and is not a
prerequisite for the validated payload conversion.

## 6. Reproducible conversion and installation

### Convert

Extract the seven `DATA` files from the decrypted PS5 archive into an input
directory, using the exact filenames listed in §2. Then run:

```bash
python3 deadspaceconv.py \
  --input-dir /path/to/decrypted-ps5-files \
  --output-dir /path/to/empty-pc-output
```

The script validates every source CRC, writes the seven PC files, and creates
`conversion-report.json` with source/output sizes and SHA-1 hashes. Use a
separate empty output directory; never use the pristine source directory as the
output.

To convert only selected files:

```bash
python3 deadspaceconv.py \
  --input-dir /path/to/decrypted-ps5-files \
  --output-dir /path/to/empty-pc-output \
  --files AS-000.sav SaveSlots NGP1-0.ngp
```

### Install safely

1. Close the game and Steam, and disable Steam Cloud for Dead Space.
2. Back up the **complete** current PC save directory, including profile files,
   launcher manifests, and `steam_autocloud.vdf`.
3. Copy the converted files into the PC save directory and verify their hashes
   against `conversion-report.json`.
4. Launch Steam and the game. Verify the actual campaign objective, location,
   inventory, and progression — not only slot names, playtime, or credits.
5. Re-enable Steam Cloud only after the converted save has been validated in-game.

PC save locations:

```text
Windows:
%USERPROFILE%\Documents\Dead Space (2023)\settings\steam\

Linux/Proton:
~/.local/share/Steam/steamapps/compatdata/1693980/pfx/drive_c/users/steamuser/Documents/Dead Space (2023)/settings/steam/
```

No universal Steam Cloud manifest recipe was validated for this game. Do not
copy another game's `remotecache.vdf` procedure without evidence.

## 7. Objective sanity check

The following check prevents a correct PS5 campaign state from being mistaken
for a new PC save:

| State | Tracked objective | Supporting evidence |
|---|---:|---|
| Earlier tram repair | `3573941156` | Objective incomplete; `bCH01_TramRepairObjectiveCompleted` and `bCH01_ReplacementTramVisible` not set |
| Post-repair Data Board search | `350416132` | Previous objective complete; repair-completed and replacement-tram flags set |

Public guides place the objectives in this order:

```text
Replace the Damaged Tram -> Find the Data Board -> Install the Data Board -> Call the Tram
```

`350416132` is explicitly `ObjectiveStatus_Incomplete` in the inspected files;
a green UI presentation is not proof of completion. Pristine `AS-000`,
`AS-001`, and `SG01-01` share the post-repair objective state, so objective data
alone cannot identify a unique original slot.

## 8. Failed or misleading variants

- **First payload + trailing, or merged streams:** produced load errors. Do not
  concatenate the two serializations or remove a footer without a new format
  proof.
- **Metadata flag XOR experiment:** no improvement; it is not part of the
  validated conversion.
- **Universal path lowercasing:** contradicted by native PC round-2 references.
- **Judging only by menu title, early chapter, or credits:** caused a correct
  PS5 state to be misdiagnosed as the PC intro.

Experimental parsers should be bounded, for example with `timeout` and
`ulimit -v 1048576`; malformed lengths can otherwise cause excessive memory use.

## 9. Validation performed

- Source files were compared byte-for-byte with the decrypted PS5 ZIP.
- Genuine PC `AS-000.sav` and `SaveSlots` containers were rebuilt byte-for-byte
  during format validation; CRC/layout checks also covered `ProfileOptions`.
- Every converted file passed independent size, metadata CRC, payload CRC, and
  payload-preservation checks.
- A fresh converter run produced all seven files and the report byte-identical
  to the validated working output.
- The user confirmed in-game that the first-payload conversion was the correct
  PS5 playthrough from the beginning. Native PC rewrites retained the PS5 quest
  and objective state described in §7.

## 10. Sources

- Outer FBCHUNKS layout and CRC reference — Gibbed Mass Effect Andromeda:
  https://github.com/gibbed/Gibbed.MassEffectAndromeda/blob/master/projects/Gibbed.MassEffectAndromeda.SaveFormats/SaveFile.cs
- Chapter 1 objective order — GAMERPILLAR:
  https://gamerpillar.com/chapter-1-new-arrivals-dead-space-remake/
- Additional walkthrough references:
  https://vulkk.com/2023/02/08/dead-space-remake-chapter-1-walkthrough/
  https://www.gamepressure.com/dead-space-4/new-arrivals/z3107e6
  https://gamerant.com/dead-space-remake-new-arrivals-walkthrough-guide-chapter-1/
- Public native PC save collection used for campaign-round path comparison:
  https://www.nexusmods.com/deadspace2023/mods/6

## Folder contents

- `deadspaceconv.py` — stdlib-only PS5-to-PC FBCHUNKS converter.
- `README.md` — this document.
