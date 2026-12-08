"""Make, apply, verify and leak-check the River-ty Town English patch (see docs/DESIGN.md).

A patch bundle is one JSON file ("riverty-english-patch/1") with one entry per known game build, keyed by the SHA-256 of
that build's original River.exe. Each entry lists every changed or new file (path relative to the disc's River folder):
the SHA-256 of the clean original (null for a file that is new, e.g. our help River.HTM), the SHA-256 and size of the
result, copies [dst, src, len] from the user's own original, and literal runs [offset, hex] of new bytes. The same
arithmetic is implemented in installer/rtsetup.cs (Build).

Safety rules:
- the build is picked by River.exe's hash; an unknown or modified River.exe is refused;
- every original is checked against its hash before anything is written; a modified file is refused;
- the output is a NEW folder (an existing non-empty folder is refused); the original folder is only read;
- USR (the saves folder) is never copied, patched or written;
- a new file may only be one of our own text documents (NEW_OK), so no game data can enter the patch as a "new" file;
- `check`: no 32+ byte piece of any literal run occurs in any original file (the patch carries no original bytes).

usage:
  python -I tools/patchkit.py make   --orig <disc River folder> --new <build/en> --out patch.json [--add-to old.json]
  python -I tools/patchkit.py apply  --orig <disc River folder> --patch patch.json --out <new folder>
  python -I tools/patchkit.py verify --patch patch.json --out <patched folder>
  python -I tools/patchkit.py check  --orig <disc River folder> --patch patch.json      (needs numpy)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path

FORMAT = "riverty-english-patch/1"
EXE = "River.exe"
SKIP_TOP = {"usr", "music"}                    # never in a patch: saves, and the music the installer rips itself
NOT_INSTALLED = {"river.hlp", "river.gid", "river.cnt"}   # WinHelp files, replaced by River.HTM
NEW_OK = {".htm", ".html", ".txt", ".css", ".manifest"}
LEAK_LIMIT = 32
MIN_COPY = 16


class PatchError(Exception):
    pass


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def find(root: Path, rel: str) -> Path:
    """Case-insensitive lookup of a relative path."""
    cur = root
    for part in Path(rel).parts:
        hits = [p for p in cur.iterdir() if p.name.lower() == part.lower()] if cur.is_dir() else []
        if not hits:
            raise PatchError(f"{rel}: not found under {root}")
        cur = hits[0]
    return cur


def skipped(rel: str) -> bool:
    return Path(rel).parts[0].lower() in SKIP_TOP


def ops(old: bytes, new: bytes) -> tuple[list[list], list[list]]:
    """(copies, runs) that rebuild `new` from `old`: copies [dst, src, length] take bytes from the user's own original
    (also when they moved), runs [offset, hex] hold the remaining new bytes. A copy at a new delta needs a MIN_COPY-byte
    match; at the current delta any length is copied."""
    index: dict[bytes, int] = {}
    for j in range(len(old) - MIN_COPY, -1, -1):           # first occurrence wins
        index[old[j:j + MIN_COPY]] = j
    copies, lits, i, n, delta = [], [], 0, len(new), 0
    lit_start = None
    while i < n:
        src = i - delta
        if not (0 <= src < len(old) and old[src] == new[i]):
            src = index.get(new[i:i + MIN_COPY], -1)
        if src < 0:
            if lit_start is None:
                lit_start = i
            i += 1
            continue
        if lit_start is not None:
            lits.append([lit_start, new[lit_start:i].hex()])
            lit_start = None
        k = 1
        while i + k < n and src + k < len(old) and old[src + k] == new[i + k]:
            k += 1
        copies.append([i, src, k])
        delta = i - src
        i += k
    if lit_start is not None:
        lits.append([lit_start, new[lit_start:].hex()])
    return copies, lits


def make(orig: Path, new: Path, label: str = "") -> dict:
    files = []
    for p in sorted(new.rglob("*")):
        rel = p.relative_to(new).as_posix()
        if not p.is_file() or skipped(rel):
            continue
        b = p.read_bytes()
        try:
            src = find(orig, rel)
        except PatchError:
            if p.suffix.lower() not in NEW_OK:
                raise PatchError(f"{rel}: new file of a type a patch may not add (only {sorted(NEW_OK)})")
            files.append({"name": rel, "orig_sha256": None, "new_sha256": sha(b), "size": len(b),
                          "copies": [], "runs": [[0, b.hex()]] if b else []})
            continue
        a = src.read_bytes()
        if a == b:
            continue
        copies, lits = ops(a, b)
        files.append({"name": rel, "orig_sha256": sha(a), "new_sha256": sha(b), "size": len(b),
                      "copies": copies, "runs": lits})
    return {"format": FORMAT, "builds": {sha(find(orig, EXE).read_bytes()): {"label": label, "files": files}}}


def merge(bundle: dict, more: dict) -> dict:
    for k, v in more["builds"].items():
        if k in bundle["builds"]:
            raise PatchError(f"build {k[:16]}... is already in the bundle")
        bundle["builds"][k] = v
    return bundle


def build_for(orig: Path, patch: dict) -> dict:
    if patch.get("format") != FORMAT:
        raise PatchError("unknown patch format")
    h = sha(find(orig, EXE).read_bytes())
    if h not in patch["builds"]:
        raise PatchError(f"{EXE}: unknown or modified (SHA-256 {h[:16]}...); this patch knows "
                         + ", ".join(v.get("label") or k[:16] for k, v in patch["builds"].items()))
    return patch["builds"][h]


def rebuild(f: dict, data: bytes | None) -> bytes:
    buf = bytearray(f["size"])
    for dst, src, k in f["copies"]:
        buf[dst:dst + k] = data[src:src + k]
    for off, hx in f["runs"]:
        b = bytes.fromhex(hx)
        buf[off:off + len(b)] = b
    return bytes(buf)


def apply(orig: Path, patch: dict, out: Path) -> list[str]:
    build = build_for(orig, patch)
    plan = []
    for f in build["files"]:                        # check everything before writing anything
        if skipped(f["name"]):
            raise PatchError(f"{f['name']}: a patch may not write saves or music")
        data = None
        if f["orig_sha256"] is not None:
            data = find(orig, f["name"]).read_bytes()
            if sha(data) != f["orig_sha256"]:
                raise PatchError(f"{f['name']}: not the expected original (SHA-256 {sha(data)[:16]}...)")
        res = rebuild(f, data)
        if sha(res) != f["new_sha256"]:
            raise PatchError(f"{f['name']}: result hash mismatch")
        plan.append((f, res))
    if out.exists() and any(out.iterdir()):
        raise PatchError(f"{out} is not empty")
    shutil.copytree(orig, out, dirs_exist_ok=True, copy_function=shutil.copyfile,
                    ignore=lambda d, names: [n for n in names if n.lower() in NOT_INSTALLED | SKIP_TOP])
    log = []
    for f, res in plan:
        try:
            dst = out / find(orig, f["name"]).relative_to(orig)
        except PatchError:
            dst = out / f["name"]
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(res)
        log.append(f"{f['name']}: {len(f['copies'])} copies, {len(f['runs'])} runs, ok")
    log += verify(patch, out, build)
    return log


def verify(patch: dict, out: Path, build: dict | None = None) -> list[str]:
    if build is None:
        exe = sha(find(out, EXE).read_bytes())
        hits = [b for b in patch["builds"].values()
                if any(f["name"] == EXE and f["new_sha256"] == exe for f in b["files"])]
        if not hits:
            raise PatchError(f"{out}: its {EXE} is not a result of this patch")
        build = hits[0]
    for f in build["files"]:
        if sha(find(out, f["name"]).read_bytes()) != f["new_sha256"]:
            raise PatchError(f"{f['name']}: not the patched result")
    return [f"verified: {len(build['files'])} files"]


def check(orig: Path, patch: dict) -> tuple[int, str]:
    """The longest piece of any literal run that also occurs in an original file (any file of the River folder, at any
    offset), and where. Exact for pieces of 8 bytes or more; '< 8' is reported as 7."""
    import numpy as np
    datas = [(p.relative_to(orig).as_posix(), p.read_bytes()) for p in sorted(orig.rglob("*")) if p.is_file()]

    def windows(b: bytes):                          # the 8-byte little-endian value at every offset
        n = len(b) - 7
        if n <= 0:
            return np.zeros(0, dtype="<u8")
        w = np.empty(n, dtype="<u8")
        for o in range(8):
            k = (len(b) - o) // 8
            w[o::8] = np.frombuffer(b, dtype="<u8", count=k, offset=o)[:len(range(o, n, 8))]
        return w

    keys = np.unique(np.concatenate([windows(d) for _, d in datas]))
    best, where = 7, "no piece of 8+ bytes"
    for bld in patch["builds"].values():
        for f in bld["files"]:
            for off, hx in f["runs"]:
                r = bytes.fromhex(hx)
                w = windows(r)
                if not len(w):
                    continue
                pos = np.searchsorted(keys, w)
                hit = (pos < len(keys)) & (keys[np.minimum(pos, len(keys) - 1)] == w)
                i = 0
                while i < len(hit):                 # stretches of consecutive 8-byte hits: candidate pieces
                    if not hit[i]:
                        i += 1
                        continue
                    j = i
                    while j < len(hit) and hit[j]:
                        j += 1
                    if j - i + 7 > best:            # exact longest piece inside r[i:j+7]
                        for s in range(i, j):
                            L = best + 1
                            while s + L <= j + 7 and any(r[s:s + L] in d for _, d in datas):
                                best, where = L, f"{f['name']} run at {off}+{s}"
                                L += 1
                    i = j
    return best, where


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=("make", "apply", "verify", "check"))
    ap.add_argument("--orig", type=Path)
    ap.add_argument("--new", type=Path)
    ap.add_argument("--patch", type=Path)
    ap.add_argument("--label", default="")
    ap.add_argument("--add-to", type=Path)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    try:
        if a.cmd == "make":
            p = make(a.orig, a.new, a.label)
            if a.add_to:
                p = merge(json.loads(a.add_to.read_text(encoding="utf-8")), p)
            a.out.write_text(json.dumps(p, separators=(",", ":")), encoding="utf-8")
            files = [f for b in p["builds"].values() for f in b["files"]]
            lit = sum(len(hx) // 2 for f in files for _, hx in f["runs"])
            print(f"{len(p['builds'])} build(s), {len(files)} files ({', '.join(f['name'] for f in files)}), "
                  f"{lit:,} literal bytes -> {a.out} ({a.out.stat().st_size:,} bytes)")
        elif a.cmd == "apply":
            print("\n".join(apply(a.orig, json.loads(a.patch.read_text(encoding="utf-8")), a.out)))
        elif a.cmd == "verify":
            print("\n".join(verify(json.loads(a.patch.read_text(encoding="utf-8")), a.out)))
        else:
            n, where = check(a.orig, json.loads(a.patch.read_text(encoding="utf-8")))
            ok = n < LEAK_LIMIT
            print(f"leak check {'OK' if ok else 'FAILED'}: longest literal piece found in an original file: "
                  f"{n if n >= 8 else '< 8'} bytes ({where}); limit {LEAK_LIMIT}")
            return 0 if ok else 1
    except PatchError as exc:
        sys.exit(f"patch failed: {exc}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
