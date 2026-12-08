# How the English edition is made

This page explains how the repository turns a player's own River-ty Town disc into the English edition. Nothing from
the game is stored here: the tools read the player's original files, and the release carries only our changes.

## The pieces

| Path | What it does |
|---|---|
| `translation/*.csv` | The English text. Columns `id,en,jp_sha1,notes`: a string id, the English, a short SHA-1 of the Japanese source string (so a changed or different source is detected) and translator notes. No Japanese text is stored. |
| `tools/build.py` | Builds the English game folder from the disc's `River` folder and the CSVs (steps below). |
| `tools/compat_patch.py` | The modern-Windows fixes to `River.exe`. Every patch checks the original bytes first. |
| `tools/helpdoc.py`, `tools/hlp.py` | Read the original WinHelp file and write the English help as one HTML page, `River.HTM`. |
| `tools/patchkit.py` | Makes, applies, verifies and leak-checks the patch file. |
| `tools/release.py` | One command for a release: build, patch, leak check, helper, installer, `SHA256SUMS`. |
| `installer/` | The Inno Setup script and `rtsetup.cs`, a small C# helper that reads the player's disc or image, checks it, applies the patch and rips the CD audio. |

## Build steps (`tools/build.py`)

1. **Compatibility patches** (`compat_patch.py`):
   - **Windows NT check:** the game refused to start on NT-based Windows (every modern version). One jump is changed.
   - **CD check:** the check for the CD-audio track lengths is skipped, so the disc need not be in the drive.
   - **Music:** the MCI `cdaudio` device is replaced by the built-in `waveaudio` device. It plays
     `Music\02.wav`-`05.wav`, which Setup rips from the player's disc image. Nine one-byte flag changes and a
     33-byte routine do this.
   - **Help:** both `WinHelpA` calls go to a short routine that opens `River.HTM` in the default browser, as a
     `file:///` URL. Windows 10 and 11 no longer include WinHelp.
   - **Questionnaire:** the save dialog no longer defaults to the floppy drive `A:\`.
   - **Strict memory protection (DEP):** the game ran a `cpuid` instruction from the stack, which crashes when DEP
     is enforced for all programs. The two call sites now run `cpuid` inline.
   - **Working folder:** at start the game sets its working folder to its own folder, so a shortcut or another
     program that starts it from elsewhere still finds its data files.
   - **Fixed load address:** the exe is marked as having no relocations, so Windows never moves it (some of our
     patches use absolute addresses). This also keeps it working where Mandatory ASLR is switched on.
   - **Modern controls:** the build writes `River.exe.manifest` next to the exe (the exe has none of its own), so
     buttons, radio buttons and checkboxes use the modern Windows style. Without it, Windows 10 and 11 draw the old
     radio and check glyphs squashed into the game's small controls.
2. **Resources:** menus, dialogs and string tables are rebuilt in English. The dialog font is changed from MS Gothic
   to Microsoft Sans Serif 7 pt, which every Windows has and which has the same dialog units (6x12 px at 96 dpi).
   Four dialogs used MS PGothic, whose units are wider (7x12 px), so they come out narrower in English; their
   layouts are adjusted where a picture drawn at a fixed pixel size would overlap (`dlgfit.OVERRIDES`). `tools/dlgfit.py` widens or moves
   controls where English needs more room. Changed resources are written to a new section; unchanged ones stay put.
3. **Program strings** (`tools/datastr.py`): each string is replaced in place if the English fits. Otherwise it is
   moved to the new section and every pointer to it is rewritten, using the relocation table. Strings inside
   fixed-size records must fit their field.
4. **Code-drawn text:** the font face becomes Tahoma, and the character set becomes `ANSI_CHARSET` instead of
   `SHIFTJIS_CHARSET` (`DEFAULT_CHARSET` would let Windows pick a Japanese or Chinese font on PCs set to those
   languages).
5. **Money** (`tools/money.py`): amounts are printed in English units instead of Japanese ones (cho, oku, man):
   in full ("300,000,000,000 yen"), or in millions, billions or trillions where the game had used its short form
   ("300.0 billion yen").
6. **Data files:** the wildlife guide (`Zukan.csv`), the species list (`Seibutu.csv`) and the map and river names
   (`Map210.dat`, `Map310.dat`).
7. **Pictures with text:** 11 bitmaps get English labels. `tools/image_specs.py` lists every label.
   - Flat panels are relabelled with the game's own palette.
   - Photos and artwork are inpainted, then the English is drawn with anti-aliasing (`imgpaint.py`).
8. **Help:** `River.HTM` is written from the original help's structure and `translation/help.csv`. The text is
   complete; the help's screenshots are left out because they show the Japanese interface.

`tools/check_translation.py` checks the CSVs:
- every id still exists, and its source hash matches;
- the English is ASCII;
- `printf`-style specifiers match the source in number, order and type;
- byte limits are respected;
- rows marked "same as" agree.

## The patch (`riverty-english-patch/1`)

`dist/patch.json` has one entry per known disc build, keyed by the SHA-256 of its original `River.exe`. For each
changed file it lists:
- the hash of the original;
- the hash and size of the result;
- **copies** `[dst, src, len]`: ranges taken from the player's own original file;
- **runs** `[offset, hex]`: our new bytes.

The installer refuses any original whose hash doesn't match, and checks every result against its expected hash.

**Leak check:** `release.py` fails if any piece of our new bytes 32 bytes or longer also occurs anywhere in the
original game files. So the patch cannot carry the game's own data.

## The installer

`RiverTyTown-English-Setup-<version>.exe` is an Inno Setup 6 installer. It installs for the current user only (no
administrator rights) into `%LOCALAPPDATA%\Programs\River-ty Town English`.

Its helper, `rtsetup.exe`, reads the source the player picks:
- the disc in a drive;
- a folder;
- a `.img`/`.ccd`, `.bin`/`.cue`, `.iso`, `.mds`/`.mdf` or `.nrg` image.

The helper then:
1. checks every file of the `River` folder against `dist/payload.csv` (path, size and SHA-256 of each original file);
2. applies the patch into a staging folder and verifies the results;
3. if the image has the CD-audio tracks, rips them to WAV and turns music on in `RIVER.ini`.

Setup then copies the staged folder into place. Uninstalling keeps the player's saves in `USR\`.

## Testing

Each release is checked with (the test scripts are not part of this repository):

- a resource round trip: the resource reader and writer rebuild the original resources byte for byte;
- a full test in Windows Sandbox, a clean English Windows 11 with no Japanese support, which:
  - runs a silent install from the player's image and checks every installed file;
  - launches the game twice from the Start menu;
  - opens the startup dialog, the wildlife guide, About and Help;
  - saves a file, uninstalls, and checks that the save was kept.

## Translation conventions

- **English style:** American spelling and the serial comma.
- **Case:** Title Case for window titles, buttons and group boxes; sentence case for labels, radio buttons and check
  boxes.
- **Menus:** "..." only on menu items that open a dialog.
- **River-engineering terms** follow the English used by Japan's Ministry of Land, Infrastructure, Transport and
  Tourism: levee, super levee, retarding basin, floodway, intake weir, revetment, fish ladder.
- **Species:** current English common names, checked against the scientific names:
  - birds: IOC and Clements;
  - fish: FishBase;
  - others: the standard databases for each group.
- **Place names:** the game's fictional towns and rivers keep their Japanese names in romaji.
