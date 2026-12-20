# Zombie Army 4: Dead War — PS4 save -> PC conversion

Technical documentation for converting a decrypted PS4 save into the PC (Steam)
format for **Zombie Army 4: Dead War (2015)**, Steam app **694280**, PS4 save
title **CUSA12596**.

This folder is designed to be **usable by an AI agent**: it contains the file
mapping, recovered formats, validation rules, and installation procedure needed
to reproduce the conversion without any other context.

---

## 1. Goal and validated result

The validated conversion restores the PS4 profile and checkpoint on PC. On
2026-12-20, the PC game loaded the PS4 progression through **Resume**, and the
user confirmed that the progression and achievements were recovered. The game
then re-saved all three files natively.

**Important:** the profile and the checkpoint are both required. Injecting the
checkpoint `Save03` alone did not restore the PS4 progression through Resume.
Do not repeat that checkpoint-only procedure.

## 2. File roles and mapping

| Decrypted PS4 file | Role | PC destination | Status |
|---|---|---|---|
| `Save00/SAVEDATA` | Profile, configuration, progression | `slot0.sav` **and** `slot1.sav` | Validated in-game |
| `Save03/SAVEDATA` | Checkpoint on `Envs\TrainStation\M_TrainStation.pc_entdata_19` | `slot3.sav` | Validated in-game with Save00 |
| `Save04/SAVEDATA` | Separate later/alternate checkpoint | Not injected | **Not validated** |

A genuine native PC intro save produced `slot0.sav`, `slot1.sav`, and
`slot3.sav`; there was no `slot2.sav`. Do not assume contiguous slot numbering.
Keep the native PC `steam_autocloud.vdf` file. Save04 must remain untouched
until its mapping is separately validated.

Validated input SHA-256 values:

- Save00: `abf7d9cbf799af46c1ba2828e2f8a2bf56aa16dfcd4f5bd06289632499e50eee`
- Save03: `c75a6b69d31c2497fdf31e7cc98419cc61763e2cac5004e2091ce90da7a0559f`

## 3. Conversion

The validated transformation is a **direct byte copy**:

```text
Save00 -> slot0.sav
Save00 -> slot1.sav
Save03 -> slot3.sav
```

No header patch, checksum rewrite, or payload re-serialization is needed for
these validated files. Run the converter into a **new** output directory:

```bash
python3 za4conv.py Save00 Save03 output_directory
```

`--force` allows existing output files to be replaced. Inputs are never
modified. The script requires both inputs, validates their structures and
checksums, writes through temporary files, and verifies every output SHA-256.
Its output was tested byte-for-byte against the candidate confirmed working
in-game.

## 4. Shared container and checksum

Both profiles and checkpoints use a fixed **0xA00000-byte** file. Serialized
data ends before the four-byte trailer at **0x9FFFFC**; padding between the
data and trailer is zero.

The checksum was recovered from the PC executable and verified against PS4
Save00/Save03/Save04 and native PC files:

```python
h = 0x9E3779B9
for byte in data[0:0x9FFFFC]:
    h = (h * 31 + byte) & 0xFFFFFFFF
stored = h ^ 0x312E3031  # little-endian uint32 at 0x9FFFFC
```

The loader accepts either `h` or `h ^ 0x312E3031`. The validated decrypted PS4
files already have PC-valid trailers, which is why their direct copy works.

## 5. Profile format (Save00)

### Header

| Offset | Meaning | Validated value |
|---|---|---|
| `0x00` | Magic | `0x00030D57` |
| `0x04` | Format marker | `0x72` |
| `0x08` | Version byte | `1` |
| `0x09` | Version byte | `0` |
| `0x0A` | Version uint32 | `3` |
| `0x0E` | First section | 30 records |

### First section

Each of the 30 records contains:

```text
u32 mode_hash
u32 key_hash
u8  valid
u32 difficulty_hash
u32 constant = 4
u8  flags[4]
u8  extra
repeat 3 times:
    u32 entry_count
    entry[entry_count]:
        u32 field_a
        u32 field_b
        u32 field_c
        float32 value       # 16 bytes per entry
```

The three entry lists are independent; reading only the last list gives a
false end offset. The validated PS4 first section ends at `0x76A`, while the
empty native PC intro profile ends at `0x40A`. Both land exactly on the next
uint32 section marker, `2`. All 30 PS4 mode/key pairs match the native PC
profile. PS4 records contain progression entries; the native intro records are
empty.

### Second section

```text
u32 section_marker = 2
record[4]: five little-endian uint32 values per record
u32 constant = 4
u8  flags[4]
u32 entry_count = 78
entry[78]: six packed bytes per entry
```

The validated PS4 second section ends at `0x99E`; the native PC profile ends at
`0x63E`. The following 64 bytes are identical between the PS4, native PC, and
checkpoint-only post-Resume PC profiles.

Relevant PC executable addresses (`za4_dx12.exe`):

- Top-level profile writer: `0x1406C7530`
- Profile object writer: `0x1406CDD10`
- First-section writer: `0x1406CE3E0`
- Top-level profile reader: `0x1406C7CF0`

Later profile sections have not been fully documented. Preserve them unchanged;
the direct copy was validated in-game, but arbitrary semantic edits are not.

## 6. Checkpoint format (Save03)

- Bytes `0x00..0x07`: magic `Asura   `.
- From offset `0x08`, each chunk is:

```text
tag[4] + little-endian uint32 total_size + payload
next_chunk_offset = current_offset + total_size
```

- The first chunk is `cpnf`; its version at file offset `0x10` is `0x23`.
- Validated Save03 and the native PC reference both have `cpnf` size `0xC142`.
- Save03 contains 6133 chunks and ends at `0x1F408F`.
- The native PC reference contains an additional `SMGM` chunk at `0xC14A`.
  Analysis of the chunk loader indicates that this chunk is optional.
- Known tags in the validated files: `cpnf`, `SMGM`, `ENTI`, `DYMG`, `DLIG`,
  `SMXG`, `ADAG`, `ATIG`, `AITG`, `inpt`, `rwrd`, `aisd`, `codi`, `spwn`,
  and `area`.

A native PC re-save can change chunk counts, payload sizes, and the final data
offset. This is expected; do not require a post-session checkpoint to remain
byte-identical to the converter output.

## 7. Why Resume needs the profile

The Continue documentation string is at VA `0x140C7C990`. Its setup function at
`0x14092F330` reads last-played settings from globals around `0x1418C4500`; it
does not directly read `slot3.sav`.

During the checkpoint-only test, the game rewrote the native PC profile and
left all 30 first-section records empty. The checkpoint remained unchanged but
Resume still used the native intro state. Combining Save00 with Save03 resolved
this. The complete profile-to-global load path has not been reversed, so unknown
profile data must be preserved rather than patched speculatively.

## 8. Installation procedure (Steam AutoCloud)

1. Close Zombie Army 4 and **disable Steam Cloud for app 694280**.
2. Back up the complete target `PC_ProfileSaves/<SteamID64>/` directory and the
   relevant Steam metadata (`appmanifest_694280.acf`, `localconfig.vdf`, and
   `remotecache.vdf` when present).
3. Run `za4conv.py` into a new directory as shown in section 3.
4. Copy `slot0.sav`, `slot1.sav`, and `slot3.sav` into the target directory,
   preferably through temporary files followed by atomic replacement. Verify
   their SHA-256 values against the converter output. Keep the native
   `steam_autocloud.vdf` and do not create a Save04/slot4 file.
5. Launch the game and test **Resume**. Verify the actual campaign position and
   achievements, not only the slot label or playtime.
6. Re-enable Steam Cloud only after in-game validation, then verify the actual
   upload/download logs.

Validated target paths:

- Windows: `%LOCALAPPDATA%\Zombie Army 4\PC_ProfileSaves\<SteamID64>\`
- Linux/Proton: `Steam/steamapps/compatdata/694280/pfx/drive_c/users/steamuser/AppData/Local/Zombie Army 4/PC_ProfileSaves/<SteamID64>/`

The validated injection was performed with the game closed, Cloud disabled, and
Steam left open. **No manifest was edited.** Steam can therefore remain open for
this specific AutoCloud procedure when no manifest changes are needed; closing
it is the safer fallback if its state is uncertain. Do not generalize a
`remotecache.vdf` recipe from Steam RemoteStorage games to this game.

## 9. Validation performed and limits

- The profile header, 30 first-section records, second section, checkpoint chunk
  stream, zero padding, and checksum were checked offline.
- The script output is byte-identical to the combined candidate tested on PC.
- The user confirmed in-game recovery of the PS4 progression and achievements.
- The game subsequently re-saved the files natively; the post-success files also
  pass the script's structural and checksum validators, but have different
  hashes from the original candidate.
- **Save04 and its possible slot4 mapping are not validated.**
- **Re-enabling and verifying Steam Cloud synchronization is not covered by the
  completed test.**
- A future game update may change these formats; revalidate against a fresh
  native PC save before reusing the converter.

The analysis is original work based on decrypted-save comparison and the PC
executable; no third-party conversion code was used.

## Folder contents

- `za4conv.py` — pure Python/stdlib converter and offline validators.
- `README.md` — this document.
