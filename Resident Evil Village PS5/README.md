# Resident Evil Village (RE8) — PS5 save -> PC conversion

Technical documentation for converting a decrypted PS5 save into the PC (Steam)
format for **Resident Evil Village (2021)**, Steam app **1196590**, PS5 save
title **PPSA01557**.

This folder is designed to be **usable by an AI agent**: it contains everything
needed (formats, rules, commands, pitfalls) to reproduce the conversion without
any other context.

---

## 1. Goal and result

Turn a decrypted PS5 save into a working PC Steam save: the PC game lists the
slots in "Load Game", loads them, and keeps the console progression
(challenges/extras, money, playtime, per-slot checkpoints).

**Validated method**: parse + full re-serialization of the RSZ payload via
**`re8conv.py`** (pure Python, stdlib only, no dependencies), plus **two
semantic patches on the system file** (§6) — above all the **RegionHash**
patch, without which the PC game lists the slots but refuses to load every one
of them. Validated in-game: the game loaded the converted slots, then re-saved
the files natively while preserving the patches and the full PS5 progression.

## 2. Problem overview

Same DSSS v2 container family and same RSZ payload grammar as RE2/RE3 (§3-4),
with three differences that prevent a direct copy:

1. **Container**: PS5 uses `flags=0` (0xC-byte header, plaintext payload),
   PC uses `flags=BLOWFISH|HAS_ID` (0x20-byte encrypted header,
   Blowfish-encrypted payload, per-game key, SteamID32 in the header).
2. **Alignment "bias" rule**: values are aligned counting the offset in the
   WHOLE file, container header included (PS5 bias 0xC vs PC bias 0x20) —
   so conversion requires parse + re-serialization, never a raw payload copy.
3. **Semantics**: the system file carries a **RegionHash** that must match the
   target PC installation's region, and a **SaveSlotIndex** that must point to
   an existing slot (§6).

## 3. Container formats

```
offset  field                          PS5                  PC
------  -----------------------------  -------------------  -------------------
0x00    magic "DSSS" (4 bytes)         identical            identical
0x04    version u32 = 2                identical            identical
0x08    flags u32                      0 (none)             3 (BLOWFISH|HAS_ID)
0x0C    blowfish_option u32            ABSENT               3
0x10    encrypted "DSSSDSSS" (8 bytes) ABSENT               yes (per-game key)
0x18    encrypted SteamID32 (8 bytes)  ABSENT               yes (per-game key)
0x0C    ─── PS5 header = 0x0C ───      plaintext RSZ payload -
0x20    ─── PC header = 0x20 ───       -                    encrypted RSZ payload
end-4   murmur3_32(file[0:end-4], seed=0xffffffff) u32 LE   (identical)
```

- **Blowfish**: CBC mode, IV = 8 zero bytes, per-game key (the Village key is
  embedded in `re8conv.py`; RE Engine games use per-game Blowfish keys —
  reference: `src/save/crypto/blowfish.rs` of kvasszn/ree-save-editor). Only
  the part whose length is a multiple of 8 is encrypted; the tail
  (`len % 8` bytes) stays plaintext. The header blocks are encrypted with the
  same key, each 8-byte block as an independent CBC chain with IV=0.
- **SteamID32** (accountID) is required: it is encrypted into the PC header
  and checked by the game at load time. Find it as the name of the
  `Steam/userdata/<id>/` folder (this is NOT the SteamID64).

## 4. RSZ payload and the alignment rule

Same grammar as RE2/RE3 (see those folders' READMEs for the full grammar).

**Bias rule**: the writer aligns every value on its `size` field counting the
offset IN THE WHOLE FILE, container header included. PS5 bias = 0xC, PC
bias = 0x20. `re8conv.py` parses the payload with the source bias, re-emits it
with the PC bias, builds the PC container, then self-checks by re-parsing the
output and comparing event streams + murmur3 signature.

## 5. Save files and their roles

- `data00-1.bin` — **system file**: `SaveConvertUnits[31]` (per-slot metadata:
  SlotNo, SaveHash, UniqueGUID, playtime, clears), `UniqueCheckList` (GUID
  set), `RegionHash`, `SaveSlotIndex`, challenge/extras unlock flags, money,
  playtime records, options.
- `data000.bin` — **slot 0**. `data00NSlot.bin` — **slot N** (N >= 1).
- Slot identity comes from the FILENAME + the system table, not from the
  payload alone.

**Pairing invariants** (verified on genuine PC pairs and on all PS5 pairs):

- `SCU[SlotNo].SaveHash` == the slot file's `SaveCurrentDetail`
  (field hash `0xa16cd20e`)
- `SCU[SlotNo].UniqueGUID` (16 bytes) is present in the slot payload
- `set(UniqueCheckList GUIDs)` == `set(non-null SCU GUIDs)`

The game rebuilds these tables at boot from the slot files and wipes entries
whose file is missing or invalid. Inject slots under their **natural names**
so the PS5 table pairs without any edit.

## 6. Semantic patches (system file only) — the key discovery

### 6.1 RegionHash — the load gate

Field hash `0x6f06cf50`, present **ONLY in the system file** (never in slot
files — verified by scanning every file). PS5 and PC values differ
(region-dependent).

Behavior, experimentally isolated:

- system with the **PS5** RegionHash + converted slots under natural names:
  the menu **lists** all slots, but clicking any of them gives
  "save not compatible" and no file is written;
- the **same slots** + system with the **PC** RegionHash (value read from a
  genuine PC system file of the target installation): slots **load**, with
  the full PS5 progression intact.

Same class of gate as RE4's `RegionType` patch (see the RE4 folder). The value
is installation/region-specific: **always read it from a genuine PC system
file of the target installation** (`re8conv.py regionhash <pc data00-1.bin>`),
never hardcode it.

### 6.2 SaveSlotIndex

Field hash `0x19d70917` (`app.SaveDataSystem_SaveLoad.SaveSlotIndex`). Tells
the game which slot "Continue" loads. The PS5 value may point to a slot that
has no PC file, which makes "Continue" fail. Patch it to a valid slot number
(e.g. 0).

**Slot files need NO semantic patch.**

## 7. Conversion procedure (reproducible)

### Prerequisites

- a decrypted PS5 save (system `data00-1.bin` + the slot files you want)
- a genuine PC system file from the target installation (to read RegionHash)
- the target account's SteamID32 (see §3)

### Steps

```bash
# 1. read the PC RegionHash from a genuine PC system file
python3 re8conv.py regionhash <genuine_pc_data00-1.bin>

# 2. convert the system file (applies the RegionHash + SaveSlotIndex patches)
python3 re8conv.py system <ps5_data00-1.bin> data00-1.bin <steam_id32> <pc_region_hash>

# 3. convert each slot, under its natural name
python3 re8conv.py slot <ps5_data000.bin>     data000.bin     <steam_id32>
python3 re8conv.py slot <ps5_data004Slot.bin> data004Slot.bin <steam_id32>
```

### Installation (Steam RemoteStorage)

- Steam AND the game fully closed; **back up the app folder first**.
- Copy the files into `Steam/userdata/<accountID>/1196590/remote/win64_save/`.
- In `remotecache.vdf`, each file needs an entry with the real size/sha1,
  `localtime`/`time` = now, `remotetime` preserved (existing entry) or `0`
  (new entry), and `syncstate` = `"3"` (upload pending). With `syncstate=3`,
  re-enabling Steam Cloud afterwards **uploads** these files instead of
  downloading over them.
- Launch Steam, then the game.

## 8. Experiment history (how the gate was isolated)

| # | System file | Slot files | Result |
|---|-------------|------------|--------|
| E1 | genuine PC intro, slot re-serialized with the same bias | genuine slot | listed + loads — re-serialization is innocent |
| E2 | genuine PC intro + SCU[0]/UCL patched to PS5 slot 0 metadata (PC RegionHash) | converted PS5 slot 0 as `data000.bin` | **listed + loaded** — the conversion itself works |
| E3 | converted PS5 system (PS5 RegionHash, SaveSlotIndex patched) | converted slots under natural names + native slot 0 | all **listed**, none **loadable** — the gate is in the system file |
| E4 | E3 + RegionHash patched to the PC value | unchanged | **loaded**, full PS5 progression kept; the game re-saved natively, preserving the patch |

Earlier attempts (v1-v3) failed for unrelated reasons — slot files injected
under wrong names (breaking the SCU pairing) and a hand-trimmed
UniqueCheckList (breaking the GUID-set invariant) — not because of the
conversion itself.

## 9. Known pitfalls

- **Do not rename slot files**: `SCU[SlotNo]` pairs with `data00NSlot.bin`
  (slot 0 -> `data000.bin`). A slot under the wrong name gets wrong metadata
  or is rejected at load.
- **Do not hand-trim `UniqueCheckList`**: breaking the GUID-set invariant
  makes the menu reject slots silently.
- **RegionHash must come from the target installation's genuine PC save.**
- Steam Cloud must be disabled during injection; `syncstate=3` makes
  re-enabling it safe afterwards.
- Always keep the murmur3 + re-parse self-checks (`re8conv.py` does them).

## 10. Validation performed

- `re8conv.py` output **byte-identical (sha1)** to the files confirmed working
  in-game (both the plain slot conversion and the patched system conversion).
- In-game: slots listed and loaded; the game then re-saved the system and the
  loaded slot natively, **preserving the RegionHash patch**, money, playtime,
  clears and challenge flags; it wiped the SCU entries whose files were
  missing and rebuilt `UniqueCheckList` (GUID-set invariant held afterwards).
- Cross-checked against an independent conversion pipeline (byte-identical
  outputs).

## 11. Sources

- **ree-save-editor** (kvasszn, GPL-3.0) — DSSS save container format, RSZ
  grammar, per-game Blowfish keys (including the Village key, in
  `src/save/crypto/blowfish.rs`), reference implementation (ree-lib):
  https://github.com/kvasszn/ree-save-editor
  and issue #51 — https://github.com/kvasszn/ree-save-editor/issues/51
- **UniversalSaveEditor** (DanCarrillo11) — RE8 format notes and tests
  (`docs/RE8_FORMAT.md`, `tests/test_village.py`):
  https://github.com/DanCarrillo11/UniversalSaveEditor
- **REFramework** (praydog) — RE engine modding reference:
  https://github.com/praydog/REFramework
