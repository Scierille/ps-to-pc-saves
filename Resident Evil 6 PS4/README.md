# Resident Evil 6 — PS4 save -> PC conversion

Technical documentation for converting a decrypted PS4 save into the PC (Steam)
format for **Resident Evil 6 (2016)**, Steam app **221040**, PS4 save title
**CUSA03840**.

This folder is designed to be usable by an AI agent: it contains the recovered
layouts, the exact transformation, validation evidence, and the safety rules
needed to reproduce the work without any other context.

---

## 1. Goal and validated result

The converter turns a complete decrypted PS4 `savedata.bin` into the fixed-size
PC Steam save accepted by `BH6.exe`.

**Validated result:** the converted candidate was installed through Steam
RemoteStorage and the user confirmed that it loaded and ran in the PC game.
This validates loading and the recovered campaign state, not every individual
stat or Steam Cloud synchronization; those remain separate checks.

A direct copy of the PS4 file is **not valid** for PC. The console wrapper,
header, block sizes, and machine/account tag must be handled explicitly.

## 2. Required inputs

`re6conv.py` is pure Python and uses only the standard library. It requires:

1. The **complete** decrypted PS4 `savedata.bin`, including its `0x28`-byte
   outer wrapper. Do not strip the wrapper before running the converter.
2. A **genuine native PC reference** `savedata.bin` from the target PC
   installation and account. It supplies the fixed PC header, the reserved
   bytes, the native tail, and the machine/account tag checked by the game.
3. A new output path. The script refuses to overwrite an existing file and
   never modifies either input.

Do not invent or copy a machine/account tag from another PC. Do not use a
converted candidate as the native reference.

## 3. PS4 layout

The complete PS4 file is `0x7028` bytes: a `0x28`-byte outer wrapper followed
by a `0x7000`-byte inner save. The outer little-endian uint32 at `0x20`
declares the inner size `0x7000`.

Offsets below are relative to the **inner** save:

```text
offset  size    meaning
0x0000  0x04    magic = 0x12071800
0x0004  0x04    declared inner size = 0x7000
0x0008  0x04    checksum
0x000C  0x04    additional header field
0x0010  0x5500  block 1
0x5510  0x1AF0  block 2
0x7000          end
```

The PS4 checksum is the sum of little-endian uint32 words from `0x10` through
EOF, modulo `2^32`.

## 4. PC Steam layout

The PC file has a fixed size of `0x99F8` bytes (39,416 bytes):

```text
offset  size    meaning
0x0000  0x04    magic = 0x12071801
0x0004  0x04    declared size = 0x99F8
0x0008  0x04    checksum
0x000C  0x04    header field preserved from the native PC reference
0x0010  0x08    machine/account tag preserved from the native PC reference
0x0018  0x08    reserved bytes; zero in the validated reference
0x0020  0x7EE8  block 1
0x7F08  0x1AF0  block 2
0x99F8          end
```

The editor checksum covers little-endian uint32 words starting at `0x18`; the
runtime checksum starts at `0x20`. They are equal for the validated reference
and candidate because the reserved bytes at `0x18..0x1F` are zero. The converter
checks both ranges rather than assuming that they will always be interchangeable.

Analysis of `BH6.exe` found validation around VA `0x540E50`, initialization
around `0x540D60`, and the checksum routine around `0x53FAB0`. The executable
requires the exact PC magic, fixed size, checksum, and current machine/account
tag. The obfuscation constants recovered during analysis were `0xCC013017` and
`0xA1C15241`; the converter deliberately preserves the native tag instead of
trying to generate one for a different machine.

## 5. Exact transformation

Let `inner` be the PS4 data after removing the `0x28` wrapper and `reference`
be the genuine native PC file. The candidate is constructed as:

```text
reference[0x0000:0x0020]       PC header, tag, and reserved bytes
inner[0x0010:0x5510]           PS4 block 1, 0x5500 bytes -> PC 0x0020
reference[0x5520:0x7F08]       native PC tail, 0x29E8 bytes
inner[0x5510:0x7000]           PS4 block 2, 0x1AF0 bytes -> PC 0x7F08
```

The PC block 1 is larger than the PS4 block 1. The additional native PC tail is
preserved rather than discarded or blindly replaced. The output size field and
checksum are then recomputed, and the converter re-parses the result to verify
the header, tag, checksum ranges, all three copied regions, and semantic anchors.

A simple header shift or a raw payload copy does not implement this mapping.

## 6. Reproduce the conversion

```bash
python3 re6conv.py <complete-ps4-savedata.bin> <native-pc-reference.bin> <new-output.bin>
```

The script performs structural and checksum checks before writing, uses
exclusive output creation, and prints the resulting size, checksum, and selected
semantic fields. Keep the inputs and output as separate files.

## 7. Offline and in-game validation

The validated candidate passed all of the following checks:

- fixed PC size, magic, declared size, machine tag, and reserved bytes;
- editor and runtime checksums;
- exact PS4 block 1, native PC tail, and PS4 block 2 placement;
- rejection of the old direct-copy candidate;
- semantic anchors for the timestamp, skill points, campaign skills, last
  campaign, slot, difficulty, stage, and all eight loadout blocks;
- independent reproduction from the pristine PS4 source and preserved native
  PC reference, byte-for-byte identical to the archived candidate.

The user subsequently confirmed the converted save in-game. Detailed per-stat
preservation and Cloud upload/download behavior were not separately validated.

## 8. Safe installation procedure

No live injection is performed by the converter. For any future installation:

1. Obtain **fresh explicit authorization** for that specific candidate.
2. Close the game and Steam, and disable Steam Cloud for app **221040**.
3. Back up the complete target app save directory, including `savedata.bin`,
   related files, and `remotecache.vdf`, into a new timestamped directory.
4. Write the candidate to a temporary file on the target filesystem, verify its
   hash and structure, then atomically replace the target where possible.
5. Verify the live file byte-for-byte against the approved candidate and check
   the launcher manifest. RE6 uses Steam RemoteStorage; do not generalize a
   `remotecache.vdf` recipe from another game. If manifest changes are needed,
   make them only with Steam closed and after backing up the manifest.
6. Launch the game and verify the actual loaded campaign state, not only the
   slot label or menu metadata.
7. Re-enable Steam Cloud only after in-game validation, then verify upload and
   download behavior and local/remote hashes in both directions.

The generic target location is
`Steam/userdata/<accountID>/221040/remote/savedata.bin`; replace the placeholder
with the target installation's own values and never reuse another account's
reference or manifest.

## 9. Known pitfalls and limits

- Do not inject the complete PS4 file directly; it retains the console wrapper
  and has the wrong PC layout.
- Do not strip only the wrapper and assume the remaining bytes are PC-compatible.
- Preserve the native PC reference and its machine/account tag.
- Keep the converter's semantic and structural self-checks enabled.
- A successful load does not prove that every statistic, unlock, or Cloud state
  was preserved.

## 10. Public technical sources

- **RE6SaveEditor** — save format research and editor implementation:
  https://github.com/syntax-tm/RE6SaveEditor
- **resident-evil-6-save-editor** — additional RE6 save research:
  https://github.com/lightningdotnet/resident-evil-6-save-editor
- **universal-save-editor**, `src/fmt/re6.rs` — fixed size, version, body
  offset, points, and timestamp references:
  https://github.com/Lucasifium/universal-save-editor
