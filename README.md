<p align="center">
  <img src="docs/media/banner.png" alt="River-ty Town - English Edition" width="100%">
</p>

<p align="center">
  <a href="../../releases/latest"><img alt="Download" src="https://img.shields.io/badge/download-Setup%201.0.0-7ec8e8?style=for-the-badge&labelColor=16232d"></a>
  &nbsp;
  <img alt="Windows 10 and 11" src="https://img.shields.io/badge/windows-10%20%7C%2011-2b3a44?style=for-the-badge&labelColor=16232d">
  &nbsp;
  <img alt="Translation 100%" src="https://img.shields.io/badge/translation-100%25-2b3a44?style=for-the-badge&labelColor=16232d">
  &nbsp;
  <a href="LICENSE.md"><img alt="MIT and CC BY 4.0" src="https://img.shields.io/badge/license-MIT%20%2B%20CC%20BY-2b3a44?style=for-the-badge&labelColor=16232d"></a>
</p>

<p align="center">
  <a href="#highlights">Highlights</a> &nbsp;&middot;&nbsp;
  <a href="#screenshots">Screenshots</a> &nbsp;&middot;&nbsp;
  <a href="#installing">Install</a> &nbsp;&middot;&nbsp;
  <a href="#your-first-town">First town</a> &nbsp;&middot;&nbsp;
  <a href="docs/GUIDE.md">Player's guide</a> &nbsp;&middot;&nbsp;
  <a href="#how-it-works">How it works</a>
</p>

<br>

**River-ty Town** (*Ribaati Taun*, Artdink, 1997) is a river-management simulation made for the Keihin Work Office
of Japan's Ministry of Construction. You take charge of a river and the town beside it: bring in water, hold back
floods, clean up pollution and protect the wildlife, while the town grows and its residents tell you what they think.

It never came out in English. This project changes that: a complete translation of the Japanese Windows 95 game,
made to run properly on Windows 10 and 11.

> [!NOTE]
> This is an unofficial fan project, not affiliated with or endorsed by Artdink, the Keihin Work Office or the
> Ministry of Land, Infrastructure, Transport and Tourism (formerly the Ministry of Construction). **You need your own copy of the original Japanese game.**
> Nothing from the game is in this repository: Setup builds the English edition from your disc.

## Highlights

<table>
<tr>
<td width="50%" valign="top">

### Every word in English
Menus, dialogs, advisor messages, the help, the **100-creature wildlife guide** and every picture with Japanese
text. Amounts read **300.0 billion yen**.

### Re-laid out for English
Dialogs re-laid out where English needed more room, so nothing is cut off or overlapping.

### Safe, one-click Setup
Checks your disc file by file, never changes it, needs no administrator rights, uninstalls cleanly and keeps your
saved towns.

</td>
<td width="50%" valign="top">

### Made for modern Windows
Runs on Windows 10 and 11 with no Japanese language settings and no CD in the drive. The help opens in your web
browser.

### The music, too
Setup copies the four CD audio tracks from your disc image (`.img`/`.ccd` or `.bin`/`.cue`), so the music plays
from your hard drive.

### A real player's guide
A [complete guide](docs/GUIDE.md), checked against a full playtest: every map, facility, cost and message explained.

</td>
</tr>
</table>

## Screenshots

<p align="center">
  <img src="docs/media/gameplay.png" alt="Keihin City beside the river, with a canal, water plant and roads" width="100%">
  <br><sub>Keihin City on Map 1 (Development), captured at 2x.</sub>
</p>

<p align="center">
  <img src="docs/media/wildlife.png" alt="The Wildlife Guide: the Common Kingfisher" width="65%">
  <br><sub>The <b>Wildlife Guide</b>: 100 birds, fish and other creatures to find.</sub>
</p>

<table>
<tr>
<td width="50%" valign="top" align="center">
<img src="docs/media/new_game.png" alt="Choosing one of four maps" width="100%"><br><sub><b>New Game</b> &middot; Four maps, each with its own problem to solve.</sub><br><br>
<img src="docs/media/budget.png" alt="The Budget Window" width="100%"><br><sub><b>Budget Window</b> &middot; What every facility has cost you this term.</sub><br><br>
<img src="docs/media/info.png" alt="The Info Window" width="100%"><br><sub><b>Info Window</b> &middot; Population, funds and the six-way rating chart.</sub><br><br>
</td>
<td width="50%" valign="top" align="center">
<img src="docs/media/advisor.png" alt="The advisor explains dams" width="100%"><br><sub><b>Advisors</b> &middot; Your advisor explains each facility and comments on your town.</sub><br><br>
<img src="docs/media/dam.png" alt="Building a dam" width="100%"><br><sub><b>Dams and floodways</b> &middot; Five- to ten-year projects costing billions of yen.</sub><br><br>
<img src="docs/media/watch.png" alt="The Watch Window" width="100%"><br><sub><b>Watch Window</b> &middot; Keep an eye on up to four spots on the map.</sub><br><br>
</td>
</tr>
</table>

## Installing

| Step | What to do |
|---|---|
| **You need** | Windows 10 (32- or 64-bit) or 11 &middot; your copy of the original Japanese **River-ty Town** CD-ROM, or a disc image of it |
| **1. Download** | `RiverTyTown-English-Setup-1.0.0.exe` from [Releases](../../releases/latest) |
| **2. Run it** | Windows may say "Windows protected your PC" because the installer isn't signed: click **More info**, then **Run anyway** |
| **3. Choose your disc** | Pick your disc image file, your CD drive, or a folder with a copy of the CD's files. Setup checks every file against the 1997 original and tells you if something doesn't match. Your disc or image is never changed. **For music, choose a disc image file (see below)** |
| **4. Play** | Start **River-ty Town (English)** from the Start menu |

> [!TIP]
> **For music, install from a disc image with the CD audio tracks** (`.img`/`.ccd` or `.bin`/`.cue`). Choose the image
> file itself with **Disc image file...**; you don't need to mount it. A CD drive, an `.iso` or a copied folder
> installs the game without music.

Setup installs for your user account only, by default into `%LOCALAPPDATA%\Programs\River-ty Town English`.
To check your download (optional), compare it with `SHA256SUMS` on the [Releases](../../releases/latest) page:
`certutil -hashfile RiverTyTown-English-Setup-1.0.0.exe SHA256`.

## Your first town

The [player's guide](docs/GUIDE.md) has a 30-minute Quick Start. The short version:

1. In the **Startup** window, click **New Game**, choose **Development** (Map 1) and click **Start**. Pick an advisor
   and read the message: it describes the map and its main problem.
2. **Bring water first.** Choose **Build > Canal...**, click a white dot on the river for the intake weir, then lead
   the canal across the land with the blue dots and back to the river at a red dot. Then build a **Water Treatment
   Plant** beside the canal. The town grows where it has water.
3. **Watch the results.** Open the **Info**, **Budget**, **Watch** and **Overview Map** windows from the **View**
   menu, and run a **Survey > Residents' Views...** to see what people think.

Press **Ctrl+S** to save. One in-game year takes about 23 real minutes.

<details>
<summary><b>Playing on a modern PC</b></summary>
<br>

- The game opens maximized, in an ordinary window that you can resize, move or minimize.
- **Help > Help Topics** (or F1) opens the English help in your web browser. Windows 10 and 11 no longer include the
  old Windows Help program the game was written for.
- If your PC has no sound device at all, the game says so once at start. Click **OK** and play on without sound.
- Install the game in a folder with a short, plain name (Setup checks this): the 1997 program can't read long paths
  or unusual characters. If Setup objects to the default folder, use one like `C:\Games\River-ty Town English`.

</details>

<details>
<summary><b>Known issues</b></summary>
<br>

- The game was drawn for 800x600 screens. On large high-DPI displays Windows enlarges it, so it can look soft.
- The help is text only: the original help's screenshots show the Japanese interface and are not included.
- The small Japanese lettering under the River-ty Town logo is part of the logo artwork and is kept, as are the
  game's few short voice sounds.
- Reinstalling resets the game's settings (music, sound, background). Your saved towns are kept.
- A bug in the original 1997 game: opening a saved town or starting a new game while a "... has disappeared" picture
  message is on screen can crash the game. Close the message first. See
  [Bugs in the original game](docs/ORIGINAL_BUGS.md).

</details>

<details>
<summary><b>Troubleshooting</b></summary>
<br>

- **Windows blocks the installer and there is no "Run anyway":** your PC uses **Smart App Control**, which can't make exceptions for
  single programs. Install on a PC without it.
- **"Setup's helper program didn't run":** your antivirus or Smart App Control blocked it. Allow it in your
  antivirus, then run Setup again.
- **"... doesn't match the original River-ty Town disc":** make a new image of your disc. Setup only accepts the
  1997 Japanese Windows release.
- **No music:** you installed from a CD drive, an `.iso` file or a folder, which have no CD audio tracks. Make an
  `.img`/`.ccd` or `.bin`/`.cue` image of your disc with a disc-ripping program and run Setup again. Your saved
  towns are kept.

To report a problem, [open an issue](../../issues/new/choose). For Setup problems, also attach the newest
`Setup Log ....txt` from your Temp folder (type `%TEMP%` in the File Explorer address bar to open it).

</details>

<details>
<summary><b>Uninstalling</b></summary>
<br>

In **Windows Settings > Apps > Installed apps**, find **River-ty Town (English)** and choose **Uninstall**. Your saved
towns in the game's `USR` folder are kept.

</details>

## How it works

```mermaid
flowchart LR
    A["Your disc<br><sub>image, drive or folder</sub>"] --> B["Check<br><sub>every file against<br>the 1997 original</sub>"]
    B --> C["Translate<br><sub>English text, pictures,<br>compatibility fixes</sub>"]
    C --> D["Music<br><sub>CD audio tracks<br>copied to files</sub>"]
    D --> E["Install<br><sub>per user, no admin</sub>"]
```

The release contains **patches, not game files**. The build turns the English text and tools in this repository into
binary differences against the original files; Setup applies them to your copy. A leak check in the release build
makes sure no piece of the original game longer than 31 bytes ends up in the download.

<details>
<summary><b>What was changed</b></summary>
<br>

| Area | Change |
|---|---|
| Text | Every menu, dialog, message and help page in English; map and place names in romaji; creature names checked against their scientific names |
| Pictures | Every picture with Japanese text redrawn in English (title screen, map cards, credits and others) |
| Layout | Dialogs and game-drawn windows re-laid out to fit English |
| Money | Amounts in English units ("300,000,000,000 yen", or "300.0 billion yen" where space is short) |
| Windows | Runs on Windows NT-based systems (every modern Windows), no crash with strict memory protection, no CD needed, modern button style |
| Music and help | Music plays from files; the help opens in a web browser |
| Questionnaire | **File > Fill In Questionnaire** no longer offers a floppy drive as the place to save |

The game's own rules and balance are unchanged. [docs/DESIGN.md](docs/DESIGN.md) explains how it all works.

</details>

<details>
<summary><b>Building from source</b></summary>
<br>

Requires Windows (for its fonts and the .NET Framework 4.8 C# compiler), Python 3.12+ with `pefile`, `numpy` and
`Pillow`, Inno Setup 6.3 or later, a git clone of this repository (not a ZIP download) and the `River` folder from
your own disc.

```powershell
# Build an English game folder, for testing
python -I tools/build.py <disc>/River build/en

# Build the release: installer, SHA256SUMS, patch.json, payload.csv
python -I tools/release.py --river <disc>/River
```

| Folder | Contents |
|---|---|
| `translation/` | The English text: one row per string with its ID, a short hash of the source string, and the English |
| `tools/` | Build, compatibility fixes, dialog layout, money format, pictures, help, patch and release |
| `installer/` | Setup (Inno Setup script) and its helper program (C#) |
| `docs/` | Player's guide, design notes and the list of bugs in the original game |

No Japanese source text is stored in this repository.

</details>

## Credits

**River-ty Town** (c) 1997 Artdink Corporation / Keihin Work Office, Ministry of Construction. Developed by Artdink.
All rights to the game belong to their respective owners.

**English edition** by JWS, with Claude (Anthropic) as translator, reviewer and engineer. Installer built with Inno
Setup by Jordan Russell and Martijn Laan. Our code is MIT-licensed and our English text is CC BY 4.0; the game itself
is not covered. See [LICENSE.md](LICENSE.md).

<p align="center"><sub>Made with care for a quiet, thoughtful 1997 game about rivers and the towns beside them.</sub></p>
