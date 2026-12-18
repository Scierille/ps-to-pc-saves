# Dead Island 2 — PS5 save -> PC: no conversion needed

*A set of scripts and information to convert PS4 & PS5 saves to PC.*

**Dead Island 2 (2023)**, Steam app **934700**, PS5 save **PPSA03099**.

## Result

**No conversion required.** Dead Island 2 is an Unreal Engine 4 game; its save
is a single SaveGame file whose container format is identical on PS5 and PC
(same markers, same zstd-compressed payload layout — verified by header
comparison). The decrypted PS5 save file is copied **as-is** into the PC save
folder: the PC game loads it and re-saves in its own format on the next
in-game save. Confirmed working in-game.

## Procedure

1. From the decrypted PS5 save (PPSA03099), take `ue4savegame.dpx.sav`.
2. Close the game and **disable Steam Cloud** (Auto-Cloud is enabled for this
   game — a `steam_autocloud.vdf` file sits in the save folder).
3. Back up the existing PC save folder.
4. Copy the file into the PC save folder, renamed to **`DeadIsland2SaveGame.sav`**
   (the filename the PC game expects):
   - Windows: `%LOCALAPPDATA%\DeadIslandSteam\Saved\SaveGames\`
   - Linux/Proton: `Steam/steamapps/compatdata/934700/pfx/drive_c/users/steamuser/AppData/Local/DeadIslandSteam/Saved/SaveGames/`
5. Launch the game, load the save, play. Re-enable Steam Cloud only after
   in-game validation.

## Notes

- **Achievements**: importing the PS5 save on Steam also pops nearly all
  achievements that were already unlocked on PS5.
- The save container (start/end markers, "Zstd" tag, zstd frame, checksum
  fields) is the same on both platforms; only the content and header
  version/checksum fields differ. The PC game accepts the PS5-written file
  and rewrites it on the next save.
- **PS4** Dead Island 2 saves can come in a packed form that may need
  unpacking first — third-party tool `di2-unpacker`
  (https://github.com/hzhreal/, based on BawsDeep's di2-checksums:
  https://gitlab.com/BawsDeep/di2-checksums). Not needed for the decrypted
  PS5 file.
- No script in this folder: there is nothing to convert.

## Folder contents

- `README.md` — this document.
