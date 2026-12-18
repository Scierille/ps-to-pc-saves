# Resident Evil 3 (remake) — PS5 save -> PC conversion

*A set of scripts and information to convert PS4 & PS5 saves to PC.*

Technical documentation for converting a decrypted PS5 save into the PC (Steam)
format for **Resident Evil 3 (2020)**, Steam app **952060**, PS5 save **PPSA03953**.

This folder is designed to be **usable by an AI agent**: it contains everything
needed (formats, rules, commands, pitfalls) to reproduce the conversion without
any other context.

---

## 1. Goal and result

Turn a decrypted PS5 save into a working PC Steam save: the PC game loads it
without crashing and it shows up in "Load Game".

**Validated method**: parse + full re-serialization of the RSZ payload via
**`re3conv.py`** (pure Python, stdlib only, no dependencies). Copying the raw
payload does NOT work (see §5). The output of `re3conv.py` was validated
byte-for-byte against a reference conversion confirmed working in-game.

## 2. Problem overview

PS5 and PC use the **same "DSSS" v2 container family** and the **same RSZ
payload format** (same class/field hashes, same types, same grammar as RE2).
Two differences prevent a direct copy:

1. **The container differs**: the PS5 save uses `flags=0` (no encryption, no
   SteamID, 0xC-byte header, plaintext payload), while the PC save uses
   `flags=BLOWFISH|HAS_ID` with an encrypted 0x20-byte header and a
   Blowfish-encrypted payload (per-game key).
2. **Value alignment inside the payload depends on the header size**
   (the "bias" rule, §4): values do not land at the same payload-relative
   offsets on both platforms.

## 3. DSSS v2 container formats

```
offset  field                          PS5 RE3              PC RE3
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

- **Blowfish**: CBC mode, IV = 8 zero bytes, key = per-game constant (RE3 key
  embedded in `re3conv.py`; RE Engine games use per-game Blowfish keys, see
  `src/save/crypto/blowfish.rs` of kvasszn/ree-save-editor). Only the part
  whose length is a multiple of 8 is encrypted; the tail (`len % 8` bytes)
  stays plaintext.
  The header blocks (`DSSSDSSS` and SteamID32) are encrypted with the same
  key, each 8-byte block as an independent CBC chain with IV=0.
- **murmur3**: classic MurmurHash3 x86_32, seed `0xffffffff`, stored
  little-endian in the last 4 bytes, over the whole file (excluding the 4
  signature bytes themselves).
- **flags** (bitfield): `BLOWFISH = 0x1`, `HAS_ID = 0x2`, `CITRUS = 0x4`,
  `DEFLATE = 0x8`, `MANDARIN/LIME = 0x10`. PS5 RE3 = 0, PC = 3.
- **blowfish_option = 3** (PC only): indicates the 8-byte block at 0x10 is an
  encrypted "DSSSDSSS" (decrypt to verify).

## 4. RSZ payload format and the alignment rule ("bias")

### Grammar (identical on all platforms, same as RE2)

```
TopLevel : [hash u32][Class]*
Class    : [num_fields u32][hash u32][Field*]
Field    : [hash u32][type i32] ...
  prim/Enum/Struct : [align4][size u32][pad][value][align4]
  String (type 15) : [align4][size u32][size * u16][align4]
  Array (type -1)  : [align4][member_type i32][member_size u32][len u32]
                     [array_type i32 (0=value, 1=class)]
                     [if class: marker u32; if 0xffeeffee then len hashes u32]
                     [elements][align4]
      value element : [pad][value]
      class element : Class directly (contiguous)
  Class (type 17)  : nested Class directly (contiguous)
```

Field types: Array=-1, Enum=1, Bool=2, S8=3, U8=4, S16=5, U16=6, S32=7, U32=8,
S64=9, U64=10, F32=11, F64=12, C8=13, C16=14, String=15, Struct=16, Class=17.
Primitive value sizes: 1 byte (Bool/S8/U8/C8), 2 bytes (S16/U16/C16), 4 bytes
(S32/U32/F32), 8 bytes (S64/U64/F64). Enum: `size` in {1,2,4,8} = value size.
Struct: `size` = length in bytes.

### The alignment rule — experimentally validated fact

> **The writer aligns every value on its `size` field counting the offset IN
> THE WHOLE FILE, container header included.**

Expressed as a payload-relative offset (after subtracting the header):

| Platform / game | Header size | Payload-relative rule | Validation |
|---|---|---|---|
| RE3 PS5 | 0x0C | `(pos + 0x0C) % size == 0` | EXACT (444,456 fields on 8.1 MB) |
| RE3 PC | 0x20 | `pos % size == 0` | EXACT |
| RE2 PS4 | 0x18 | `(pos + 0x18) % size == 0` | EXACT (212,078 fields) |
| RE2 PC | 0x20 | `pos % size == 0` | EXACT |

"EXACT" = a structural walker consumes the payload **down to the byte** with no
hash/type error. There are **no trailing pads**: all padding is internal
(between `size` and the value). Pad byte content is filler (uninitialized
memory) — ignored by the parser, re-emitted as zeros without consequence.

### Direct consequence for RE3 PS5 -> PC

PS5 header = 0x0C, PC header = 0x20. For values with `size` 4 the alignments
coincide (`0x0C % 4 == 0 == 0x20 % 4`), but they differ for `size` 8
(`0x0C % 8 = 4` vs `0x20 % 8 = 0`) and `size` 16 (`0x0C % 16 = 12` vs
`0x20 % 16 = 0`). Copying the PS5 payload as-is into a PC container therefore
misaligns every 8-byte and 16-byte value -> the PC parser reads shifted data ->
**crash**. The conversion must **re-serialize** the payload (parse then
re-write with the correct alignment), not copy it.

## 5. Why the naive copy crashes

Copying the raw PS5 payload into a PC container produces a *structurally valid*
file (correct murmur3, correct SteamID) but the game **crashes at load**
(SIGSEGV in `WriteBytesMem::Clear`). Cause: the value misalignment described in
§4 — the PC parser desynchronizes at the first alignment-sensitive field.
Re-serialization (`re3conv.py`) re-writes every value at its correct offset for
a 0x20 header.

Background note: the Rust `ree-lib` crate (kvasszn/ree-save-editor) has an
"empty flags -> align 16" quirk that makes it report `data_offset = 0x10` for
PS5 files with `flags=0`
whose RSZ really starts at `0xC`, and it can misparse such files (up to
gigabyte-scale allocations on desynchronized input). `re3conv.py` computes
`data_offset` without that quirk — validated by byte-exact structural walks.
Always run experimental parsers with a memory limit (`ulimit -v`) and a
`timeout`.

## 6. Conversion procedure (reproducible)

### Prerequisites

- A **decrypted** PS5 save (files `data000.bin`, `data00-1.bin`,
  `data001Slot.bin` — one set per save slot, plus backup copies).
- **Python 3** (no dependencies).
- The target account's **SteamID32** (accountID32): the name of the
  `Steam/userdata/<id>/` folder. WARNING: this is not the SteamID64.

### Steps

```bash
# Convert each file of the PS5 save
python3 re3conv.py data000.bin     out_data000.bin     <STEAM_ID32>
python3 re3conv.py data00-1.bin    out_data00-1.bin    <STEAM_ID32>
python3 re3conv.py data001Slot.bin out_data001Slot.bin <STEAM_ID32>
```

The script verifies the murmur3 signature, parses the RSZ payload with the
source bias (0xC), re-emits it with the PC bias, builds the PC container
(flags=3, blowfish_option=3, 0x20 header with the encrypted SteamID32),
and self-checks by re-parsing the output and comparing event streams.

### Installation (safety rules)

1. **Close the game** and **disable Steam Cloud** for RE3 (otherwise the cloud
   will overwrite the installed save at next launch; resolve any pending sync
   conflict first).
2. **Back up** the existing folder `Steam/userdata/<id>/952060/remote/win64_save/`.
3. Copy the converted files into that folder **with the exact names**
   `data000.bin`, `data00-1.bin`, `data001Slot.bin`.
4. Launch the game, check "Load Game".
5. Only re-enable Steam Cloud after in-game validation.

## 7. Role of the RE3 save files

| File | Role |
|---|---|
| `data000.bin` | main global state / current session (largest file) |
| `data00-1.bin` | secondary global file (small) |
| `data001Slot.bin` | manual save slot |

## 8. Known pitfalls and troubleshooting

- **Raw payload copy -> crash at launch**: normal (§5). Go through
  re-serialization (`re3conv.py`).
- **Tools based on ree-lib (kvasszn/ree-save-editor) misparse PS5 `flags=0`
  files** (empty-flags quirk, §5): prefer `re3conv.py`, or account for the
  real `data_offset = 0xC`.
- **Experimental parsers can exhaust RAM** on desynchronized input: always run
  them with `ulimit -v 2000000` and `timeout`.
- **Steam Cloud active during installation**: the cloud overwrites the installed
  save. Always disable it before (and clear pending conflicts), re-enable after
  validation.
- **Wrong SteamID32**: the game checks the encrypted header ID at load. Use the
  accountID32 of the account that will launch the game.
- **Multiple save slots on PS5**: each slot directory has its own set of files;
  convert the set you actually want to continue.
- **PS4 saves (untested hypothesis)**: `re3conv.py` auto-detects the source
  container (flags, data_offset) and the Blowfish key is per-game, not
  per-platform, so a decrypted RE3 **PS4** save — expected to use the same
  container pattern validated on RE2 PS4 (flags=1, 0x18 header, encrypted
  "DSSSDSSS" + Blowfish payload) — should convert with the same command.
  This is UNTESTED for RE3 (no PS4 RE3 save was available during validation),
  and game-version differences between the PS4 save and the current PC build
  may matter in-game even if the structural conversion succeeds.

## 9. Checklist for an AI agent reproducing the conversion

1. Obtain the decrypted PS5 save files (`data000.bin`, `data00-1.bin`,
   `data001Slot.bin`).
2. Identify the target account's SteamID32 (`Steam/userdata/<id>/` folder).
3. Run `re3conv.py` on each file with the correct SteamID32 (Python stdlib,
   nothing to build or install).
4. `re3conv.py` self-checks each output (murmur3 signature, re-parse of the
   result, event stream comparison) — a clean run with no error means the
   file is valid.
5. Game closed + cloud OFF -> backup -> copy into `win64_save/` with the exact
   names -> launch the game -> check "Load Game".
6. Only re-enable the cloud after validation.

## 10. References

- **ree-save-editor** (kvasszn, GPL-3.0) — the DSSS save container format,
  Blowfish/murmur3 crypto and RSZ save parser documented here come from its
  codebase (root crate `ree-lib`): https://github.com/kvasszn/ree-save-editor
  - PC container recipe (`flags = BLOWFISH|HAS_ID`, `blowfish_options = 3`):
    issue #51 — https://github.com/kvasszn/ree-save-editor/issues/51
  - Per-game Blowfish keys: `src/save/crypto/blowfish.rs` in that repo.
- **REFramework** (praydog, MIT) — background RSZ file structure research:
  https://github.com/praydog/REFramework
- The "bias" alignment rule (§4) and the Python scripts in this folder are
  original work: clean-room reimplementation; `re3conv.py` output was
  validated byte-for-byte against a conversion confirmed working in-game.
- See the RE2 folder README for the shared RSZ grammar details and the RE2
  PS4->PC variant of this pipeline.

## Folder contents

- `re3conv.py` — the converter (pure Python, stdlib only). Contains murmur3,
  BlowfishLE-CBC with the RE3 key, the DSSS container parser/builder and the
  bias-aware RSZ parser/emitter. Built-in self-check (re-parse + event stream
  comparison). Takes the SteamID32 as an argument.
- `README.md` — this document.
