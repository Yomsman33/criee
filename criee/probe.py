"""Diagnostic : affiche ce que l'API renvoie vraiment (rulesets, HV, format des enchères).

Usage : python -m criee.probe
"""
from __future__ import annotations

import json
import sys

from .api import ApiError, Blizzard, parse_http_date
from .collect import load_config
from .market import normalize, summarize


def show(title, status, data, lm=None, keep=1500):
    print(f"\n=== {title} : HTTP {status}" + (f", Last-Modified {lm}" if lm else ""))
    if data is not None:
        txt = json.dumps(data, ensure_ascii=False)
        print(txt[:keep] + (" …" if len(txt) > keep else ""))


class Safe(Blizzard):
    """Affiche les erreurs au lieu de s'arrêter : c'est un diagnostic."""
    def get(self, *a, **k):
        try:
            return super().get(*a, **k)
        except ApiError as e:
            print(f"\n!!! {e}")
            return e.status, None, None


def main() -> int:
    cfg = load_config()
    region, rs = cfg["region"], cfg["ruleset"]
    api = Safe(region, retries=1)
    dyn = f"dynamic-forever-{region}"
    show("Index des rulesets", *api.get("/data/wow/ruleset/index", dyn)[:2])
    show(f"HV du ruleset {rs}", *api.get(f"/data/wow/ruleset/{rs}/auctions/", dyn)[:2], keep=4000)
    for h in cfg["houses"]:
        base = f"/data/wow/ruleset/{rs}/auctions/{h['id']}"
        for suffix, comm in (("", False), ("/commodities", True)):
            st, data, lm = api.get(base + suffix, dyn)
            auctions = (data or {}).get("auctions", []) or []
            print(f"\n=== {h['name']} {h['id']}{suffix} : HTTP {st}, {len(auctions)} enchères, "
                  f"Last-Modified {lm} ({parse_http_date(lm)})")
            for a in auctions[:3]:
                print("   ", json.dumps(a, ensure_ascii=False))
            keys = set()
            for a in auctions[:500]:
                keys.update(a.keys())
            print("    champs vus :", sorted(keys))
            lots = normalize(data, comm)
            s = summarize(lots)
            print(f"    {len(lots)} lots lus, {len(s)} objets distincts, "
                  f"{sum(1 for l in lots if l.unit is None)} sans achat immédiat")
    for ns in (f"static-forever-{region}", f"static-classic1x-{region}"):
        st, data, _ = api.get("/data/wow/item/2589", ns, {"locale": cfg.get("locale", "en_US")})
        show(f"Objet 2589 (Linen Cloth) dans {ns}", st, data, keep=800)
    print(f"\nappels API : {api.calls}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
