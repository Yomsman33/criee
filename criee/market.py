"""Normalisation des enchères et résumé par objet."""
from __future__ import annotations

from dataclasses import dataclass

TIME_LEFT = {"SHORT": 1, "MEDIUM": 2, "LONG": 3, "VERY_LONG": 4}


@dataclass(slots=True)
class Lot:
    aid: int
    item: int
    qty: int
    unit: int | None      # prix unitaire d'achat immédiat (cuivre), None si enchère sans achat immédiat
    tl: int               # 1 SHORT, 2 MEDIUM, 3 LONG, 4 VERY_LONG, 0 inconnu
    commodity: bool


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def normalize(payload: dict | None, commodity: bool) -> list[Lot]:
    """Accepte le format de l'API (items ou commodities) en restant tolérant aux variantes."""
    out: list[Lot] = []
    for a in (payload or {}).get("auctions", []) or []:
        item = a.get("item")
        item_id = _int(item.get("id")) if isinstance(item, dict) else _int(item)
        aid = _int(a.get("id"))
        qty = _int(a.get("quantity")) or 1
        if not item_id or aid is None or qty <= 0:
            continue
        unit = _int(a.get("unit_price"))
        if not unit:
            buyout = _int(a.get("buyout"))
            unit = round(buyout / qty) if buyout else None
        out.append(Lot(aid, item_id, qty, unit if unit and unit > 0 else None,
                       TIME_LEFT.get(str(a.get("time_left", "")).upper(), 0), commodity))
    return out


@dataclass(slots=True)
class Summary:
    item: int
    min: int
    mkt: int
    qty: int
    n: int
    book: list   # [[prix, quantité], ...] paliers les moins chers
    commodity: bool = True


def summarize(lots: list[Lot], mkt_quantile: float = 0.15, book_size: int = 12) -> dict[int, Summary]:
    by_item: dict[int, list[tuple[int, int]]] = {}
    gear: set[int] = set()
    for lot in lots:
        if lot.unit is None:
            continue
        by_item.setdefault(lot.item, []).append((lot.unit, lot.qty))
        if not lot.commodity:
            gear.add(lot.item)
    out: dict[int, Summary] = {}
    for item, rows in by_item.items():
        rows.sort()
        total = sum(q for _, q in rows)
        target = max(1, total * mkt_quantile)
        # prix du marché : prix unitaire moyen des 15 % d'unités les moins chères
        acc, paid = 0.0, 0.0
        for price, q in rows:
            take = min(q, target - acc)
            acc += take
            paid += take * price
            if acc >= target:
                break
        mkt = max(rows[0][0], round(paid / acc))
        book: list[list[int]] = []
        for price, q in rows:
            if book and book[-1][0] == price:
                book[-1][1] += q
            elif len(book) < book_size:
                book.append([price, q])
            else:
                break
        out[item] = Summary(item, rows[0][0], mkt, total, len(rows), book, item not in gear)
    return out
