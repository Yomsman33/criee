"""Données pour l'addon en jeu : fichiers Lua compacts, publiés avec le site (dossier addon/).

data.lua    prix et conseils du dernier relevé (change à chaque relevé)
static.lua  noms des objets et courbe des 30 derniers jours (change une fois par jour)
version.txt empreintes des deux, que le programme de mise à jour compare avant de télécharger
Criee.zip   l'addon complet, son installeur et les données du moment

Chaque objet tient sur une ligne de texte : le jeu ne garde que deux longues chaînes en mémoire et ne lit
une ligne que lorsqu'on en a besoin.
"""
from __future__ import annotations

import hashlib
import zipfile
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FORMAT = 1
HISTORY_DAYS = 30
DIGITS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
VERDICT = {"vite": "V", "maintenant": "M", "attends": "A", "stable": "S", "correct": "C", "insuffisant": "I",
           "marchand": "R", "seul": "P"}


def _s(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float):
        return f"{v:.2f}".rstrip("0").rstrip(".")
    return str(v)


def row(item: int, r: dict, patch: tuple[str, float] | None) -> str:
    """Une ligne : id|marché,plus bas,stock,méd7,méd30,verdict,confiance,prix,visé,baisse%,hausse%,prévu%,
    tendance%,ventes/jour,plancher,jour du patch,effet%"""
    fc = r["fc"] or [None] * 4
    pc = lambda v: None if v is None else round(v * 100)
    f = [r["mkt"], r["min"], r["qty"], r["med7"], r["med30"], VERDICT[r["verdict"]], r["conf"], r["price"], r["target"],
         pc(fc[0]), pc(fc[1]), pc(fc[2]), pc(r["trend"]), r["sold_day"], r["floor"],
         patch[0][5:].replace("-", "") if patch else None, pc(patch[1]) if patch else None]
    return f"{item}|" + ",".join(_s(v) for v in f).rstrip(",")


def history(series: list[dict], today: str) -> str | None:
    """« mini|maxi|courbe » sur les 30 jours finis avant today ; un caractère par jour (62 niveaux, - = absent)."""
    by = {d["date"]: d["mkt"] for d in series if d["mkt"]}
    t = date.fromisoformat(today)
    v = [by.get((t - timedelta(days=i)).isoformat()) for i in range(HISTORY_DAYS, 0, -1)]
    known = [x for x in v if x]
    if len(known) < 3:
        return None
    lo, hi = min(known), max(known)
    top = len(DIGITS) - 1
    return f"{lo}|{hi}|" + "".join("-" if x is None else DIGITS[round((x - lo) / (hi - lo) * top) if hi > lo else 0] for x in v)


def _lua_str(rows: list[str]) -> str:
    text = "\n".join(["", *rows, ""])
    assert "]==]" not in text
    return "[==[\n" + text + "]==]"      # Lua ignore le premier saut de ligne : la chaîne commence par \n


def _clean(name: str) -> str:
    return " ".join(name.replace("|", "/").split())


def write(out: Path, houses: dict[int, dict], items: dict, today: str):
    """houses : {id: {name, cut, ts, rows: {item: ligne}, hist: {item: courbe}}}"""
    d = out / "addon"
    d.mkdir(parents=True, exist_ok=True)
    ts = max(h["ts"] for h in houses.values())
    parts = [f'-- Criée : prix de l\'HV, fichier généré, ne pas modifier\nif Criee_Load then Criee_Load({{ format = {FORMAT}, ts = {ts}, houses = {{']
    for hid, h in houses.items():
        parts.append(f'[{hid}] = {{ name = "{h["name"]}", cut = {h["cut"]}, ts = {h["ts"]}, rows = '
                     f'{_lua_str([h["rows"][i] for i in sorted(h["rows"])])} }},')
    parts.append("} }) end\n")
    data = "\n".join(parts).encode()

    used = sorted(set().union(*(h["rows"] for h in houses.values())))
    names = [f"{i}|{_clean(items[str(i)][0])}" for i in used if str(i) in items]
    parts = [f'-- Criée : noms et courbes, fichier généré. Prix d\'avant le 22/12/2026 : Data by Umbral Market '
             f'(umbralmarket.com/forever)\nif Criee_LoadStatic then Criee_LoadStatic({{ format = {FORMAT}, '
             f'last = "{today}", names = {_lua_str(names)}, hist = {{']
    for hid, h in houses.items():
        parts.append(f'[{hid}] = {_lua_str([f"{i}|{h["hist"][i]}" for i in sorted(h["hist"])])},')
    parts.append("} }) end\n")
    static = "\n".join(parts).encode()

    (d / "data.lua").write_bytes(data)
    (d / "static.lua").write_bytes(static)
    sha = lambda b: hashlib.sha256(b).hexdigest()
    (d / "version.txt").write_text(f"{sha(data)} {sha(static)} {ts}\n")
    package(d / "Criee.zip", data, static)


def package(path: Path, data: bytes, static: bytes):
    src = ROOT / "addon"
    files = {f.relative_to(src).as_posix(): f.read_bytes() for f in sorted(src.rglob("*")) if f.is_file()}
    files.update({"Criee/Data.lua": data, "Criee/Static.lua": static})
    with zipfile.ZipFile(path, "w") as z:
        for name, content in files.items():
            info = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = (0o755 if name.endswith((".sh", ".command")) else 0o644) << 16
            z.writestr(info, content)
