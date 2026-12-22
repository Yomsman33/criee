"""Nom, qualité, prix marchand et icône des objets, via l'API (avec repli sur d'autres namespaces)."""
from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor

from .api import ApiError, Blizzard

QUALITY = {"POOR": 0, "COMMON": 1, "UNCOMMON": 2, "RARE": 3, "EPIC": 4, "LEGENDARY": 5, "ARTIFACT": 6, "HEIRLOOM": 7}
RETRY_MISSING_AFTER = 7 * 86400
TIME_BUDGET = 420      # s : au-delà, on finira au prochain relevé
MAX_ERRORS = 40        # API des objets en panne : on n'insiste pas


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
        try:
            status, data, _ = api.get(f"/data/wow/item/{item_id}", ns, {"locale": locale}, retries=1)
        except ApiError as e:
            if e.status in (400, 403):   # namespace refusé : on essaie le suivant
                continue
            raise
        if status == 200 and data:
            name = data.get("name")
            if isinstance(name, dict):
                name = name.get(locale) or next(iter(name.values()), None)
            quality = (data.get("quality") or {}).get("type")
            klass = (data.get("item_class") or {}).get("name")
            if isinstance(klass, dict):
                klass = klass.get(locale)
            icon = None
            try:
                mstatus, media, _ = api.get(f"/data/wow/media/item/{item_id}", ns, retries=1)
                icon = _icon_name(media) if mstatus == 200 else None
            except Exception:  # l'icône est facultative
                pass
            # [nom, qualité, prix marchand (cuivre), icône, catégorie]
            return [name or f"Objet {item_id}", QUALITY.get(str(quality), 1), int(data.get("sell_price") or 0),
                    icon, klass or ""]
    return None


def update(api: Blizzard, items: dict, wanted: dict[int, int], locale: str, max_new: int, threads: int) -> int:
    """Complète `items` (clé = id en texte). Renvoie le nombre d'objets ajoutés."""
    missing = items.setdefault("_missing", {})
    now = int(time.time())
    todo = [i for i in sorted(wanted, key=lambda i: -wanted[i])
            if str(i) not in items and now - int(missing.get(str(i), 0)) > RETRY_MISSING_AFTER][:max_new]
    if not todo:
        return 0
    added = 0
    deadline = time.monotonic() + TIME_BUDGET
    errors = []

    def work(item_id):
        """('ok', infos) | ('absent', None) | ('plus tard', None)"""
        if len(errors) >= MAX_ERRORS or time.monotonic() > deadline:
            return "plus tard", None
        try:
            info = fetch_one(api, item_id, locale)
            return ("ok", info) if info else ("absent", None)
        except Exception as e:  # panne passagère : on réessaiera au prochain relevé
            errors.append(e)
            return "plus tard", None

    with ThreadPoolExecutor(max_workers=threads) as pool:
        for item_id, (state, info) in zip(todo, pool.map(work, todo)):
            if state == "ok":
                items[str(item_id)] = info
                missing.pop(str(item_id), None)
                added += 1
            elif state == "absent":
                missing[str(item_id)] = now
    if errors:
        print(f"objets : {len(errors)} erreurs, on réessaiera (ex. {errors[0]})")
    return added
