# The Surge (2016) — PS4 save -> PC conversion

*A set of scripts and information to convert PS4 & PS5 saves to PC.*

**The Surge (2016)**, Steam app **378540**, PS4 save **CUSA04849** (EU/AS
region; US region: CUSA04733).

## Result

**Status: experimental.** The conversion is a **2-byte header patch** (see
below). The converted save was **recognized by the PC game** and appeared in
the load menu without a checksum error in the engine log. Full loading,
progression preservation, and Cloud synchronization were not validated
end-to-end. The script output matched the tested candidate byte-for-byte, but
this proves reproducibility, not full in-game compatibility.

Source: decrypted PS4 save CUSA04849, file `sdimg_autosave0/autosave0.sav`
(level `core_arena`). PC save location:
`Steam/userdata/<id>/378540/remote/autosave0.sav`.

## File format (decoded empirically by comparing PS4 and PC saves)

100-byte header, little-endian:

| Offset | Content |
|---|---|
| `0x00` | magic = `sdbm("TheSurge-SaveGame")` = `0x535AB2FF` |
| `0x04` | `sdbm` of the **decompressed** payload (content checksum, excludes the header) |
| `0x08` | `0x4C` constant |
| `0x0C–0x28` | 8 variable u32 (kept as-is from the PS4 save) |
| `0x30` | `0x060E31F7` (version/build) |
| `0x40` | platform flag: PS4 = 1, PC = 0 |
| `0x44` | `sdbm(level name)` LE (PS4: `core_arena`, PC intro save: `production_abandoned`) |
| `0x4C` | platform flag: PS4 = 0, PC = 1 |
| `0x50` | `0x39` constant; `0x54` variable; `0x58` = 1 |
| `0x5C` | compressed size LE; `0x60`: decompressed size LE |

Payload: zlib stream (magic `78 9C`) at offset `0x64`, **big-endian**
serialization. The Fledge engine's name hashes are **sdbm**:
`h = c + (h<<6) + (h<<16) - h (mod 2^32)`.

## The conversion: only 2 bytes

The zlib payload is strictly identical between PS4 and PC (same serialization)
— no re-encryption, no re-serialization. Only two header bytes change:

- offset `0x40`: `0x01` -> `0x00`
- offset `0x4C`: `0x00` -> `0x01`

Reproducible script: `convert_surge.py` (verifies magic, sizes and the sdbm
content checksum before converting):

```bash
python3 convert_surge.py <ps4_save.sav> <pc_output.sav>
```

## Key point: injection via Steam RemoteStorage

The Surge uses the **Steam RemoteStorage API**: the game only sees files
registered in the Steam manifest (`remotecache.vdf`). Dropping files by hand
into `remote/` is **not enough** (tested: manually injected extra `.sav`
files stayed invisible to the game).

Injection procedure used for the test (menu recognition only):

1. Close the game **and Steam completely**, disable Steam Cloud for the game.
2. Replace the **content** of `autosave0.sav` (a file already known to the
   manifest) with the converted save.
3. Update the file's entry in `remotecache.vdf`: `size`, `sha` (sha1 of the
   file), `localtime`/`time`/`remotetime`.
4. Relaunch Steam + the game: the save appears in the menu.

## Putting the save in the Steam Cloud (manual upload) — recipe used for the test

Context: with the cloud re-enabled, Steam overwrote the injected save by
re-downloading the server version (the server is authoritative when the local
manifest is inconsistent). Approaches that failed: real sha + `syncstate 1`
(Steam judges the cache corrupt and downloads the server version); new
filename + community-guide entry (Steam deletes the entry — for a 100%
RemoteStorage game, AutoCloud watches 0 files and never scans `remote/`).

Recipe used for the test (state "modified locally, pending upload" — see Madeira
issue #236, where `syncstate 3` is the state after a save write by the game).
An observed upload does not validate full save compatibility:

1. Close the game **and Steam completely** (the cloud can stay enabled).
2. Place the converted save in `remote/autosave0.sav`.
3. Edit the file's entry in `remotecache.vdf`:
   - `size` = real size, `sha` = **real sha1 of the file**;
   - `localtime` and `time` = **now** (epoch);
   - `remotetime` = the **old server timestamp** (value from before the upload);
   - `syncstate` = **"3"** (not "1").
4. Relaunch Steam: the cloud log must show `Need to upload file autosave0.sav`
   then `Upload OK`. After the upload, Steam sets `syncstate` back to "1",
   updates `remotetime` and increments `ChangeNumber` — the manifest is then
   consistent and the save is in the cloud.

## Debug oracle

Engine log: `compatdata/378540/pfx/drive_c/users/steamuser/Documents/The Surge/logs/Fledge.txt`
— **rewritten at each launch** (only contains the last session). It logs load
errors with expected/obtained values ("checksum mismatch - expected: '…',
got: …"), handy for fixing a header.

## Notes

- `TheSurge.exe` is packed (Themida-style stub): no static disassembly
  possible; the whole format was deduced by binary comparison PS4/PC.
- **The Surge 2** is marked experimental in the root README; no validated
  Surge 2 converter is included in this folder.

## Folder contents

- `convert_surge.py` — the converter (pure Python, stdlib only): verifies
  magic, sizes and the sdbm content checksum, then patches the 2 platform
  bytes.
- `README.md` — this document.
