"""Estimation des ventes en comparant deux relevés successifs de l'HV.

On ne peut jamais distinguer à coup sûr une vente d'une annulation : le résultat est une estimation.
Règles :
- Empilable (commodity) dont la quantité baisse : vente certaine (pas d'annulation partielle).
- Empilable disparu alors qu'un lot moins cher du même objet est resté intact : annulé ou expiré
  (le serveur vend toujours le moins cher d'abord), donc pas une vente.
- Empilable disparu « au plancher » : vendu, sauf s'il expirait bientôt (SHORT) ; compté à moitié s'il
  pouvait expirer (MEDIUM), et peu si un lot de même taille réapparaît moins cher (remise en vente).
- Objet disparu avec LONG ou VERY_LONG : il ne pouvait pas expirer, donc vendu ou annulé ;
  pondéré par sa position de prix (proche du minimum : probablement vendu).
- Objet disparu avec SHORT ou MEDIUM : peut avoir expiré, on ne compte rien.
- Remise en vente détectée (nouvelle enchère, même objet, même quantité, durée maximale, autre prix) : annulé.
"""
from __future__ import annotations

from .market import Lot


def _price_weight(unit: int | None, floor: int | None) -> float:
    if not unit or not floor:
        return 0.5
    r = unit / floor
    if r <= 1.1:
        return 0.9
    if r >= 1.5:
        return 0.1
    return 0.9 - (r - 1.1) / 0.4 * 0.8


def estimate(prev: list[Lot], cur: list[Lot]) -> dict[int, tuple[float, int]]:
    """Renvoie {itemID: (ventes estimées, dont ventes certaines)}."""
    cur_by_id = {lot.aid: lot for lot in cur}
    prev_ids = {lot.aid for lot in prev}

    # Plus bas prix d'un lot resté intact, et plus bas prix précédent, par objet
    intact_min: dict[int, int] = {}
    prev_min: dict[int, int] = {}
    for lot in prev:
        if lot.unit is None:
            continue
        if lot.item not in prev_min or lot.unit < prev_min[lot.item]:
            prev_min[lot.item] = lot.unit
        c = cur_by_id.get(lot.aid)
        if c is not None and c.qty == lot.qty and lot.commodity:
            if lot.item not in intact_min or lot.unit < intact_min[lot.item]:
                intact_min[lot.item] = lot.unit

    # Nouvelles enchères à durée maximale, pour repérer les remises en vente
    relist: dict[tuple[int, int], list[Lot]] = {}
    for lot in cur:
        if lot.aid not in prev_ids and lot.tl == 4 and (not lot.commodity or lot.qty > 1):
            relist.setdefault((lot.item, lot.qty), []).append(lot)

    out: dict[int, list] = {}
    for lot in prev:
        if lot.unit is None:
            continue
        c = cur_by_id.get(lot.aid)
        sold, certain = 0.0, 0
        if c is not None:
            if c.qty < lot.qty:
                sold = certain = lot.qty - c.qty
        elif lot.commodity:
            floor = intact_min.get(lot.item)
            if floor is not None and lot.unit > floor:
                sold = 0.0
            elif lot.tl != 1:
                again = relist.get((lot.item, lot.qty), [])
                match = next((n for n in again if n.unit is not None and n.unit < lot.unit), None)
                if match is not None:
                    again.remove(match)
                sold = lot.qty * (0.3 if match is not None else 0.45 if lot.tl == 2 else 0.85)
        else:
            if lot.tl in (3, 4):
                candidates = relist.get((lot.item, lot.qty))
                match = next((n for n in candidates or [] if n.unit != lot.unit), None)
                if match is not None:
                    candidates.remove(match)
                else:
                    sold = lot.qty * _price_weight(lot.unit, prev_min.get(lot.item))
        if sold:
            acc = out.setdefault(lot.item, [0.0, 0])
            acc[0] += sold
            acc[1] += certain
    return {k: (round(v[0], 2), v[1]) for k, v in out.items()}
