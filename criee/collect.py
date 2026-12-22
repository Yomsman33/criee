"""Relevé horaire : télécharge l'HV, enregistre l'historique, met à jour le site.

Usage : python -m criee.collect --data data --site public
"""
from __future__ import annotations

import argparse
import os
import sys
import time
import tomllib
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from statistics import median
from zoneinfo import ZoneInfo

from . import history
from . import items as items_mod
from . import patches
from .api import ApiError, Blizzard, parse_http_date
from .market import Lot, normalize, summarize
from .sales import estimate
from .store import Store, utc

ROOT = Path(__file__).resolve().parent.parent


def load_config(path: str | Path | None = None) -> dict:
    with open(path or ROOT / "config.toml", "rb") as f:
        return tomllib.load(f)


def _new_profile():
    return {"h": [[0.0, 0] for _ in range(24)], "d": [[0.0, 0] for _ in range(7)], "s": [0.0] * 24, "t": 0}


def recent_med7(store: Store, house: int, today: str) -> dict[int, float]:
    since = (datetime.strptime(today, "%Y-%m-%d") - timedelta(days=7)).strftime("%Y-%m-%d")
    vals: dict[int, list] = {}
    for r in store.read_daily(house, since):
        if r["mkt"]:
            vals.setdefault(int(r["item"]), []).append(float(r["mkt"]))
    return {k: median(v) for k, v in vals.items() if len(v) >= 2}


def update_profiles(prof: dict, summary: dict, sales: dict | None, med7: dict, ts: int, tz: ZoneInfo):
    local = datetime.fromtimestamp(ts, tz)
    h, wd = local.hour, local.weekday()
    ratios = []
    items = prof["items"]
    for item, s in summary.items():
        p = items.setdefault(str(item), _new_profile())
        p["t"] = ts
        m7 = med7.get(item)
        if m7:
            r = min(5.0, max(0.2, s.mkt / m7))
            p["h"][h][0] = round(p["h"][h][0] + r, 3)
            p["h"][h][1] += 1
            p["d"][wd][0] = round(p["d"][wd][0] + r, 3)
            p["d"][wd][1] += 1
            ratios.append(r)
    for item, (sold, _) in (sales or {}).items():
        p = items.setdefault(str(item), _new_profile())
        p["s"][h] = round(p["s"][h] + sold, 2)
        p["t"] = ts
    if sales is not None:      # seulement si les ventes ont pu être estimées
        prof["snaps_by_hour"][h] += 1
    if ratios:
        cell = prof["market"][wd * 24 + h]
        cell[0] = round(cell[0] + median(ratios), 4)
        cell[1] += 1
    # oubli des objets disparus depuis 60 jours
    limit = ts - 60 * 86400
    for k in [k for k, p in items.items() if p.get("t", 0) < limit]:
        del items[k]


def ingest(store: Store, cfg: dict, house: int, ts: int, lots: list[Lot]) -> dict:
    """Enregistre un relevé. Renvoie le résumé par objet."""
    mcfg = cfg["market"]
    summary = summarize(lots, mcfg["mkt_quantile"])
    prev_ts, prev_lots = store.prev(house)
    sales = None
    if prev_ts and 0 < ts - prev_ts <= mcfg["sales_max_gap_hours"] * 3600:
        if len(lots) >= 0.6 * len(prev_lots):
            sales = estimate(prev_lots, lots)
        else:   # HV vidé (maintenance, réponse tronquée) : ce ne sont pas des ventes
            print(f"  HV {house} : {len(prev_lots)} → {len(lots)} enchères, ventes non estimées")
    store.write_hourly(house, ts, summary, sales or {})
    store.save_prev(house, ts, lots)
    today = utc(ts).strftime("%Y-%m-%d")
    prof = store.profiles(house)
    update_profiles(prof, summary, sales, recent_med7(store, house, today), ts, ZoneInfo(cfg.get("timezone", "Europe/Paris")))
    store.save_profiles(house, prof)
    rcfg = cfg["retention"]
    store.rollup(house, today, rcfg["hourly_days"], rcfg["daily_days"])
    return summary


def fetch_house(api: Blizzard, cfg: dict, house: int, meta: dict) -> tuple[int, list[Lot]] | None:
    ns = f"dynamic-forever-{cfg['region']}"
    base = f"/data/wow/ruleset/{cfg['ruleset']}/auctions/{house}"
    m = meta.setdefault("houses", {}).setdefault(str(house), {})
    st_i, items_json, lm_i = api.get(base, ns, if_modified_since=m.get("lm_items"))
    st_c, comm_json, lm_c = api.get(base + "/commodities", ns, if_modified_since=m.get("lm_comm"))
    if st_i == 304 and st_c == 304:
        return None
    if st_i == 304:
        st_i, items_json, lm_i = api.get(base, ns)
    if st_c == 304:
        st_c, comm_json, lm_c = api.get(base + "/commodities", ns)
    if st_i == 404 and st_c == 404:
        raise SystemExit(f"HV {house} introuvable (404) : vérifie ruleset et id dans config.toml (lance « probe »).")
    # Une moitié absente alors qu'elle existait : relevé incomplet, on attend le suivant.
    for key, st in (("items", st_i), ("comm", st_c)):
        if st == 200:
            m[f"seen_{key}"] = True
        elif m.get(f"seen_{key}"):
            print(f"  HV {house} : réponse incomplète ({key} : HTTP {st}), relevé ignoré")
            return None
    stamps = [t for t in (parse_http_date(lm_i), parse_http_date(lm_c)) if t]
    ts = max(stamps) if stamps else int(time.time())
    if ts <= int(m.get("ts", 0)):
        return None
    lots = normalize(items_json, False) + normalize(comm_json, True)
    if not lots:
        print(f"  HV {house} : aucune enchère lisible, relevé ignoré")
        return None
    m.update({"lm_items": lm_i, "lm_comm": lm_c, "ts": ts})
    m["lots"] = len(lots)
    return ts, lots


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=None)
    ap.add_argument("--data", default="data")
    ap.add_argument("--site", default=None, help="dossier où construire le site")
    ap.add_argument("--site-only", action="store_true", help="construire le site sans faire de relevé")
    args = ap.parse_args(argv)

    cfg = load_config(args.config)
    store = Store(args.data)
    meta = store.meta()
    api = Blizzard(cfg["region"])
    changed, failed, added = [], [], 0
    for h in [] if args.site_only else cfg["houses"]:
        try:
            got = fetch_house(api, cfg, h["id"], meta)
        except (ApiError, OSError) as e:    # un HV en panne ne doit pas faire perdre l'autre
            print(f"{h['name']} ({h['id']}) : ÉCHEC {e}")
            failed.append(h["id"])
            continue
        if not got:
            print(f"{h['name']} ({h['id']}) : rien de neuf")
            continue
        ts, lots = got
        m = meta["houses"][str(h["id"])]
        if cfg.get("history", {}).get("umbral") and not m.get("imported"):
            try:
                m["imported"] = history.import_house(store, cfg["region"], h["id"], ts, _new_profile)
                print(f"{h['name']} : {m['imported']} jours d'historique importés (Umbral Market)")
            except Exception as e:      # facultatif : on réessaiera au prochain relevé
                print(f"{h['name']} : import de l'historique impossible pour l'instant ({e})")
        summary = ingest(store, cfg, h["id"], ts, lots)
        changed.append(h["id"])
        print(f"{h['name']} ({h['id']}) : relevé du {utc(ts):%Y-%m-%d %H:%M} UTC, {len(lots)} enchères, {len(summary)} objets")

    refresh_patches = not args.site_only and (changed or not store.patches())
    if refresh_patches:
        try:
            entries = patches.refresh(store.patches())
            store.save_patches(entries)
            print(f"patchs : {len(entries)} lignes, la dernière du {entries[0]['date']}")
        except Exception as e:      # facultatif : on garde la version précédente
            print(f"patchs : page illisible pour l'instant ({e})")
    if changed or (meta.get("items_left", 1) and not args.site_only):
        items = store.items()
        wanted = Counter()          # les objets les plus vendus d'abord
        for h in cfg["houses"]:
            _, lots = store.prev(h["id"])
            wanted.update(l.item for l in lots)
        added = items_mod.update(api, items, wanted, cfg.get("locale", "en_US"),
                                 cfg["items"]["max_new_per_run"], cfg["items"]["threads"])
        store.save_items(items)
        print(f"objets : {added} ajoutés, {len([k for k in items if k != '_missing'])} connus")
        meta["items_left"] = sum(1 for i in wanted if str(i) not in items and str(i) not in items["_missing"])
        if changed:
            meta["last_run"] = int(time.time())
        store.save_meta(meta)
    print(f"appels API : {api.calls}")

    if args.site and (changed or args.site_only):
        from .site import build
        build(cfg, store, args.site)

    out = os.environ.get("GITHUB_OUTPUT")
    if out and not args.site_only:
        with open(out, "a") as f:
            f.write(f"changed={'true' if changed or added or (refresh_patches and store.patches()) else 'false'}\n")
    # une panne courte de Blizzard ne mérite pas un e-mail d'échec toutes les 10 minutes
    stale = time.time() - int(meta.get("last_run", 0)) > 6 * 3600
    return 1 if failed and not changed and stale else 0


if __name__ == "__main__":
    sys.exit(main())
