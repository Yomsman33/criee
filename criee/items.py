"""Nom, qualité, prix marchand et icône des objets, via l'API (avec repli sur d'autres namespaces)."""
from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor

from .api import Blizzard

QUALITY = {"POOR": 0, "COMMON": 1, "UNCOMMON": 2, "RARE": 3, "EPIC": 4, "LEGENDARY": 5, "ARTIFACT": 6, "HEIRLOOM": 7}
RETRY_MISSING_AFTER = 7 * 86400


def _namespaces(region: str) -> list[str]:
    return [f"static-forever-{region}", f"static-classic1x-{region}", f"static-classic-{region}", f"static-{region}"]


def _icon_name(media: dict | None) -> str | None:
    for asset in (media or {}).get("assets", []) or []:
        if asset.get("key") == "icon":
            name = str(asset.get("value", "")).rsplit("/", 1)[-1]
            return name.rsplit(".", 1)[0] or None
    return None


def fetch_one(api: Blizzard, item_id: int, locale: str) -> list | None:
    for ns in _namespaces(api.region):
        status, data, _ = api.get(f"/data/wow/item/{item_id}", ns, {"locale": locale})
        if status == 200 and data:
            name = data.get("name")
            if isinstance(name, dict):
                name = name.get(locale) or next(iter(name.values()), None)
            quality = (data.get("quality") or {}).get("type")
            klass = (data.get("item_class") or {}).get("name")
            if isinstance(klass, dict):
                klass = klass.get(locale)
            icon = None
            mstatus, media, _ = api.get(f"/data/wow/media/item/{item_id}", ns)
            if mstatus == 200:
                icon = _icon_name(media)
            # [nom, qualité, prix marchand (cuivre), icône, catégorie]
            return [name or f"Objet {item_id}", QUALITY.get(str(quality), 1), int(data.get("sell_price") or 0),
                    icon, klass or ""]
    return None


def update(api: Blizzard, items: dict, wanted: set[int], locale: str, max_new: int, threads: int) -> int:
    """Complète `items` (clé = id en texte). Renvoie le nombre d'objets ajoutés."""
    missing = items.setdefault("_missing", {})
    now = int(time.time())
    todo = [i for i in sorted(wanted)
            if str(i) not in items and now - int(missing.get(str(i), 0)) > RETRY_MISSING_AFTER][:max_new]
    if not todo:
        return 0
    added = 0
    with ThreadPoolExecutor(max_workers=threads) as pool:
        for item_id, info in zip(todo, pool.map(lambda i: _safe(api, i, locale), todo)):
            if info:
                items[str(item_id)] = info
                missing.pop(str(item_id), None)
                added += 1
            else:
                missing[str(item_id)] = now
    return added


def _safe(api, item_id, locale):
    try:
        return fetch_one(api, item_id, locale)
    except Exception as e:  # une erreur sur un objet ne doit pas bloquer le relevé
        print(f"  objet {item_id} : {e}")
        return None
