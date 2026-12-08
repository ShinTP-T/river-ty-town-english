"""Write the announcement kit into dist/kit/: ready-to-paste text for each site, plus a checklist.

  python -I tools/release_kit.py --repo https://github.com/<account>/<repo> [--version 1.0.0] [--shots <folder>]

Nothing is posted anywhere: the files are for the maintainer to copy into each site's own submission form.
--shots copies the PNG screenshots of a folder into dist/kit/screenshots/ (optional).
"""
import argparse
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

TITLE = "River-ty Town English Edition"
ONE_LINE = "English translation and modern-Windows fix for River-ty Town (1997), a Japanese river-management simulation."
SHORT = (
    "River-ty Town (Artdink / Keihin Work Office, Ministry of Construction, 1997) is a Japanese Windows 95 simulation "
    "about managing a river and the town beside it: supply water, hold back floods, clean up pollution and protect the "
    "wildlife. This patch translates the game into English and makes it run properly on Windows 10 and 11."
)
LONG = """\
River-ty Town (Japanese title Ribaati Taun) is a 1997 river-management simulation for Windows 95, made by Artdink
for the Keihin Work Office of Japan's Ministry of Construction. You take charge of a river and the town beside it:
draw canals from intake weirs, build water treatment plants, levees, retarding basins, a dam and a floodway, survey
the residents and the wildlife, and keep the town safe, supplied and green over the years. Four maps, four advisors,
and a 100-creature wildlife guide.

What this edition does
- Translates everything on screen into English: menus, dialogs, advisor and resident messages, the wildlife guide,
  map and place names, the help, and every picture that contains Japanese text (redrawn in English).
- Runs on Windows 10 (32- or 64-bit) and Windows 11 with no Japanese language support: no CD needed after
  install, music from your disc's audio tracks (install from a disc image that includes them, such as .img/.ccd or
  .bin/.cue), help opened in your web browser, modern Windows buttons and checkboxes.
- The game's own code and balance are otherwise unchanged.

How it works
You need your own copy of the original Japanese CD-ROM (or a disc image: .img/.ccd, .bin/.cue, .iso, .mds/.mdf,
.nrg, or a folder). The installer checks every file against the original release, builds the English edition from
your disc and installs it for your user account. Nothing from the game is distributed.

Credits: English edition by JWS, with Claude (Anthropic) as translator, reviewer and engineer.
Not affiliated with or endorsed by Artdink, Keihin Work Office or the Ministry of Land, Infrastructure, Transport and
Tourism.
"""
FACTS = """\
Game:            River-ty Town (Ribaati Taun)
Original:        1997, Windows 95, Japanese
Developer:       Artdink Corporation
Publisher:       Keihin Work Office, Ministry of Construction (Japan)
Genre:           Simulation / management
Patch type:      Translation (English) + compatibility fix
Status:          Complete (interface, messages, help, wildlife guide, graphics with text; the logo subtitle and
                 a few voice sounds stay in Japanese)
Version:         {version}
Release date:    (date you publish)
Author:          JWS
Requires:        Original Japanese CD-ROM or a disc image of it; Windows 10 or 11
Download:        {repo}/releases
Source/readme:   {repo}
License:         MIT (code), CC BY 4.0 (English text)
"""

SITES = {
    "1_github_release.md": """\
# {title} {version}

An unofficial English translation of River-ty Town (Artdink, 1997), a Japanese simulation about running a river and the town beside it. It also makes the game run on Windows 10 and 11.

**You need** your own copy of the original Japanese game: the CD or a disc image of it.

## Install
1. Download `RiverTyTown-English-Setup-{version}.exe` below.
2. Run it. If Windows says "Windows protected your PC", click **More info**, then **Run anyway**. The installer isn't signed.
3. Choose your disc image file, CD drive or a folder with the CD's files. Setup checks it and never changes it.
4. Start **River-ty Town (English)** from the Start menu.

**Music:** only a disc image with the CD audio tracks (.img/.ccd or .bin/.cue) gives you music. Choose the image file itself; you don't need to mount it. A CD, an .iso or a folder works, but without music.

New to the game? See the [README]({repo}#readme) and the [player's guide]({repo}/blob/main/docs/GUIDE.md).

## Downloads
- `RiverTyTown-English-Setup-{version}.exe`: the installer
- `SHA256SUMS`: optional, to check your download
- `LICENSE.md`: the license (MIT for the code, CC BY 4.0 for the English text; the game itself is not covered)
""",
    "2_romhack_ing.txt": """\
WHERE: romhack.ing (log in; submit a new translation entry)

Title:        {title}
Game:         River-ty Town
Platform:     PC (Windows)
Type:         Translation
Language:     English
Version:      {version}
Status:       Complete
Author:       JWS

Short description:
{one}

Description:
{long}
Links:
- Download: {repo}/releases
- Readme / source: {repo}

Patch file to upload (if the form wants a file): RiverTyTown-English-Setup-{version}.exe
(The installer contains no game data; it patches the player's own disc.)
Screenshots: see screenshots/ in this kit (title screen, map, a build dialog, wildlife guide, help).
""",
    "3_romhackplaza.txt": """\
WHERE: romhackplaza.org (log in; submit a translation; category "PC (Windows)")

Title:        {title}
Game name:    River-ty Town
Platform:     PC (Windows)
Language:     English
Status:       Complete
Version:      {version}
Author(s):    JWS
Release site: {repo}

Description:
{long}
Upload: RiverTyTown-English-Setup-{version}.exe (no game data inside) or link to {repo}/releases
Screenshots: screenshots/ in this kit.
""",
    "4_pcgamingwiki.txt": """\
WHERE: pcgamingwiki.com, page "River-ty Town" (create it if missing; log in first).
Edit by hand. Suggested wikitext for the sections below (check the current templates on similar pages first).

In the Localizations table:
{{{{L10n|content=
{{{{L10n/switch
 |language  = English
 |interface = hackable
 |audio     = n/a
 |subtitles = hackable
 |notes     = Fan translation, [{repo} River-ty Town English Edition].
 |fan       = true
}}}}
}}}}

In "Essential improvements" (or Issues fixed):
===English patch and modern Windows fix===
{{{{Fixbox|description=Install the English Edition|ref=|fix=
# Download the installer from [{repo}/releases the release page].
# Run it and choose your original disc, disc image or folder. It translates the game, removes the CD check and makes it run on Windows 10 and 11.
}}}}
""",
    "5_short_post.txt": """\
For forums, Reddit, Discord or social posts (post from your own account):

{title} {version} is out: a complete English translation of River-ty Town, a 1997 Japanese river-management
sim (Artdink / Ministry of Construction), now running on Windows 10/11. Bring your own disc or disc image.
{repo}
""",
}
CHECKLIST = """\
Announcement checklist for {title} {version}
(Nothing in this kit has been posted. Each site needs you to log in and paste the text yourself.)

[ ] GitHub: publish the release with 1_github_release.md as the notes; attach the installer, SHA256SUMS and LICENSE.md.
[ ] GitHub repo: set the description to the one-line summary and add topics:
      fan-translation english-translation translation-patch windows-95 retro-games simulation-game japanese
[ ] romhack.ing: 2_romhack_ing.txt
[ ] RomHack Plaza: 3_romhackplaza.txt
[ ] PCGamingWiki: 4_pcgamingwiki.txt (hand edit)
[ ] Optional: forums or Reddit communities that welcome fan translations and retro PC games, with
    5_short_post.txt (check each community's self-promotion rules first)

Not used: romhacking.net (closed to new submissions; check before posting), recomp.fyi (lists recompilation
projects; this is a translation patch).

Privacy: everything here names only "JWS" and links only to the GitHub repo. Post from accounts that don't show your
real name.

One-line summary:
{one}

Facts (for any form that asks):
{facts}"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True, help="public GitHub URL, e.g. https://github.com/<account>/<repo>")
    ap.add_argument("--version", default="1.0.0")
    ap.add_argument("--shots", type=Path, help="folder of PNG screenshots to include")
    ap.add_argument("--out", type=Path, default=ROOT / "dist" / "kit")
    a = ap.parse_args()
    repo = a.repo.rstrip("/")
    v = dict(title=TITLE, version=a.version, repo=repo, one=ONE_LINE, short=SHORT, long=LONG,
             facts=FACTS.format(version=a.version, repo=repo))
    a.out.mkdir(parents=True, exist_ok=True)
    for name, body in SITES.items():
        text = body.format(**v)
        assert text.isascii(), name
        (a.out / name).write_text(text, encoding="ascii", newline="\r\n")
    (a.out / "0_CHECKLIST.txt").write_text(CHECKLIST.format(**v), encoding="ascii", newline="\r\n")
    if a.shots:
        d = a.out / "screenshots"
        d.mkdir(exist_ok=True)
        for p in sorted(a.shots.glob("*.png")):
            shutil.copy2(p, d / p.name)
    print("kit:", a.out)


if __name__ == "__main__":
    main()
