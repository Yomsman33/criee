"""Veille des patchs : lit la page officielle des correctifs de WoW Forever et relie chaque ligne aux objets cités.

Blizzard tient une seule page à jour, la plus récente en haut. On n'interprète pas le texte :
le site montre la ligne, et l'effet réel est mesuré dans les prix avant / après.
"""
from __future__ import annotations

import gzip
import os
import re
import urllib.request
from datetime import datetime
from html.parser import HTMLParser

URL = "https://worldofwarcraft.blizzard.com/en-us/news/24315281"
USER_AGENT = "Criee/1.0 (+https://github.com/Yomsman33/criee)"
MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
DATE_RE = re.compile(rf"^({MONTHS})\s+(\d{{1,2}}),?\s+(\d{{4}})$", re.I)
MAX_TEXT = 220
SINGLE_WORD_CLASSES = {"Trade Goods", "Tradeskill", "Consumable", "Reagent", "Gem"}
HERBS = ("Peacebloom|Silverleaf|Earthroot|Mageroyal|Briarthorn|Stranglekelp|Bruiseweed|Wild Steelbloom|Grave Moss|"
         "Kingsblood|Liferoot|Fadeleaf|Goldthorn|Khadgar's Whisker|Wintersbite|Firebloom|Purple Lotus|Arthas' Tears|"
         "Sungrass|Blindweed|Ghost Mushroom|Gromsblood|Golden Sansam|Dreamfoil|Mountain Silversage|Plaguebloom|"
         "Icecap|Black Lotus|Swiftthistle")
# formules générales (en minuscules : « Major Mana Potion » vise un seul objet, « mana potions » toutes) -> noms d'objets concernés
GROUPS = [
    (re.compile(r"\bmana potions?\b"), re.compile(r"\bMana Potion$")),
    (re.compile(r"\bhealing potions?\b"), re.compile(r"\bHealing Potion$")),
    (re.compile(r"\brejuvenation( and [a-z]+)? potions?\b"), re.compile(r"\bRejuvenation Potion$")),
    (re.compile(r"\bbandages?\b"), re.compile(r"\bBandage$")),
    (re.compile(r"\b[Hh]erbs\b|\b[Hh]erb nodes?\b"), re.compile(rf"^({HERBS})$")),
]


class _Lines(HTMLParser):
    """Transforme la page en lignes (texte, est_une_puce, profondeur)."""
    BLOCKS = {"p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "li", "hr", "br", "section", "article",
              "table", "tr", "td"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.lines: list[tuple[str, bool, int]] = []
        self.buf: list[str] = []
        self.depth = 0
        self.in_li = False
        self.skip = 0

    def flush(self):
        text = re.sub(r"\s+", " ", "".join(self.buf)).strip()
        self.buf = []
        if text:
            self.lines.append((text, self.in_li, self.depth))
            self.in_li = False

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip += 1
        if tag in self.BLOCKS:
            self.flush()
        if tag in ("ul", "ol"):
            self.depth += 1
        if tag == "li":
            self.in_li = True

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.skip = max(0, self.skip - 1)
        if tag in self.BLOCKS:
            self.flush()
        if tag in ("ul", "ol"):
            self.depth = max(0, self.depth - 1)

    def handle_data(self, data):
        if not self.skip:
            self.buf.append(data)


def parse(html: str) -> list[dict]:
    """[{date, section, text}] dans l'ordre de la page."""
    p = _Lines()
    p.feed(html)
    p.flush()
    out, date, section, parents = [], None, "", {}
    for text, bullet, depth in p.lines:
        m = DATE_RE.match(text.strip("* "))
        if m:
            date = datetime.strptime(f"{m[1].title()} {m[2]} {m[3]}", "%B %d %Y").strftime("%Y-%m-%d")
            section, parents = "", {}
            continue
        if not date:
            continue
        if not bullet:
            if len(text) <= 60 and not text.endswith((".", ":", "!")):
                section, parents = text, {}
            continue
        if re.match(r"developers?[’'`]*s?[’'`]* notes?", text, re.I):
            continue
        parents = {d: t for d, t in parents.items() if d < depth}
        if len(text) <= 45 and not text.endswith((".", "!")) and not re.search(r"\d", text):
            parents[depth] = text       # puce-titre : « Alchemy », « Uldaman »…
            continue
        out.append({"date": date, "section": " · ".join([s for s in [section, *parents.values()] if s]),
                    "text": text})
    return out


def link_items(entries: list[dict], items: dict) -> list[dict]:
    """Garde les lignes qui citent des objets connus. Ajoute ids (cités) et wide (visés par une formule générale)."""
    names: dict[str, list[int]] = {}
    for k, info in items.items():
        if k == "_missing" or not info[0] or len(info[0]) < 4:
            continue
        if " " not in info[0] and (info[4] if len(info) > 4 else "") not in SINGLE_WORD_CLASSES:
            continue
        names.setdefault(info[0].replace("’", "'"), []).append(int(k))
    by_first: dict[str, list[str]] = {}
    for n in names:
        by_first.setdefault(n.split(" ")[0], []).append(n)
    for lst in by_first.values():
        lst.sort(key=len, reverse=True)

    out, done = [], set()
    for e in entries:
        if (e["date"], e["text"]) in done:      # Blizzard répète parfois une ligne dans deux rubriques
            continue
        done.add((e["date"], e["text"]))
        text = e["text"].replace("’", "'")
        ids, pos = [], 0
        for m in re.finditer(r"[A-Z][\w'\-]*", text):
            if m.start() < pos:
                continue
            for n in by_first.get(m[0], []) + by_first.get(re.sub(r"'s$|s$", "", m[0]), []):
                end = m.start() + len(n)
                if text.startswith(n, m.start()) and not re.match(r"\w", text[end:end + 1] if text[end:end + 1] != "s" else ""):
                    if not text.startswith(" spell", end):
                        ids += names[n]
                    pos = end
                    break
        if e["section"].startswith("Classes"):      # talents et sorts homonymes d'objets
            ids = []
        wide = []
        for pattern, target in GROUPS:
            if pattern.search(text):
                wide += [i for n, lst in names.items() if target.search(n) for i in lst if i not in ids]
        if ids or wide:
            t = e["text"]
            out.append({"date": e["date"], "section": e["section"],
                        "text": t if len(t) <= MAX_TEXT else t[:MAX_TEXT - 1].rsplit(" ", 1)[0] + "…",
                        "ids": sorted(set(ids)), "wide": sorted(set(wide))})
    return out


def download() -> str:
    req = urllib.request.Request(os.environ.get("CRIEE_PATCH_URL") or URL,
                                 headers={"User-Agent": USER_AGENT, "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=60) as r:
        raw = r.read()
        if r.headers.get("Content-Encoding") == "gzip":
            raw = gzip.decompress(raw)
    return raw.decode("utf-8", "replace")


def refresh(old: list[dict]) -> list[dict]:
    """Relit la page et fusionne avec ce qu'on avait (une page raccourcie ne fait rien perdre)."""
    new = parse(download())
    if not new:
        raise ValueError("aucune ligne datée trouvée dans la page")
    dates = {e["date"] for e in new}
    merged = new + [e for e in old if e["date"] not in dates]
    merged.sort(key=lambda e: e["date"], reverse=True)
    return merged
