"""Build the English help page River.HTM from the original RIVER.HLP/River.cnt structure + translation/help.csv.

Usage:
  python -I tools/helpdoc.py <River folder> <out River.HTM>     generate the page, print unit counts
  python -I tools/helpdoc.py <River folder> --skeleton           (re)write translation/help.csv rows: keeps every
                                                                existing `en`, refreshes jp_sha1/notes, adds new ids
build.py calls write() to put River.HTM next to the patched River.exe (its WinHelpA calls open that file).

Units (see hlp.load/units): H<nnn>.t topic title, H<nnn>.p<i> paragraph i of topic nnn (nnn = HID context number),
C.<n> contents-file heading only when it differs from its topic's title (none in RIVER.CNT: all 68 entries reuse
topic titles). An empty `en` renders as "[untranslated <id>]". Writing conventions for `en`:
  a paragraph starting with "- " becomes a bullet-list item (consecutive ones are grouped);
  **text** renders bold; "\\n" is a line break; a paragraph starting with "(Picture: " is a muted caption;
  the single word "(omit)" drops the paragraph (used for the original 1997 support address and phone number).
Jump hotspots: if the English paragraph contains the English title of a topic it jumped to, that text becomes the
link; otherwise "(see <title>)" is appended. Pictures are dropped; a picture with clickable parts (popups) becomes
a list of those parts' texts.
"""
import csv
import html
import os
import re
import sys

sys.path.insert(0, os.path.dirname(__file__))
import hlp  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CSV_PATH = os.path.join(ROOT, "translation", "help.csv")
PAGE_TITLE = "River-ty Town Help"

CSS = """
:root{color-scheme:light dark;--bg:#fbfaf7;--fg:#1d232a;--muted:#5d6670;--line:#dfe3e6;--accent:#1f6f8b;
--accent-bg:#e8f3f7;--card:#ffffff}
@media (prefers-color-scheme:dark){:root{--bg:#14181c;--fg:#e3e7ea;--muted:#9aa5ae;--line:#2c343b;
--accent:#7cc4dc;--accent-bg:#1b2a31;--card:#1a1f24}}
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--bg);color:var(--fg);font:1.0625rem/1.65 system-ui,-apple-system,"Segoe UI",
Roboto,"Helvetica Neue",Arial,sans-serif}
main,header.top{max-width:46em;margin:0 auto;padding:0 1.25rem}
header.top{padding-top:2.5rem;padding-bottom:1rem;border-bottom:1px solid var(--line)}
h1{font-size:2rem;line-height:1.2;margin:0 0 .25rem}
.sub{color:var(--muted);margin:0}
a{color:var(--accent);text-underline-offset:.15em}
a:hover{text-decoration-thickness:2px}
nav.toc{margin:1.5rem 0 2rem;padding:1rem 1.25rem;background:var(--card);border:1px solid var(--line);
border-radius:10px}
nav.toc h2{font-size:1.1rem;margin:.25rem 0 .5rem;border:0;padding:0}
nav.toc ul{list-style:none;margin:0;padding-left:1.1rem}
nav.toc>ul{padding-left:0}
nav.toc>ul>li{margin:0 0 .6rem}
nav.toc>ul>li>a{font-weight:600}
nav.toc li{margin:.1rem 0}
section{padding:1.5rem 0 .5rem;border-top:1px solid var(--line);scroll-margin-top:1rem}
h2{font-size:1.45rem;line-height:1.3;margin:.2rem 0 .75rem}
.crumbs{font-size:.85rem;color:var(--muted);margin:0}
.crumbs a{color:inherit}
p{margin:.65rem 0}
ul.items{margin:.65rem 0;padding-left:1.4rem}
ul.items li{margin:.25rem 0}
ul.links{margin:.65rem 0;padding-left:1.4rem}
.parts{margin:1rem 0;padding:.75rem 1rem;background:var(--accent-bg);border-radius:8px}
.parts h3{font-size:.95rem;margin:0 0 .4rem;color:var(--muted);font-weight:600}
.parts ol{margin:0;padding-left:1.4rem}
.parts li{margin:.35rem 0}
.parts li:target,section:target h2{outline:2px solid var(--accent);outline-offset:3px;border-radius:4px}
.see{color:var(--muted);font-size:.92em}
.todo{color:#b0302a;font-family:ui-monospace,Consolas,monospace;font-size:.85em}
.back{font-size:.85rem;margin:1rem 0 .5rem;text-align:right}
.back a{color:var(--muted)}
footer{max-width:46em;margin:2rem auto 3rem;padding:0 1.25rem;color:var(--muted);font-size:.85rem}
@media print{:root{color-scheme:light;--bg:#fff;--fg:#000;--muted:#444;--card:#fff;--accent-bg:#f2f2f2}
.back{display:none}a{color:inherit}}
"""


# ------------------------------------------------------------------ translations
def unescape(s):
    return s.replace("\\r", "").replace("\\n", "\n").replace("\\t", "\t")


def load_csv(path=CSV_PATH):
    rows = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                rows[r["id"]] = r
    return rows


def write_skeleton(model, path=CSV_PATH):
    old = load_csv(path)
    units = hlp.units(model)
    ids = {u[0] for u in units}
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["id", "en", "jp_sha1", "notes"])
        for id_, jp, note in units:
            w.writerow([id_, old.get(id_, {}).get("en", ""), hlp.sha(jp), note])
    dropped = [i for i in old if i not in ids and old[i].get("en")]
    return len(units), dropped


# ------------------------------------------------------------------ page
class Page:
    def __init__(self, model, tr):
        self.m, self.tr = model, tr
        self.T = {t["id"]: t for t in model["topics"]}
        self.jp = {u[0]: u[1] for u in hlp.units(model)}
        self.counts = {"units": len(self.jp), "translated": 0, "untranslated": 0}
        self.stale, self.non_ascii, self.done, self.rendered = set(), set(), set(), set()

    def text(self, id_):
        """English for a unit (plain str), or None when untranslated."""
        r = self.tr.get(id_)
        if not r or not r.get("en"):
            return None
        if r.get("jp_sha1") and id_ in self.jp and r["jp_sha1"] != hlp.sha(self.jp[id_]):
            self.stale.add(id_)
        en = unescape(r["en"])
        if any(ord(c) > 126 or (ord(c) < 32 and c not in "\n\t") for c in en):
            self.non_ascii.add(id_)
        return en

    def count(self, id_):
        if id_ in self.done:
            return
        self.done.add(id_)
        self.counts["translated" if self.text(id_) is not None else "untranslated"] += 1

    def title_of(self, tid):
        """Plain English title used for links (popups: their parent's title)."""
        t = self.T[tid]
        if not t["title"]:
            return self.title_of(t["parent"]) if t["parent"] else tid
        return self.text(f"{tid}.t") or f"[untranslated {tid}.t]"

    def title_html(self, tid):
        en = self.text(f"{tid}.t") if self.T[tid]["title"] else None
        if en is None and self.T[tid]["title"]:
            return f'<span class="todo">[untranslated {tid}.t]</span>'
        return inline(en) if en is not None else html.escape(self.title_of(tid))

    def para_html(self, id_, see=()):
        en = self.text(id_)
        if en is None:
            body = f'<span class="todo">[untranslated {id_}]</span>'
            plain = ""
        else:
            plain = en
            body = inline(en)
        extra = []
        for tid in see:
            name = self.title_of(tid)
            core = name.strip("[]")
            # link the target's English title: an explicit "see <title>" first, then an exact-case mention,
            # then any mention; else append (see ...)
            pat = None
            if core and plain and f'href="#{tid}"' not in body:
                esc = r"(\[?)" + re.escape(html.escape(core)) + r"(\]?)"
                for pre, flags in ((r"(?<=see )", 0), (r"(?<=see )", re.I), ("", 0), ("", re.I)):
                    if re.search(pre + esc, body, flags):
                        pat = re.compile(pre + esc, flags)
                        break
            if pat:
                body = pat.sub(lambda mo: f'<a href="#{tid}">{mo.group(0)}</a>', body, count=1)
            else:
                extra.append(f'<a href="#{tid}">{html.escape(name)}</a>')
        if extra:
            body += f' <span class="see">(see {", ".join(extra)})</span>'
        return body, plain

    def topic_html(self, t):
        tid = t["id"]
        out = [f'<section id="{tid}">']
        crumbs = [c for c in t["contents_path"]]
        if crumbs:
            links = []
            for ref in crumbs:
                target = ref[:-2] if ref.endswith(".t") else next(
                    (c["topic"] for c in self.m["contents"] if c["id"] == ref), None)
                label = self.title_html(target) if ref.endswith(".t") else html.escape(self.text(ref) or ref)
                links.append(f'<a href="#{target}">{label}</a>' if target else label)
            out.append(f'<p class="crumbs">{" &rsaquo; ".join(links)}</p>')
        self.count(f"{tid}.t")
        out.append(f"<h2>{self.title_html(tid)}</h2>")
        out += self.body_html(t)
        out.append('<p class="back"><a href="#top">Back to top</a></p>')
        out.append("</section>")
        return "\n".join(out)

    def body_html(self, t):
        out, bullets, links = [], [], []

        def flush():
            if bullets:
                out.append('<ul class="items">' + "".join(f"<li>{b}</li>" for b in bullets) + "</ul>")
                bullets.clear()
            if links:
                out.append('<ul class="links">' + "".join(links) + "</ul>")
                links.clear()

        for i, p in enumerate(t["paragraphs"]):
            uid = f"{t['id']}.p{i}"
            if p["kind"] == "link":
                if bullets:
                    flush()
                links.append(f'<li><a href="#{p["target"]}">{self.title_html(p["target"])}</a></li>')
                continue
            if p["kind"] == "picture":
                flush()
                if p["hotspots"]:
                    out.append(self.parts_html(p["hotspots"]))
                continue
            self.count(uid)
            body, plain = self.para_html(uid, p["see"])
            if plain == "(omit)":
                continue
            if plain.startswith("(Picture: "):
                flush()
                out.append(f'<p class="see">{body}</p>')
                continue
            if plain.startswith("- "):
                if links:
                    flush()
                bullets.append(body[2:])
                continue
            flush()
            out.append(f"<p>{body}</p>")
        flush()
        return out

    def parts_html(self, spots):
        items = []
        for sid in spots:
            s = self.T[sid]
            if not s["title"] and sid in self.rendered:
                continue  # popup already listed under an earlier picture (keeps ids unique)
            self.rendered.add(sid)
            if s["title"]:  # a titled topic of its own: link to it
                items.append(f'<li><a href="#{sid}">{self.title_html(sid)}</a></li>')
                continue
            paras = []
            for i, p in enumerate(s["paragraphs"]):
                if p["kind"] in ("text", "icon"):
                    uid = f"{sid}.p{i}"
                    self.count(uid)
                    paras.append(self.para_html(uid, p["see"])[0])
            if paras:
                items.append(f'<li id="{sid}">' + "<br>".join(paras) + "</li>")
        if not items:
            return ""
        return ('<div class="parts"><h3>Parts of this screen (shown as a clickable picture in the original '
                'help)</h3><ol>' + "".join(items) + "</ol></div>")

    def toc_html(self):
        out, depth = ['<nav class="toc" aria-label="Contents"><h2>Contents</h2>'], 0
        for c in self.m["contents"]:
            lvl = c["level"]
            if lvl > depth:
                out.append("<ul>" * (lvl - depth))
            else:
                out.append("</li>" + "</ul></li>" * (depth - lvl))
            depth = lvl
            if c["unit"]:
                self.count(c["id"])
                label = inline(self.text(c["id"])) if self.text(c["id"]) else f'<span class="todo">[untranslated {c["id"]}]</span>'
            else:
                label = self.title_html(c["topic"])
            out.append(f'<li><a href="#{c["topic"]}">{label}</a>' if c["topic"] else f"<li>{label}")
        out.append("</li>" + "</ul></li>" * (depth - 1) + "</ul></nav>")
        return "".join(out)

    def render(self):
        toc = self.toc_html()
        sections = [self.topic_html(t) for t in self.m["topics"] if t["title"]]
        doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<title>{PAGE_TITLE}</title>
<style>{CSS}</style>
</head>
<body id="top">
<header class="top">
<h1>{PAGE_TITLE}</h1>
<p class="sub">Unofficial English edition of the original game help. Pictures from the original help are not included.</p>
</header>
<main>
{toc}
{chr(10).join(sections)}
</main>
<footer>River-ty Town &copy; 1997 Artdink / Keihin Work Office. Unofficial fan translation.</footer>
</body>
</html>
"""
        self.counts["stale"], self.counts["non_ascii"] = len(self.stale), len(self.non_ascii)
        self.problems = [f"stale {i}" for i in sorted(self.stale)] + [f"non-ASCII {i}" for i in sorted(self.non_ascii)]
        return doc.encode("ascii", "xmlcharrefreplace")


def inline(en):
    s = html.escape(en, quote=False)
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    return s.replace("\t", " ").replace("\n", "<br>")


def build_page(folder, tr=None):
    page = Page(hlp.load(folder), load_csv() if tr is None else tr)
    data = page.render()
    return data, page


def write(folder, out_dir):
    """Write <out_dir>/River.HTM; returns a one-line summary for the build log."""
    data, page = build_page(folder)
    with open(os.path.join(out_dir, "River.HTM"), "wb") as f:
        f.write(data)
    c = page.counts
    return (f"help: {c['translated']}/{c['units']} units translated, {c['untranslated']} untranslated, "
            f"{c['stale']} stale, {c['non_ascii']} non-ASCII")


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    folder, out = sys.argv[1], sys.argv[2]
    if out == "--skeleton":
        n, dropped = write_skeleton(hlp.load(folder))
        print(f"{CSV_PATH}: {n} units")
        for i in dropped:
            print("WARNING translated id no longer in the source:", i)
        return
    data, page = build_page(folder)
    with open(out, "wb") as f:
        f.write(data)
    print(out, len(data), "bytes;", page.counts)
    for p in page.problems[:50]:
        print(" ", p)


if __name__ == "__main__":
    main()
