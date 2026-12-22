"""Construit le site statique (GitHub Pages) à partir de l'historique."""
from __future__ import annotations

import json
import shutil
import time
from datetime import date, timedelta
from pathlib import Path

from .indicators import analyze, best_slots
from .market import summarize
from .store import Store, aggregate_day, utc

ROOT = Path(__file__).resolve().parent.parent
SHARDS = 256
INDEX_COLS = ["id", "min", "mkt", "qty", "med7", "med30", "verdict", "conf", "price", "net", "trend", "pct",
              "sold_day", "vol", "target", "floor"]


def _dump(path: Path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, separators=(",", ":"), ensure_ascii=False))


def _n(v):
    if v in ("", None):
        return None
    f = float(v)
    return int(f) if f.is_integer() else round(f, 1)


def fill_calendar(series: list[dict], known: set[str], today: str) -> list[dict]:
    """Un élément par jour du calendrier : 0 vente si l'HV a été relevé sans l'objet, None si pas de relevé."""
    by_date = {d["date"]: d for d in series}
    d, end, out = date.fromisoformat(min(by_date)), date.fromisoformat(today), []
    while d <= end:
        k = d.isoformat()
        seen = k in known
        out.append(by_date.get(k) or {"date": k, "min": None, "mkt": None, "qty": 0 if seen else None,
                                      "sold": 0 if seen else None, "n": 0, "full": k < today})
        d += timedelta(days=1)
    return out


def build(cfg: dict, store: Store, out_dir: str | Path, now: int | None = None):
    out = Path(out_dir)
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(ROOT / "site", out)
    now = now or int(time.time())
    items = store.items()
    for i in cfg["items"].get("no_vendor", []):     # refusés par le marchand malgré un prix dans l'API
        if str(i) in items:
            items[str(i)][2] = 0
    used: set[str] = set()
    houses_meta = []
    rc = cfg["retention"]

    for h in cfg["houses"]:
        hid, cut = h["id"], float(h["cut"])
        snap_ts, lots = store.prev(hid)
        if not snap_ts:
            continue
        current = summarize(lots, cfg["market"]["mkt_quantile"])
        today = utc(snap_ts).strftime("%Y-%m-%d")
        since = (utc(snap_ts) - timedelta(days=95)).strftime("%Y-%m-%d")

        known = set(store.daily_days(hid)) | {today}

        # séries journalières (jours terminés) + aujourd'hui partiel
        days: dict[int, list] = {}
        for r in store.read_daily(hid, since):
            days.setdefault(int(r["item"]), []).append(
                {"date": r["date"], "min": _n(r["min"]), "mkt": _n(r["mkt"]), "qty": _n(r["qty"]) or 0,
                 "sold": _n(r["sold"]), "n": int(r["n"] or 0), "full": True})
        today_snaps = store.read_hourly_day(hid, today)
        for row in aggregate_day(today, today_snaps):
            _, item, mn, mk, _, qty, sold, n = row
            days.setdefault(int(item), []).append(
                {"date": today, "min": _n(mn), "mkt": _n(mk), "qty": qty, "sold": sold, "n": n, "full": False})

        # détail horaire récent
        hourly: dict[int, dict] = {}
        limit = (utc(snap_ts) - timedelta(days=rc["site_hourly_days"])).strftime("%Y-%m-%d")
        for day in store.hourly_days(hid):
            if day < limit:
                continue
            for ts, rows in (today_snaps if day == today else store.read_hourly_day(hid, day)):
                for r in rows:
                    e = hourly.setdefault(int(r["item"]), {"t": [], "mn": [], "mk": [], "q": [], "s": []})
                    e["t"].append(ts)
                    e["mn"].append(_n(r["min"]))
                    e["mk"].append(_n(r["mkt"]))
                    e["q"].append(_n(r["qty"]) or 0)
                    e["s"].append(_n(r["sold"]) or 0)

        prof = store.profiles(hid)
        snaps_by_hour = prof.get("snaps_by_hour") or [0] * 24
        index_rows = []
        shards: dict[int, dict] = {}
        for item in sorted(set(days) | set(current)):
            info = items.get(str(item))
            sp = int(info[2]) if info else 0
            series = fill_calendar(days[item], known, today) if item in days else []
            if not series and item not in current:
                continue
            a = analyze(series, current.get(item), sp, cut, cfg["market"])
            p = prof["items"].get(str(item))
            slots = best_slots(p)
            cur = current.get(item)
            index_rows.append([item, cur.min if cur else None, cur.mkt if cur else None, cur.qty if cur else 0,
                               a["med7"], a["med30"], a["verdict"], a["conf"], a["price"], a["net"], a["trend"],
                               a["pct"], a["sold_day"], a["vol"], a["target"], a["floor"]])
            used.add(str(item))
            entry = {
                "d0": series[0]["date"] if series else None, "mn": [d["min"] for d in series], "mk": [d["mkt"] for d in series],
                "q": [d["qty"] for d in series], "s": [d["sold"] for d in series],
                "h": hourly.get(item), "book": cur.book if cur else [], "slots": slots, "gear": bool(cur and not cur.commodity),
                "stock": a["stock"], "ndays": a["ndays"],
            }
            if p:
                entry["ph"] = [round(s / n, 3) if n >= 3 else None for s, n in p["h"]]
                entry["pd"] = [round(s / n, 3) if n >= 24 else None for s, n in p["d"]]
                entry["sh"] = [round(s / c, 2) if c else None for s, c in zip(p["s"], snaps_by_hour)]
            shards.setdefault(item % SHARDS, {})[str(item)] = entry

        _dump(out / "data" / f"index-{hid}.json", {"cols": INDEX_COLS, "snapshot": snap_ts, "rows": index_rows})
        for k, v in shards.items():
            _dump(out / "data" / "series" / str(hid) / f"{k}.json", v)
        market = [round(s / n, 4) if n else None for s, n in prof.get("market", [])]
        _dump(out / "data" / f"market-{hid}.json", {"cells": market, "n": [n for _, n in prof.get("market", [])]})
        houses_meta.append({"id": hid, "name": h["name"], "cut": cut, "snapshot": snap_ts, "items": len(index_rows)})

    _dump(out / "data" / "items.json", {k: items[k][:4] for k in used if k in items})
    _dump(out / "data" / "meta.json", {
        "generated": now, "houses": houses_meta, "shards": SHARDS, "region": cfg["region"],
        "deposit_rate_12h": cfg["market"]["deposit_rate_12h"], "failures": cfg["market"]["expected_failures"],
        "first_day": _first_day(store, cfg),
        "imported": any(store.import_days(h["id"]) for h in cfg["houses"])})
    print(f"site construit dans {out} ({sum(h['items'] for h in houses_meta)} lignes)")


def _first_day(store: Store, cfg: dict) -> str | None:
    days = [d for h in cfg["houses"] for d in
            store.daily_days(h["id"])[:1] + store.hourly_days(h["id"])[:1] + store.import_days(h["id"])[:1]]
    return min(days) if days else None
