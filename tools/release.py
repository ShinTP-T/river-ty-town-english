"""Build the release into dist/ (git-ignored): one command.

  python -I tools/release.py --river <disc>/River [--version 1.0.0] [--iscc <ISCC.exe>]

Inno Setup's ISCC.exe is taken from --iscc, else the usual Inno Setup 6 folders (Program Files, Program Files (x86),
%LOCALAPPDATA%\\Programs), else PATH.
Steps, each of which stops the release on failure:
  repository check (no Japanese text and no developer-machine paths in tracked files)
  -> translation check (tools/check_translation.py, with a workbook extracted from --river into build/check)
  -> tools/build.py (into build/release; the help must be complete)
  -> dist/payload.csv (path,size,sha256 of every file of the disc's River folder)
  -> dist/patch.json (tools/patchkit.py make) -> leak check (tools/patchkit.py check)
  -> dist/rtsetup.exe (installer/build_rtsetup.py) -> dist/RiverTyTown-English-Setup-<ver>.exe (Inno Setup)
  -> dist/SHA256SUMS -> dist/kit/ (announcement texts, only with --repo; tools/release_kit.py).
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "installer"))
import build_rtsetup  # noqa: E402
import patchkit  # noqa: E402

CJK = re.compile("[\u3000-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uff00-\uffef]")
# Generic machine-detail patterns. Identity patterns (this machine's names and folders) are added at run time by
# private_patterns(), so the repository never has to contain them.
GENERIC = [r"\b[a-z]:[\\/]+(users|documents and settings)[\\/]", r"/[a-z]/users/", r"\\\\[\w.-]+\\[\w$.-]+",
           r"AppData[\\/]+Local[\\/]+Temp", r"\b[\w.+-]{2,}@[\w-]{2,}(\.[\w-]+)*\.[a-z]{2,}\b"]
EMAIL_OK = re.compile(r"(?i)noreply@")


def private_patterns():
    """GENERIC + this machine's own identity (environment, repository path) + work/private_patterns.txt
    (git-ignored; one regular expression per line, # for comments)."""
    pats = list(GENERIC)
    for var in ("COMPUTERNAME", "USERPROFILE", "USERDOMAIN"):
        v = os.environ.get(var, "")
        if len(v) >= 3:
            pats.append(re.escape(v))
            pats.append(re.escape(v.replace("\\", "/")))
    user = os.environ.get("USERNAME", "")
    if len(user) >= 3:  # shorter names can't be searched for without matching ordinary words
        pats.append(r"\b" + re.escape(user) + r"\b")
    for p in (str(ROOT), str(ROOT.parent)):
        if len(p) > 3:
            pats += [re.escape(p), re.escape(p.replace("\\", "/"))]
    extra = ROOT / "work" / "private_patterns.txt"
    if extra.exists():
        pats += [ln.strip() for ln in extra.read_text(encoding="utf-8").splitlines() if ln.strip() and not ln.startswith("#")]
    return re.compile("(?i)" + "|".join(f"(?:{p})" for p in pats))


def private_hits(text: str, rx) -> bool:
    return any(not EMAIL_OK.search(m.group(0)) for m in rx.finditer(text))


def sha_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def find_iscc(given):
    if given:
        return Path(given)
    for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"),
                 os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs")):
        if base and (Path(base) / "Inno Setup 6" / "ISCC.exe").exists():
            return Path(base) / "Inno Setup 6" / "ISCC.exe"
    found = shutil.which("ISCC")
    if found:
        return Path(found)
    raise SystemExit("Inno Setup 6 not found: install it, or pass --iscc <path to ISCC.exe>")


def repo_check(rx):
    """Files that would be published (tracked, or new and not ignored) must hold no Japanese text and nothing from
    the developer's machine."""
    out = subprocess.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=ROOT,
                         capture_output=True, check=True).stdout
    bad = []
    for name in sorted(set(filter(None, out.decode("utf-8").split("\0")))):
        if not (ROOT / name).is_file():
            continue
        data = (ROOT / name).read_bytes()
        if data[:8] == b"\x89PNG\r\n\x1a\n":
            # README pictures: no metadata chunks at all, and no private detail in any readable run of bytes
            i, meta = 8, []
            while i + 8 <= len(data):
                size, kind = struct.unpack(">I4s", data[i:i + 8])
                if kind in (b"tEXt", b"iTXt", b"zTXt", b"eXIf", b"tIME"):
                    meta.append(kind.decode())
                i += 12 + size
            runs = b"\n".join(re.findall(rb"[\x20-\x7e]{4,}", data)).decode("ascii")
            if meta or private_hits(runs, rx):
                bad.append(f"{name}: metadata {meta}" if meta else f"{name}: private detail")
            continue
        text = data.decode("utf-8", "replace")
        for n, line in enumerate(text.splitlines(), 1):
            if CJK.search(line) or private_hits(line, rx):
                bad.append(f"{name}:{n}")
    if bad:
        raise SystemExit("REPO CHECK FAILED (Japanese text or a private detail in files to be published):\n  "
                         + "\n  ".join(bad[:40]))


def output_check(rx, *paths):
    """What players download or get installed must not carry anything from the developer's machine either: every file
    of the given folders, read as ASCII/UTF-8 and as UTF-16LE (Windows resources)."""
    bad = []
    for path in paths:
        for p in (sorted(path.rglob("*")) if path.is_dir() else [path]):
            if not p.is_file():
                continue
            b = p.read_bytes()
            runs8 = b"\n".join(re.findall(rb"[\x20-\x7e]{4,}", b)).decode("ascii")    # text runs, like `strings`
            runs16 = "\n".join(m.decode("utf-16-le") for m in re.findall(rb"(?:[\x20-\x7e]\x00){4,}", b))
            for text in (runs8, runs16):
                if private_hits(text, rx):
                    bad.append(str(p))
                    break
    if bad:
        raise SystemExit("OUTPUT CHECK FAILED (a private detail in the release files):\n  " + "\n  ".join(bad))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--river", type=Path, required=True, help="the River folder of your own disc (or a copy of it)")
    ap.add_argument("--version", default="1.0.0")
    ap.add_argument("--iscc", help="path to Inno Setup 6's ISCC.exe")
    ap.add_argument("--repo", help="public GitHub URL; also writes the announcement kit into dist/kit")
    a = ap.parse_args()
    # rtsetup.exe's file version is written in installer/rtsetup.cs; it must match the release (bump it by hand)
    want = ".".join((a.version.split(".") + ["0"] * 4)[:4])
    cs = (ROOT / "installer/rtsetup.cs").read_text(encoding="utf-8")
    vers = re.findall(r'Assembly(?:File)?Version\("([\d.]+)"\)', cs)
    if len(vers) != 2 or set(vers) != {want}:
        raise SystemExit(f"installer/rtsetup.cs AssemblyVersion/AssemblyFileVersion must be {want} for --version {a.version}")
    iscc = find_iscc(a.iscc)
    river, dist, built = a.river.resolve(), ROOT / "dist", ROOT / "build" / "release"
    if not (river / "River.exe").exists():
        raise SystemExit(f"{river} has no River.exe: pass the disc's River folder")

    print("== repository check")
    rx = private_patterns()
    repo_check(rx)

    print("== translation check")
    chk = ROOT / "build" / "check"
    chk.mkdir(parents=True, exist_ok=True)
    subprocess.run([sys.executable, "-I", str(ROOT / "tools/extract.py"), str(river), str(chk / "workbook.json")],
                   check=True, stdout=subprocess.DEVNULL)
    r = subprocess.run([sys.executable, "-I", str(ROOT / "tools/check_translation.py"), "--river", str(river),
                        "--workbook", str(chk / "workbook.json")], capture_output=True, text=True, encoding="utf-8")
    print((r.stdout.strip().splitlines() or [r.stderr])[-1])
    if r.returncode != 0 or " 0 errors, 0 warnings" not in r.stdout:
        raise SystemExit("TRANSLATION CHECK FAILED:\n" + r.stdout + r.stderr)

    dist.mkdir(exist_ok=True)
    for f in dist.iterdir():  # empty it, but keep the folder itself (a Sandbox mapping may hold it open)
        shutil.rmtree(f) if f.is_dir() else f.unlink()

    print("== build")
    b = subprocess.run([sys.executable, "-I", str(ROOT / "tools/build.py"), str(river), str(built)],
                       capture_output=True, text=True, encoding="utf-8")
    print(b.stdout[-1500:], b.stderr[-1500:], sep="")
    if b.returncode != 0:
        raise SystemExit("BUILD FAILED (is the game running from build/release?)")
    help_line = next((ln for ln in b.stdout.splitlines() if ln.startswith("help:")), "")
    if " 0 untranslated, 0 stale, 0 non-ASCII" not in help_line:
        raise SystemExit("HELP CHECK FAILED: " + (help_line or "no help summary from build.py"))

    print("== payload.csv")
    rows = [(("River/" + p.relative_to(river).as_posix()), p.stat().st_size, sha_file(p))
            for p in sorted(river.rglob("*")) if p.is_file()]
    (dist / "payload.csv").write_text("path,size,sha256\n" + "".join(f"{r},{s},{h}\n" for r, s, h in rows),
                                      encoding="ascii", newline="\n")
    print(f"{len(rows)} files, {sum(s for _, s, _ in rows):,} bytes")

    print("== patch.json")
    patch = patchkit.make(river, built, "River-ty Town (1997 Japanese release)")
    (dist / "patch.json").write_text(json.dumps(patch, separators=(",", ":")), encoding="utf-8")
    files = [f["name"] for b in patch["builds"].values() for f in b["files"]]
    print(f"{len(files)} files: {', '.join(files)}; {(dist / 'patch.json').stat().st_size:,} bytes")

    print("== leak check")
    n, where = patchkit.check(river, patch)
    print(f"longest literal piece also in an original file: {n if n >= 8 else '< 8'} bytes ({where}); limit "
          f"{patchkit.LEAK_LIMIT}")
    if n >= patchkit.LEAK_LIMIT:
        raise SystemExit("LEAK CHECK FAILED: the patch would carry original game bytes")

    print("== rtsetup.exe")
    build_rtsetup.build(dist / "rtsetup.exe")

    print("== installer")
    subprocess.run([str(iscc), "/Q", f"/DAPPVER={a.version}", f"/DPAYLOAD={dist}", f"/O{dist}",
                    str(ROOT / "installer/RiverTown.iss")], check=True)

    # SHA256SUMS lists what is published: the installer (patch.json, payload.csv and rtsetup.exe are inside it)
    setups = sorted(dist.glob(f"RiverTyTown-English-Setup-{a.version}.exe"))
    if len(setups) != 1:
        raise SystemExit(f"expected one installer for {a.version} in {dist}, found {[p.name for p in setups]}")
    sums = "".join(f"{sha_file(p)} *{p.name}\n" for p in setups)
    (dist / "SHA256SUMS").write_text(sums, encoding="ascii", newline="\n")
    print(sums, end="")
    if a.repo:
        print("== announcement kit")
        subprocess.run([sys.executable, "-I", str(ROOT / "tools/release_kit.py"), "--repo", a.repo, "--version", a.version,
                        "--out", str(dist / "kit")], check=True)
    print("== output check")
    output_check(rx, dist, *(built / n for n in ("River.exe", "River.HTM", "River.exe.manifest")))
    print("no private details in dist/ or the patched files")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
