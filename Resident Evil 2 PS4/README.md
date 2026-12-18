# Resident Evil 2 (remake) — PS4 save -> PC conversion

*A set of scripts and information to convert PS4 & PS5 saves to PC.*

Technical documentation for converting a decrypted PS4 save into the PC (Steam)
format for **Resident Evil 2 (2019)**, Steam app **883710**, PS4 save **CUSA09171**.

This folder is designed to be **usable by an AI agent**: it contains everything
needed (formats, rules, commands, pitfalls) to reproduce the conversion without
any other context.

---

## 1. Goal and result

Turn a decrypted PS4 save into a working PC Steam save: the PC game loads it without crashing and it shows up in
"Load Game".

**Validated method**: parse + full re-serialization of the RSZ payload via
**`re2conv.py`** (pure Python, stdlib only, no dependencies). Copying the raw
payload does NOT work (see §5).

## 2. Problem overview

PS4 and PC use the **same "DSSS" v2 container** and the **same RSZ payload
format** (same class/field hashes, same types). Two differences prevent a direct
copy:

1. **The container differs**: flags, presence of the encrypted SteamID32 in the
   header, header size (0x18 on PS4 vs 0x20 on PC).
2. **Value alignment inside the payload depends on the header size**
   (the "bias" rule, §4): values do not land at the same payload-relative
   offsets on both platforms.

## 3. DSSS v2 container format

```
offset  field                          PS4 RE2              PC RE2
------  -----------------------------  -------------------  -------------------
0x00    magic "DSSS" (4 bytes)         identical            identical
0x04    version u32 = 2                identical            identical
0x08    flags u32                      1 (BLOWFISH)         3 (BLOWFISH|HAS_ID)
0x0C    blowfish_option u32 = 3        identical            identical
0x10    encrypted "DSSSDSSS" (8 bytes) yes                  yes
0x18    encrypted SteamID32 (8 bytes)  ABSENT               yes
0x18    ─── PS4 header = 0x18 ───      encrypted RSZ payload -
0x20    ─── PC header = 0x20 ───       -                    encrypted RSZ payload
end-4   murmur3_32(file[0:end-4], seed=0xffffffff) u32 LE   (identical)
```

- **Blowfish**: CBC mode, IV = 8 zero bytes, key = per-game constant (RE2:
  `K<>$cl%isqA|~nV4W5~3z_Q)j]5DHdB9sb{cI9Hn&Gqc-zO8O6zf`, public in
  `src/save/crypto/blowfish.rs` of kvasszn/ree-save-editor). Only the part
  whose length is a multiple of 8 is encrypted; the tail (`len % 8` bytes)
  stays plaintext.
  The header (`DSSSDSSS` and SteamID32) is encrypted with the same key, each
  8-byte block as an independent CBC chain with IV=0.
- **murmur3**: classic MurmurHash3 x86_32, seed `0xffffffff`, stored
  little-endian in the last 4 bytes. It is an integrity signature over the
  whole file (excluding the 4 signature bytes themselves).
- **flags** (bitfield): `BLOWFISH = 0x1`, `HAS_ID = 0x2`, `CITRUS = 0x4`,
  `DEFLATE = 0x8`, `MANDARIN/LIME = 0x10`. PS4 = 1, PC = 3.
- **blowfish_option = 3**: indicates the 8-byte block at 0x10 is an encrypted
  "DSSSDSSS" (decrypt to verify).

## 4. RSZ payload format and the alignment rule ("bias")

### Grammar (identical on all platforms)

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
| RE2 PS4 | 0x18 | `(pos + 0x18) % size == 0` | EXACT (212,078 fields on data000) |
| RE2 PC | 0x20 | `pos % size == 0` | EXACT |
| RE3 PS5 | 0x0C | `(pos + 0x0C) % size == 0` | EXACT (444,456 fields on 8.1 MB) |
| RE3 PC | 0x20 | `pos % size == 0` | EXACT |

"EXACT" = a structural walker consumes the payload **down to the byte** with no
hash/type error. Any other bias fails within the first few hundred bytes. There
are **no trailing pads**: all padding is internal (between `size` and the
value). Pad byte content is filler (uninitialized memory) — ignored by the
parser, re-emitted as zeros without consequence.

### Direct consequence for RE2 PS4 -> PC

PS4 header = 0x18, PC header = 0x20. For values with `size` 8:
`0x18 % 8 == 0x20 % 8 == 0` -> same alignment. For values with `size` 16
(Struct): `0x18 % 16 = 8` vs `0x20 % 16 = 0` -> **8-byte shift**. Copying the
PS4 payload as-is into a PC container therefore shifts every Struct-16 by 8
bytes -> the PC parser reads shifted data -> **crash**.

This is why the conversion must **re-serialize** the payload (parse then
re-write with the correct alignment), not copy it.

## 5. Why the naive copy crashes

Copying the raw PS4 payload into a PC container produces a *structurally valid*
file (correct murmur3, correct SteamID) but the game **crashes at load**
(SIGSEGV in `WriteBytesMem::Clear`). Cause: the value misalignment described in
§4. **Direct proof**: parsing the PS4 payload with the PC alignment rule
(`pos % size == 0`) fails as early as offset `0x138` (first desynchronized
field); with the PS4 rule (`(pos + 0x18) % size == 0`) the same payload is
consumed down to the byte. The PC game parser applies the PC rule, so a raw
copied payload desynchronizes it the same way. Re-serialization (`re2conv.py`)
re-writes every value at its correct offset for a 0x20 header.

Background note: the Rust `ree-lib` crate (kvasszn/ree-save-editor) parses by
aligning on the **absolute file position** (header included) — exactly the
writer's rule. It also has an
"empty flags -> align 16" quirk that makes it misparse PS5 files with flags=0
(their RSZ really starts at 0xC); `re2conv.py` computes data_offset without
that quirk.

## 6. Conversion procedure (reproducible)

### Prerequisites

- A **decrypted** PS4 save (files `data000.bin`, `data00-1.bin`,
  `data001Slot.bin`, `data002Slot.bin`, `data021Slot.bin`).
- **Python 3** (no dependencies).
- The target account's **SteamID32** (accountID32): the name of the
  `Steam/userdata/<id>/` folder. WARNING: this is not the SteamID64.

### Steps

```bash
# Convert each file of the PS4 save
python3 re2conv.py data000.bin     out_data000.bin     <STEAM_ID32>
python3 re2conv.py data00-1.bin    out_data00-1.bin    <STEAM_ID32>
python3 re2conv.py data001Slot.bin out_data001Slot.bin <STEAM_ID32>
python3 re2conv.py data002Slot.bin out_data002Slot.bin <STEAM_ID32>
python3 re2conv.py data021Slot.bin out_data021Slot.bin <STEAM_ID32>
```

The script verifies the murmur3 signature, decrypts the payload, parses the RSZ
with the source bias, re-emits it with the PC bias, builds the PC container,
and self-checks by re-parsing the output and comparing event streams.

### Installation (safety rules)

1. **Close the game** and **disable Steam Cloud** for RE2 (otherwise the cloud
   will overwrite the installed save at next launch).
2. **Back up** the existing folder `Steam/userdata/<id>/883710/remote/win64_save/`.
3. Copy the converted files into that folder **with the exact names**
   `data000.bin`, `data00-1.bin`, `data001Slot.bin`, `data002Slot.bin`,
   `data021Slot.bin`.
4. Launch the game, check "Load Game".
5. Only re-enable Steam Cloud after in-game validation.

## 7. Role of the RE2 save files

| File | Role |
|---|---|
| `data000.bin` | global state / current session |
| `data00-1.bin` | **records** (`ClearTime`, `SaveCount` fields) — end-of-campaign stats live HERE, not in the slots |
| `data001Slot.bin`, `data002Slot.bin` | manual save slots (one character per slot) |
| `data021Slot.bin` | small system file |

**Identifying a slot's character**: in the class
`app.ropeway.PlayerManager.GameSaveData` (hash `0x2412050a`), field `PlayerType`
(hash `0xaa767e1e`, S32 enum). Field layout: `hash(u32), type(i32), size(u32),
value`. Values: `PL0000 = 0` (Leon), `PL1000 = 1000` (Claire).

## 8. Known pitfalls and troubleshooting

- **Raw payload copy -> crash at launch**: normal (§5). Go through
  re-serialization (`re2conv.py`).
- **Steam Cloud active during installation**: the cloud overwrites the installed
  save. Always disable it before, re-enable after validation.
- **Replacing the global files** (`data000.bin`, `data00-1.bin`) with those from
  another source makes records « disappear » on screen: end-of-campaign stats
  live in the globals, not in the slots.
- **End of campaign**: the slot file does not change after the credits;
  completion is recorded in the globals.
- **Synchronization between machines** (e.g. PC <-> Steam Deck): both use the
  same file names (`data001Slot.bin` on both sides) -> a sync can overwrite a
  slot. Validate which machine is the reference before syncing.
- **Invalid checksum**: if the murmur3 does not match, the game may refuse the
  file. Any file produced by `re2conv.py` has a valid checksum by construction
  (the script verifies it and self-checks the output).
- **Wrong SteamID32**: the game checks the encrypted header ID at load. Use the
  accountID32 of the account that will launch the game.

## 9. Checklist for an AI agent reproducing the conversion

1. Obtain the decrypted PS4 save (5 `.bin` files).
2. Identify the target account's SteamID32 (`Steam/userdata/<id>/` folder).
3. Run `re2conv.py` on each file with the correct SteamID32 (Python stdlib,
   nothing to build or install).
4. `re2conv.py` self-checks each output (murmur3 signature, re-parse of the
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
  original work: clean-room reimplementation, validated experimentally by
  byte-exact structural walks on RE2 (PS4/PC) and RE3 (PS5/PC).

## Folder contents

- `re2conv.py` — the converter (pure Python, stdlib only). Contains murmur3,
  BlowfishLE-CBC, the DSSS container parser and the bias-aware RSZ
  parser/emitter. Built-in self-check (re-parse + event stream comparison).
  Takes the SteamID32 as an argument.
- `README.md` — this document.
