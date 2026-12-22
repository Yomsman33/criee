"""Stockage de l'historique dans un dossier (la branche « data » du dépôt).

hourly/{hv}/{AAAA-MM-JJ}/{HH}.csv.gz   résumé par objet de chaque relevé (UTC), gardé N jours
daily/{hv}/{AAAA-MM}.csv.gz            résumé par objet et par jour, gardé longtemps
state/prev-{hv}.json.gz                dernier relevé brut compact (pour estimer les ventes)
state/profiles-{hv}.json.gz            profils cumulés heure / jour de la semaine
state/meta.json                        Last-Modified, dates de relevés
items.json.gz                          nom, qualité, prix marchand, icône des objets
"""
from __future__ import annotations

import csv
import gzip
import io
import json
import os
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import median

from .market import Lot, Summary

HOURLY_FIELDS = ["item", "min", "mkt", "qty", "n", "sold", "sold_certain"]
DAILY_FIELDS = ["date", "item", "min", "mkt", "mkt_max", "qty", "sold", "n"]


def utc(ts: int) -> datetime:
    return datetime.fromtimestamp(ts, timezone.utc)


def _write_gz(path: Path, data: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", compresslevel=9, mtime=0) as f:
        f.write(data)
    os.replace(tmp, path)


def _read_gz(path: Path) -> bytes | None:
    if not path.exists():
        return None
    with gzip.open(path, "rb") as f:
        return f.read()


def write_json_gz(path: Path, obj):
    _write_gz(path, json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode())


def read_json_gz(path: Path, default=None):
    raw = _read_gz(path)
    return json.loads(raw) if raw else default


def write_csv_gz(path: Path, fields: list[str], rows):
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(fields)
    w.writerows(rows)
    _write_gz(path, buf.getvalue().encode())


def read_csv_gz(path: Path) -> list[dict]:
    raw = _read_gz(path)
    if not raw:
        return []
    return list(csv.DictReader(io.StringIO(raw.decode())))


class Store:
    def __init__(self, root: str | Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    # -- méta -------------------------------------------------------------------------------
    def meta(self) -> dict:
        p = self.root / "state" / "meta.json"
        return json.loads(p.read_text()) if p.exists() else {}

    def save_meta(self, meta: dict):
        p = self.root / "state" / "meta.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(meta, indent=1, sort_keys=True))

    # -- objets -----------------------------------------------------------------------------
    def items(self) -> dict:
        return read_json_gz(self.root / "items.json.gz", {}) or {}

    def save_items(self, items: dict):
        write_json_gz(self.root / "items.json.gz", items)

    # -- relevé précédent -------------------------------------------------------------------
    def prev(self, house: int) -> tuple[int | None, list[Lot]]:
        d = read_json_gz(self.root / "state" / f"prev-{house}.json.gz")
        if not d:
            return None, []
        return d["ts"], [Lot(a, i, q, u, t, bool(c)) for a, i, q, u, t, c in d["lots"]]

    def save_prev(self, house: int, ts: int, lots: list[Lot]):
        write_json_gz(self.root / "state" / f"prev-{house}.json.gz",
                      {"ts": ts, "lots": [[l.aid, l.item, l.qty, l.unit, l.tl, int(l.commodity)] for l in lots]})

    # -- profils ----------------------------------------------------------------------------
    def profiles(self, house: int) -> dict:
        return read_json_gz(self.root / "state" / f"profiles-{house}.json.gz", None) or {
            "items": {}, "market": [[0.0, 0] for _ in range(7 * 24)], "snaps_by_hour": [0] * 24}

    def save_profiles(self, house: int, prof: dict):
        write_json_gz(self.root / "state" / f"profiles-{house}.json.gz", prof)

    # -- horaire ----------------------------------------------------------------------------
    def hourly_path(self, house: int, ts: int) -> Path:
        t = utc(ts)
        return self.root / "hourly" / str(house) / t.strftime("%Y-%m-%d") / f"{t:%H}.csv.gz"

    def write_hourly(self, house: int, ts: int, summary: dict[int, Summary], sales: dict[int, tuple]):
        rows = []
        for item in sorted(set(summary) | set(sales)):
            s = summary.get(item)
            sold, certain = sales.get(item, (0, 0))
            rows.append([item, s.min if s else "", s.mkt if s else "", s.qty if s else 0, s.n if s else 0,
                         sold or 0, certain or 0])
        write_csv_gz(self.hourly_path(house, ts), HOURLY_FIELDS, rows)

    def hourly_days(self, house: int) -> list[str]:
        d = self.root / "hourly" / str(house)
        return sorted(p.name for p in d.iterdir() if p.is_dir()) if d.exists() else []

    def read_hourly_day(self, house: int, day: str) -> list[tuple[int, list[dict]]]:
        """[(ts, lignes)] pour un jour UTC."""
        d = self.root / "hourly" / str(house) / day
        out = []
        for p in sorted(d.glob("*.csv.gz")):
            hour = int(p.name[:2])
            ts = int(datetime.strptime(day, "%Y-%m-%d").replace(hour=hour, tzinfo=timezone.utc).timestamp())
            out.append((ts, read_csv_gz(p)))
        return out

    # -- journalier -------------------------------------------------------------------------
    def daily_path(self, house: int, month: str) -> Path:
        return self.root / "daily" / str(house) / f"{month}.csv.gz"

    def read_daily(self, house: int, since: str | None = None) -> list[dict]:
        d = self.root / "daily" / str(house)
        if not d.exists():
            return []
        rows = []
        for p in sorted(d.glob("*.csv.gz")):
            if since and p.name[:7] < since[:7]:
                continue
            rows.extend(r for r in read_csv_gz(p) if not since or r["date"] >= since)
        return rows

    def rolled_days(self, house: int) -> set[str]:
        return {r["date"] for r in self.read_daily(house)} if (self.root / "daily" / str(house)).exists() else set()

    def rollup(self, house: int, today: str, hourly_keep_days: int, daily_keep_days: int) -> list[str]:
        """Résume en journalier chaque jour UTC terminé, puis purge l'horaire trop ancien."""
        days = [d for d in self.hourly_days(house) if d < today]
        done = self.rolled_days(house)
        rolled = []
        by_month: dict[str, list] = {}
        for day in days:
            if day in done:
                continue
            rows = aggregate_day(day, self.read_hourly_day(house, day))
            by_month.setdefault(day[:7], []).extend(rows)
            rolled.append(day)
        for month, rows in by_month.items():
            p = self.daily_path(house, month)
            existing = read_csv_gz(p)
            all_rows = [[r[f] for f in DAILY_FIELDS] for r in existing] + rows
            all_rows.sort(key=lambda r: (r[0], int(r[1])))
            write_csv_gz(p, DAILY_FIELDS, all_rows)
        # purge
        limit = (datetime.strptime(today, "%Y-%m-%d") - timedelta(days=hourly_keep_days)).strftime("%Y-%m-%d")
        for day in self.hourly_days(house):
            if day < limit and (day in done or day in rolled):
                shutil.rmtree(self.root / "hourly" / str(house) / day)
        dlimit = (datetime.strptime(today, "%Y-%m-%d") - timedelta(days=daily_keep_days)).strftime("%Y-%m")
        d = self.root / "daily" / str(house)
        if d.exists():
            for p in d.glob("*.csv.gz"):
                if p.name[:7] < dlimit:
                    p.unlink()
        return rolled


def _num(v):
    if v in ("", None):
        return None
    f = float(v)
    return int(f) if f.is_integer() else f


def aggregate_day(day: str, snaps: list[tuple[int, list[dict]]]) -> list[list]:
    per: dict[int, dict] = {}
    for _, rows in snaps:
        for r in rows:
            item = int(r["item"])
            a = per.setdefault(item, {"min": [], "mkt": [], "qty": [], "sold": 0.0})
            mn, mk = _num(r["min"]), _num(r["mkt"])
            if mn is not None:
                a["min"].append(mn)
            if mk is not None:
                a["mkt"].append(mk)
            a["qty"].append(_num(r["qty"]) or 0)
            a["sold"] += float(r["sold"] or 0)
    out = []
    for item, a in sorted(per.items()):
        out.append([day, item,
                    min(a["min"]) if a["min"] else "",
                    round(median(a["mkt"])) if a["mkt"] else "",
                    max(a["mkt"]) if a["mkt"] else "",
                    round(median(a["qty"])) if a["qty"] else 0,
                    round(a["sold"], 1), len(a["mkt"])])
    return out
