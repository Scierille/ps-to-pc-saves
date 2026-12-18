# Watch Dogs (2014) — PS4 save -> PC conversion

*A set of scripts and information to convert PS4 & PS5 saves to PC.*

**Watch Dogs (2014)**, PS4 save **CUSA00016**. PC target: **Ubisoft Connect**
(Uplay) — not Steam; saves live per account under the Ubisoft Game Launcher
`savegames` folder, game folder **274**.

## Result

The conversion is a **header swap + payload copy** (see below). Confirmed
working in-game: the PC game loaded the PS4 progress and re-saved on the next
session. The script output was validated byte-for-byte against the files
confirmed working in-game.

## Format (verified byte-for-byte)

- PS4 `.dat` files: 64-byte header, then the payload at offset `0x40`
  (magic `nbCF`).
- PC `.save` files: **616-byte header**, then the **same payload**
  (byte-identical to the PS4 payload from `0x40` onwards).
- PC header layout: u32 `0x224` at `0x00`, 32-char ASCII hex save GUID at
  `0x08`, UTF-16 save name ("Unnamed") at `0x28`, **type tag** u32 at `0x228`
  (`0x802` = userdata -> `1.save`, `0x82` = savegame -> `2.save`); the rest
  is zero/filler (the game overwrites some fields with pointers on save).

## The conversion

    .save = template_pc_save[0:616] + ps4_dat[0x40:]

The header must come from a native PC save **of the same file kind** (the
type tag at `0x228` must match: `0x802` for userdata, `0x82` for savegame).
The payload needs no transformation — it is platform-identical.

Mapping (active slot): `userdata_b.dat` -> `1.save`, `savegame_b.dat` -> `2.save`.

Reproducible script: `convert_wd.py` (checks the `nbCF` magic, takes the
header from a template PC save passed as argument):

```bash
python3 convert_wd.py userdata_b.dat  1.save.template 1.save
python3 convert_wd.py savegame_b.dat 2.save.template 2.save
```

## Finding the active slot

The PS4 save slot directory (`sdimg_SAVEDATA00`) contains slots `a` and `b`
(`userdata_a.dat`/`savegame_a.dat`, `userdata_b.dat`/`savegame_b.dat`) plus
`wdccinfo_`: the **active slot is the one listed first** in `wdccinfo_`
(here: slot `b`). Convert the active slot's files.

## Procedure (PC, Ubisoft Connect)

1. Close Watch Dogs **and Ubisoft Connect**, disable the Uplay/Ubisoft
   cloud sync.
2. Back up the existing `savegames/<account-guid>/274/` folder.
3. Replace `1.save` and `2.save` with the converted files (keep the exact
   names).
4. Relaunch the game: the PS4 progress appears. Re-enable cloud sync only
   after in-game validation.

PC save location:
- Windows (Ubisoft Game Launcher):
  `C:\Program Files (x86)\Ubisoft\Ubisoft Game Launcher\savegames\<account-guid>\274\`
- Linux (Heroic/Proton prefix):
  `<prefix>/drive_c/Program Files (x86)/Ubisoft/Ubisoft Game Launcher/savegames/<account-guid>/274/`

## Notes

- The PS4 save also contains `dlc1data.dat` (DLC data); the conversion
  covered `userdata` and `savegame` of the active slot only.
- The game regenerates the save GUID (the 32-hex-char field in the header)
  on its next save — a copied header is accepted.
- Watch Dogs 2 / Legion are separate titles (CUSA04294, CUSA13115); no
  conversion attempted for them here.

## Folder contents

- `convert_wd.py` — the converter (pure Python, stdlib only): checks the
  `nbCF` payload magic, prepends the 616-byte header taken from a template
  PC save passed as argument.
- `README.md` — this document.
