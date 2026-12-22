"""Génère un faux historique de 5 semaines (marché simulé) pour tester et prévisualiser le site.

Usage : python tests/demo.py /tmp/demo-data /tmp/demo-site
"""
from __future__ import annotations

import math
import time
import random
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from criee.collect import ingest, load_config  # noqa: E402
from criee.market import Lot  # noqa: E402
from criee.site import build  # noqa: E402
from criee.store import Store  # noqa: E402

# id: (nom, qualité, prix marchand, icône, catégorie, prix de base, empilable, tendance/jour, volatilité, ventes/h)
ITEMS = {
    2589: ("Linen Cloth", 1, 13, "inv_fabric_linen_01", "Trade Goods", 60, True, -0.012, 0.04, 40),
    12359: ("Thorium Bar", 1, 600, "inv_ingot_07", "Trade Goods", 9500, True, 0.0, 0.05, 12),
    12363: ("Arcane Crystal", 2, 2000, "inv_misc_gem_crystal_01", "Trade Goods", 780000, True, 0.01, 0.06, 1.2),
    13468: ("Black Lotus", 2, 1000, "inv_misc_herb_blacklotus", "Trade Goods", 1450000, True, 0.0, 0.12, 0.6),
    5530: ("Blinding Powder", 1, 125, "inv_misc_powder_black", "Reagent", 118, True, 0.0, 0.01, 2),
    7076: ("Essence of Earth", 2, 1000, "inv_misc_gem_emerald_02", "Trade Goods", 4200, True, 0.006, 0.05, 6),
    11735: ("Ragefury Eyepatch", 3, 3500, "inv_misc_bandana_03", "Armor", 260000, False, 0.0, 0.08, 0.05),
    18825: ("Grand Marshal's Aegis", 4, 9000, "inv_shield_05", "Armor", 0, False, 0.0, 0.0, 0),
}


def weekly(wd):   # dimanche et lundi soir plus chers
    return 1 + 0.06 * math.cos((wd - 6) / 7 * 2 * math.pi)


def hourly(h):    # pic de prix en soirée
    return 1 + 0.04 * math.cos((h - 21) / 24 * 2 * math.pi)


def simulate(data_dir: str, days: int = 35, seed: int = 7) -> Store:
    random.seed(seed)
    cfg = load_config()
    store = Store(data_dir)
    store.save_items({str(k): [v[0], v[1], v[2], v[3], v[4]] for k, v in ITEMS.items()})
    now = int(time.time()) // 3600 * 3600
    start = now - (days * 24 - 1) * 3600
    aid = [1000]
    books: dict[int, dict[int, list]] = {h["id"]: {i: [] for i in ITEMS} for h in cfg["houses"]}

    def new_lot(item, ts, price):
        aid[0] += 1
        stack = ITEMS[item][6]
        qty = random.choice([1, 5, 10, 20]) if stack else 1
        return {"aid": aid[0], "item": item, "unit": max(1, int(price)), "qty": qty, "end": ts + random.choice([12, 24, 48]) * 3600}

    for step in range(days * 24):
        ts = start + step * 3600
        t = datetime.fromtimestamp(ts, timezone.utc)
        for h in cfg["houses"]:
            hid = h["id"]
            factor = 1.0 if hid == 111 else 1.12
            for item, spec in ITEMS.items():
                base, stack, tr, vol, rate = spec[5], spec[6], spec[7], spec[8], spec[9]
                if not base:
                    continue
                book = books[hid][item]
                target = base * factor * weekly(t.weekday()) * hourly(t.hour) * (1 + tr) ** (step / 24)
                # expirations
                book[:] = [l for l in book if l["end"] > ts]
                # achats : du moins cher au plus cher
                demand = random.expovariate(1 / rate) * hourly(t.hour) if rate else 0
                book.sort(key=lambda l: l["unit"])
                while demand >= 1 and book and book[0]["unit"] <= target * 1.15:
                    take = min(book[0]["qty"], int(demand))
                    book[0]["qty"] -= take
                    demand -= take
                    if book[0]["qty"] <= 0:
                        book.pop(0)
                    if not stack:
                        break
                # nouvelles mises en vente
                for _ in range(random.randint(0, 3 if stack else 1)):
                    book.append(new_lot(item, ts, target * random.lognormvariate(0, vol)))
                # annulations occasionnelles
                if book and random.random() < 0.05:
                    book.pop(random.randrange(len(book)))
                if len(book) < 2:
                    book.append(new_lot(item, ts, target * 1.1))
            lots = []
            for item, book in books[hid].items():
                for l in book:
                    left = (l["end"] - ts) / 3600
                    tl = 1 if left < 0.5 else 2 if left < 2 else 3 if left < 12 else 4
                    lots.append(Lot(l["aid"], item, l["qty"], l["unit"], tl, ITEMS[item][6]))
            ingest(store, cfg, hid, ts, lots)
            m = store.meta()
            m.setdefault("houses", {})[str(hid)] = {"ts": ts, "lots": len(lots)}
            store.save_meta(m)
    return store


if __name__ == "__main__":
    data_dir = sys.argv[1] if len(sys.argv) > 1 else "/tmp/criee-demo-data"
    site_dir = sys.argv[2] if len(sys.argv) > 2 else "/tmp/criee-demo-site"
    st = simulate(data_dir)
    build(load_config(), st, site_dir)
