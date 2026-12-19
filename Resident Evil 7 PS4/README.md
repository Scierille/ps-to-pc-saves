# Resident Evil 7 (biohazard) — PS4 save -> PC conversion

Technical documentation for converting a decrypted PS4 save into the PC (Steam)
format for **Resident Evil 7 (2017)**, Steam app **418370**, PS4 save title
**CUSA03842**.

This folder is designed to be **usable by an AI agent**: it contains everything
needed (formats, rules, commands, pitfalls) to reproduce the conversion without
any other context.

---

## 1. Goal and result

Turn a decrypted PS4 save into a working PC Steam save: the PC game lists the
slots in the load menu, loads them, and keeps the story progression
(inventory, weapons, story flags — stored in the slot files).

**Validated method**: parse + full re-serialization of the RSZ payload via
**`re7conv.py`** (pure Python, stdlib only, no dependencies). **No semantic
patch is needed for RE7** — unlike RE8/Village (which requires a RegionHash
patch, see that folder), the plain conversion was accepted by the PC game on
the first try: slots listed and loaded, and the game then re-saved the system
files natively.

## 2. Problem overview

Same DSSS v2 container family and same RSZ payload grammar as RE2/RE3/RE8,
with two differences that prevent a direct copy:

1. **Container**: PS4 uses `flags=0` (0xC-byte header, plaintext payload),
   PC uses `flags=BLOWFISH|HAS_ID` (0x20-byte encrypted header,
   Blowfish-encrypted payload, per-game key, SteamID32 in the header).
2. **Alignment "bias" rule**: values are aligned counting the offset in the
   WHOLE file, container header included (PS4 bias 0xC vs PC bias 0x20) —
   so conversion requires parse + re-serialization, never a raw payload copy.

## 3. Container formats

```
offset  field                          PS4                  PC
------  -----------------------------  -------------------  -------------------
0x00    magic "DSSS" (4 bytes)         identical            identical
0x04    version u32 = 2                identical            identical
0x08    flags u32                      0 (none)             3 (BLOWFISH|HAS_ID)
0x0C    blowfish_option u32            ABSENT               3
0x10    encrypted "DSSSDSSS" (8 bytes) ABSENT               yes (per-game key)
0x18    encrypted SteamID32 (8 bytes)  ABSENT               yes (per-game key)
0x0C    ─── PS4 header = 0x0C ───      plaintext RSZ payload -
0x20    ─── PC header = 0x20 ───       -                    encrypted RSZ payload
end-4   murmur3_32(file[0:end-4], seed=0xffffffff) u32 LE   (identical)
```

- **Blowfish**: CBC mode, IV = 8 zero bytes, per-game key (the RE7 key is
  embedded in `re7conv.py`; RE Engine games use per-game Blowfish keys —
  reference: `src/save/crypto/blowfish.rs` of kvasszn/ree-save-editor, which
  lists KEY_RE7 for appid 418370). Only the part whose length is a multiple
  of 8 is encrypted; the tail (`len % 8` bytes) stays plaintext.
- **SteamID32** (accountID) is required: it is encrypted into the PC header
  and checked by the game at load time. Find it as the name of the
  `Steam/userdata/<id>/` folder (this is NOT the SteamID64).

## 4. RSZ payload and the alignment rule

Same grammar as RE2/RE3/RE8 (see those folders' READMEs for the full grammar).

**Bias rule**: the writer aligns every value on its `size` field counting the
offset IN THE WHOLE FILE, container header included. PS4 bias = 0xC, PC
bias = 0x20. `re7conv.py` parses the payload with the source bias, re-emits it
with the PC bias, builds the PC container, then self-checks by re-parsing the
output and comparing event streams + murmur3 signature.

**Grammar validation performed**: round-trip of the PS4 files is **byte-exact
(0 differing bytes)**; round-trip of genuine PC files re-parses to identical
event streams (only alignment-pad garbage differs — the game writes
uninitialized memory in pads, which the game itself accepts).

## 5. Save files and their roles

- `data00-1.bin` — **system file** (options tree, global flags, records).
- `data000.bin` — **slot 0**. `data00NSlot.bin` — **slot N**. Inject slots
  under their **natural names** (same convention as RE8/Village).
- `data00-3.bin` — **PC-only settings file** (absent from PS4 saves): keep the
  genuine PC version, do not convert.
- Slot files embed **512x512 RGBA screenshot blobs** (~1 MB each: 128-byte
  header + pixel data) — the load-menu thumbnails. They are plain U8 arrays
  carried over as-is by the conversion (the current PC version writes 5 copies
  per slot, the PS4 version 3 — version drift, harmless).

## 6. Conversion procedure (reproducible)

### Prerequisites

- a decrypted PS4 save (system `data00-1.bin` + the slot files you want)
- the target account's SteamID32 (see §3)

### Steps

```bash
python3 re7conv.py <ps4_data00-1.bin>    data00-1.bin    <steam_id32>
python3 re7conv.py <ps4_data000.bin>     data000.bin     <steam_id32>
python3 re7conv.py <ps4_data001Slot.bin> data001Slot.bin <steam_id32>
```

### Installation (Steam RemoteStorage)

- Steam AND the game fully closed; **back up the app folder first**.
- Copy the files into `Steam/userdata/<accountID>/418370/remote/win64_save/`
  (keep the genuine PC `data00-3.bin`).
- In `remotecache.vdf`, each file needs an entry with the real size/sha1,
  `localtime`/`time` = now, `remotetime` preserved (existing entry) or `0`
  (new entry), and `syncstate` = `"3"` (upload pending). With `syncstate=3`,
  re-enabling Steam Cloud afterwards **uploads** these files instead of
  downloading over them.
- Launch Steam, then the game.

## 7. Observed game behavior after loading a converted save

- At the menu the game scans all files and lists the converted slots.
- After loading a slot, the game **re-writes the system files**
  (`data00-1.bin`, `data00-3.bin`, via `.stmp` temp files) but **never the
  slot files** — story progression (stored in slots) therefore stays fully
  intact.
- The system re-write resets some platform-specific arrays (most likely
  PS4 achievement/record state that does not map to Steam); content ID lists
  (hash arrays) are preserved identically. Verify in-game what matters to
  you (extras, challenges).

## 8. Known pitfalls

- **Do not rename slot files**: keep the natural `data00NSlot.bin` names.
- **Keep the genuine PC `data00-3.bin`** (PS4 saves have no equivalent).
- Steam Cloud must be disabled during injection; `syncstate=3` makes
  re-enabling it safe afterwards.
- Always keep the murmur3 + re-parse self-checks (`re7conv.py` does them).

## 9. Validation performed

- PS4 round-trip **byte-exact** (0 diffs) — grammar fully matched.
- `re7conv.py` output **byte-identical (sha1)** to the files confirmed working
  in-game.
- In-game: slots listed and loaded on the first try; the game re-saved the
  system files natively afterwards (murmur3 + re-parse valid on the re-saved
  files); slot files untouched by the game (sha1 unchanged).

## 10. Sources

- **ree-save-editor** (kvasszn, GPL-3.0) — DSSS save container format, RSZ
  grammar, per-game Blowfish keys (including KEY_RE7 for appid 418370, in
  `src/save/crypto/blowfish.rs` and `src/save/game.rs`), reference
  implementation (ree-lib): https://github.com/kvasszn/ree-save-editor
  and issue #51 — https://github.com/kvasszn/ree-save-editor/issues/51
- **REFramework** (praydog) — RE engine modding reference:
  https://github.com/praydog/REFramework
