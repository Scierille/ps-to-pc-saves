# Resident Evil 4 (remake) — PS5 save -> PC conversion

*A set of scripts and information to convert PS4 & PS5 saves to PC.*

Technical documentation for converting a decrypted PS5 save into the PC (Steam)
format for **Resident Evil 4 (2023)**, Steam app **2050650**, PS5 save
**PPSA07412**.

This folder is designed to be **usable by an AI agent**: it contains everything
needed (formats, rules, commands, pitfalls) to reproduce the conversion without
any other context.

---

## 1. Goal and result

Turn a decrypted PS5 save into a working PC Steam save: the PC game loads it,
shows the console slots in "Load Game", and continues the playthrough.

**Validated method**: parse + full re-serialization of the RSZ payload via
**`re4conv.py`** (pure Python; stdlib only required — the `cryptography`
package is used to accelerate AES when available, with a validated pure-Python
fallback), then wrap the payload in the PC **LIME** container (also implemented
in `re4conv.py`). Copying the raw payload does NOT work (see §5). The output
was validated byte-for-byte against the Rust `ree-lib` binaries
(kvasszn/ree-save-editor) and **confirmed working in-game** (all slots load,
the game re-saves the system file natively preserving the progress, Steam Cloud
syncs it).

## 2. Problem overview

PS5 and PC use the **same "DSSS" v2 container family** and the **same RSZ
payload format** (same grammar as RE2/RE3, see §4). Three differences prevent
a direct copy:

1. **The container crypto differs completely**: PS5 = Blowfish-CBC
   (`flags=0x1`, 0x18-byte header, per-game key); PC = **LIME**
   (`flags=0x10`, 0x10-byte header, Elgamal + AES-128-OFB blocks keyed with
   the accountID) — see §3.
2. **The value alignment inside the payload depends on the header size**
   (the "bias" rule, §4) — and for RE4 the rule is a **bitmask formula**,
   not a plain modulo (this is what makes RE4 harder than RE2/RE3).
3. **A semantic field differs**: `RegionType` (PS5 writes 3, PC writes 5) must
   be patched during conversion (§6).

## 3. Container formats

### 3.1 PS5 source — DSSS v2 + Blowfish

```
offset  field                          value
------  -----------------------------  -------------------------------------
0x00    magic "DSSS" (4 bytes)
0x04    version u32 = 2
0x08    flags u32 = 1 (BLOWFISH)
0x0C    blowfish_option u32 = 3
0x10    encrypted "DSSSDSSS" (8 bytes)  (decrypts to "DSSSDSSS" with the key)
0x18    ─── header = 0x18 ───          Blowfish-CBC payload (IV=0)
end-4   murmur3_32(file[0:end-4], seed=0xffffffff) u32 LE
```

- **Blowfish key (RE4)**: `wa9Ui_tFKa_6E_D5gVChjM69xMKDX8QxEykYKhzb4cRNLknpCZUra`
  — the RE4 macOS/iOS build key, also used by the PS5 build (source:
  `gdragotto/re4-mac-save-editor`). Embedded in `re4conv.py`. Verified: it
  decrypts the header block to `DSSSDSSS` and yields payloads that parse
  end-to-end.
- **Blowfish**: CBC mode, IV = 8 zero bytes, little-endian block variant
  (same `BlowfishLE` as RE2/RE3 — see `re3conv.py`). **Only full 8-byte
  blocks are encrypted; a trailing partial block (`len % 8` bytes) stays
  plaintext** (the PS5 writer's quirk — `decrypt_ps5()` handles it).
- **murmur3**: classic MurmurHash3 x86_32, seed `0xffffffff`, over the whole
  file excluding the last 4 bytes.

### 3.2 PC target — DSSS v2 + LIME

```
offset    field                                            size
--------  -----------------------------------------------  -----
0x00      magic "DSSS" + version u32=2 + flags u32=0x10     0x0C
0x0C      padding (zeros)                                  0x04
0x10      ─── header = 0x10 ───                            
0x10      LIME blocks, each 0x1220 bytes:                  N*0x1220
          enc_key  0x200  4 Elgamal pairs (AES key+iv, 32 B plaintext)
          data     0x1000 AES-128-OFB encrypted (last block zero-padded)
          checksum 0x20   sha3-256 of the PLAINTEXT data block
...       0x80-byte RSA tail                               0x80
len-12    decrypted_len u64 LE                             0x08
len-4     murmur3 u32 (seed 0xffffffff, over file[0:len-4]) 0x04
```

- **LIME key** = `steamid64 & 0xffffffff` = the **accountID** (the low 32 bits
  of the SteamID64). `re4conv.py` takes the accountID as argument.
- **Elgamal** (ported from ree-lib `src/save/crypto/util.rs`): deterministic
  scheme with hardcoded little-endian constants P, Q, R and `e = 0x14`:
  `init(u)` with `u = !key`: `s = r^u mod p`; encrypt of an 8-byte chunk:
  `x0 = r^e mod p` (constant), `x1 = s^e mod p` (per key), `ct = x1 * pt`
  (**no modular reduction**); a pair = `(x0, ct)` as 64-byte LE integers.
  Decrypt: `x = x0^u mod p` (= x1), `k = ct / x` (= pt). Each LIME block
  carries 4 pairs = 512 bytes encrypting the 32-byte AES key+iv.
- **AES-128-OFB**: key = key_iv[0:16], iv = key_iv[16:32]; keystream =
  `E(iv), E(E(iv)), ...`; the checksum is sha3-256 over the *plaintext* data
  block (zero padding included) and is verified on decrypt.
- **0x80 RSA tail**: ree-lib writes `mod_exp(key, 65537, N)` (N hardcoded in
  `lime.rs`, little-endian) — `re4conv.py` reproduces this byte-for-byte.
  Genuine game files carry *random* bytes there; the game ignores the tail
  (validated in-game: files with the ree-lib tail load and sync fine).
- Reference implementation: ree-lib `src/save/crypto/lime.rs` +
  `src/save/mod.rs` write path. Note: ree-lib needs a local patch
  (`src/save/game.rs`: RE4 entry `lime: true`) to treat RE4 as LIME.

## 4. RSZ payload format and the alignment rule ("bias")

### Grammar (identical on all platforms, same as RE2/RE3)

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

### The alignment rule — bitmask formula, experimentally validated

> **The writer aligns every value with the BITMASK formula**
> ```
> new_pos_wf = (pos_wf + size - 1) & ~(size - 1)
> ```
> **counting the offset IN THE WHOLE FILE, container header included.**
> Payload-relative, the bias = header size (PS5 = 0x18, PC = 0x10).

- For **power-of-two** sizes this equals the classic "align to a multiple of
  `size`" rule already validated on RE2/RE3/RE8.
- For **non-power-of-two** sizes it is NOT a modulo. Example `size = 48`
  (RE4 slot payloads contain arrays of 48-byte structs —
  `chainsaw.GimmickUtillity.RigidPartsSaveData`, field hash `0x56b2ebc1`):
  `~(48-1) = ~47` clears bits 0-3 **and bit 5**, so element starts alternate
  between two phases and strides alternate **80/48 bytes**, with filler
  ("garbage") padding between some elements. A modulo-based parser
  desynchronizes on these arrays.
- This is **exactly the formula ree-lib uses in `read_sized()`**
  (`(pos + size - 1) & !(size - 1)`), but ree-lib counts from its stream base
  while the game counts from the **file start** — hence the bias.
- **Validation**: parse + re-emit at the *same* bias reproduces the original
  payload **byte-for-byte outside padding regions** (padding content is
  uninitialized memory in the original, re-emitted as zeros — ignored by the
  game). Validated on 7 payloads (4 PS5 + 3 PC). The game's own native
  re-save also parses with this rule.

### Direct consequence for RE4 PS5 -> PC

PS5 header = 0x18, PC header = 0x10. Copying the PS5 payload as-is into a PC
container misaligns values (different bias) -> the PC parser desynchronizes ->
reject/crash. The conversion must **re-serialize** the payload (parse with
bias 0x18, re-emit with bias 0x10), not copy it.

## 5. Why the naive copy fails

Two distinct naive approaches fail:

1. **Raw payload copy into a PC container** (attempted first): the container
   is correct but the payload keeps the PS5 bias-0x18 layout -> the PC parser
   (bias 0x10) desynchronizes -> the game rejects the save.
2. **Modulo-based re-serialization** (what worked for RE2/RE3): desynchronizes
   on the `size=48` struct arrays (§4) — the bitmask rule is required.

## 6. RegionType patch (semantic difference)

- Field `RegionType` (hash **`0xb41fa365`**) inside `SystemSaveValidateData`
  (system file) and `GameSaveValidateData` (slot files): the **PS5 build
  writes 3**, the **PC build writes 5** (verified on genuine PC files and on
  the game's own native re-save).
- `re4conv.py` patches it 3 -> 5 during conversion (exactly 1 occurrence per
  file). The target value is a CLI option (`pc_region`, default 5) in case a
  different PC region value is ever observed.

## 7. Role of the RE4 save files

| File | Role | Root class | `Slot` field |
|---|---|---|---|
| `data00-1.bin` | **system**: options, global stats, costumes, menu metadata | `SystemSaveData` (top hash `0x7166deb1`) | -1 |
| `data000.bin` | slot 0 (auto-save) | `GameSaveData` (top hash `0xd0986e29`) | 0 |
| `data001Slot.bin` | slot 1 (manual) | same | 1 |
| `data002Slot.bin` | slot 2 (manual) | same | 2 |

- Each payload ends with `*SaveValidateData` (Version, RegionType, CeroType,
  IsOverPlayGo) then `via.storage.saveService.SaveFileDetail` (title,
  localized description, playtime/chapter/zone/objective detail, Slot).
- **The system file holds `SaveSlotInfos`** (in
  `chainsaw.gui.SaveLoadMenuGuiManagerSystemSaveData`): the metadata shown in
  the load menu (SlotIndex, ChapterID, Stage, SaveCount,
  MainCampaignClearCount...). **Always convert the system file together with
  the slots**, otherwise the menu shows inconsistent info.
- **No cross-file GUID invariant** (unlike RE Village): the GUIDs present
  (enemy counters, `_CampaignUniqueGuid`) are internal to each file.
- Classes/fields **unknown to the SDK dump** (e.g. class `0x16961b81`, field
  `0x56b2ebc1`) are self-describing and preserved as-is by the conversion;
  the game ignores unknown classes on read and drops them on rewrite
  (observed in-game, harmless).

## 8. Conversion procedure (reproducible)

### Prerequisites

- A **decrypted** PS5 save (the `data*.bin` files of each slot directory you
  want, plus `data00-1.bin` for the system file).
- **Python 3**. No required dependencies; if the `cryptography` package is
  installed it is used to accelerate AES (multi-MB payloads take ~2 s per
  payload in the pure-Python fallback vs ~0.1 s with it).
- The target account's **SteamID32 / accountID**: the name of the
  `Steam/userdata/<id>/` folder (NOT the SteamID64; a SteamID64 is also
  accepted, the script masks the low 32 bits).

### Steps

```bash
# Convert each file of the PS5 save (system + every slot you want)
python3 re4conv.py data00-1.bin    out_data00-1.bin    <STEAM_ID32>
python3 re4conv.py data000.bin     out_data000.bin     <STEAM_ID32>
python3 re4conv.py data001Slot.bin out_data001Slot.bin <STEAM_ID32>
python3 re4conv.py data002Slot.bin out_data002Slot.bin <STEAM_ID32>
```

The script verifies the murmur3 signature, decrypts the Blowfish payload,
parses the RSZ with bias 0x18 (bitmask alignment), patches RegionType,
re-emits with bias 0x10, builds the PC LIME container keyed with the
accountID, and self-checks (re-parse event-stream equality + LIME round-trip
+ output murmur3).

### Installation (safety rules)

1. **Close the game and Steam**, and **disable Steam Cloud** for RE4.
2. **Back up** the existing folder `Steam/userdata/<id>/2050650/`
   (including `remotecache.vdf`).
3. Copy the converted files into `remote/win64_save/` **with the exact
   names** (`data00-1.bin`, `data000.bin`, ...). A slot that does not exist
   yet on PC (e.g. `data002Slot.bin`) is a **new file**: add a
   `remotecache.vdf` entry for it (see below).
4. Update `remotecache.vdf`: for each file set real `size`/`sha` (sha1),
   `localtime`/`time` = now, keep the old `remotetime`, and set
   **`syncstate` = "3"** (upload pending). For a new file use
   `remotetime` = "0". This makes re-enabling Steam Cloud **upload** the
   local files instead of downloading the cloud version over them
   (recipe validated in-game).
5. Launch Steam + the game, check "Load Game" (the menu should list the
   console slots with their playtime/chapter info).
6. Re-enable Steam Cloud only after in-game validation.

## 9. Known pitfalls and troubleshooting

- **Raw payload copy -> rejected save**: normal (§5). Go through
  re-serialization (`re4conv.py`).
- **Modulo-based parser desyncs on slot files**: the alignment rule is the
  bitmask formula (§4), not a modulo — `size=48` arrays are the tell-tale.
- **ree-lib without the `lime: true` patch** tries Mandarin for RE4 and
  fails; patch `src/save/game.rs` (RE4 entry) first.
- **Wrong accountID**: the LIME layer is keyed with it — the game cannot
  decrypt the file (checksum failures). Use the accountID of the account
  that will launch the game.
- **Steam Cloud active during installation**: the cloud overwrites the
  installed save. Disable it first; use the `syncstate=3` manifest recipe
  (§8) so re-enabling it uploads instead of downloads.
- **Converting slots without the system file**: the load menu metadata
  (`SaveSlotInfos`) lives in the system file — convert both.
- **New slot file on PC** (e.g. `data002Slot.bin`): needs a `remotecache.vdf`
  entry with `remotetime=0`, `syncstate=3` (validated).
- **Unknown SDK classes/fields** in newer saves: preserved by the conversion
  (self-describing format); the game ignores/drops them — no action needed.
- **Experimental parsers can exhaust RAM** on desynchronized input: run them
  with `ulimit -v` and `timeout`.

## 10. Validation performed

- **Byte-exact round-trip**: parse + re-emit at the same bias reproduces the
  original payload outside padding regions, on 7 payloads (4 PS5 + 3 PC).
- **Cross-implementation**: `re4conv.py` (pure Python) validated against the
  Rust ree-lib binaries — Python decrypt == Rust decrypt on genuine files
  (including a native game re-save), Python encrypt -> Rust decrypt
  round-trip, Rust encrypt -> Python decrypt round-trip, identical
  deterministic 0x80 RSA tail, identical container sizes; AES validated
  against the FIPS-197 vector and the `cryptography` package; both AES paths
  (fast + pure-Python fallback) produce identical output.
- **In-game**: all converted slots load; the game re-saves the system file
  natively preserving the progress (and its output parses with the same
  bitmask rule); Steam Cloud syncs the files (sha1 local == manifest,
  `syncstate=1`).

## 11. Sources

- `kvasszn/ree-save-editor` (ree-lib): LIME/Elgamal implementation, RSZ
  format, the bitmask alignment formula in `read_sized()`.
- `gdragotto/re4-mac-save-editor`: RE4 Blowfish key (macOS/iOS build, also
  used by the PS5 build).
- RE2/RE3 folders of this repo: DSSS v2 container family, RSZ grammar,
  BlowfishLE implementation, murmur3, and the original "bias" rule
  (generalized here to the bitmask formula for non-power-of-two sizes).
