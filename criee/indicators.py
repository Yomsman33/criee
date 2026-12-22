"""Indicateurs de prix et conseil de vente."""
from __future__ import annotations

import math
from statistics import median

def _med(values):
    values = [v for v in values if v is not None]
    return median(values) if values else None


def percentile(value, series) -> float | None:
    series = [v for v in series if v is not None]
    if value is None or not series:
        return None
    below = sum(1 for v in series if v < value)
    equal = sum(1 for v in series if v == value)
    return (below + 0.5 * equal) / len(series)


def volatility(series) -> float | None:
    series = [v for v in series if v is not None]
    if len(series) < 5:
        return None
    m = median(series)
    if not m:
        return None
    mad = median(abs(v - m) for v in series)
    return 1.4826 * mad / m


def trend(series) -> float | None:
    """médiane des 3 derniers jours / médiane des 7 jours précédents − 1."""
    last = [v for v in series[-3:] if v is not None]
    before = [v for v in series[-10:-3] if v is not None]
    if len(last) < 2 or len(before) < 3:
        return None
    mb = median(before)
    return median(last) / mb - 1 if mb else None


def price_floor(sell_price: int, cut: float, deposit_rate_12h: float, hours: int, failures: int) -> int:
    """Prix unitaire minimal pour que vendre à l'HV rapporte plus que le marchand."""
    deposit = max(1.0, sell_price * deposit_rate_12h * hours / 12) if sell_price else 1.0
    return max(1, math.ceil((sell_price + failures * deposit) / (1 - cut)))


def recommended_price(current, med7, sold_per_day, hours: int) -> int:
    """Prix unitaire conseillé : 1 pc sous un palier du carnet, sans dépasser de plus de 5 % le prix du marché.

    On part du prix le plus bas (ou du prix du marché si le plus bas n'est qu'un appât), puis on remonte
    tant que le stock moins cher représente moins d'un tiers des ventes attendues pendant la mise en vente.
    """
    start = current.min if current.min >= 0.7 * current.mkt else current.mkt
    price = start
    if sold_per_day:
        allowed = sold_per_day * hours / 24 / 3
        cheaper = 0
        for p, q in current.book:
            if cheaper > allowed:
                break
            price = max(price, p)
            cheaper += q
    cap = max(current.mkt, min(med7 or 0, current.mkt * 1.05))
    return max(1, round(min(price, max(cap, start))) - 1)


def analyze(days: list[dict], current, sell_price: int, cut: float, cfg: dict, hours: int = 24) -> dict:
    """`days` : [{date, min, mkt, qty, sold, n, full}], un élément par jour du calendrier, du plus ancien au plus
    récent (dernier = aujourd'hui, partiel). mkt None : pas en vente ce jour-là ; sold None : aucun relevé.
    `current` : résumé du dernier relevé (min, mkt, qty, book) ou None si l'objet n'est plus en vente."""
    mkts = [d["mkt"] for d in days]
    m30 = mkts[-30:]
    med7, med30 = _med(mkts[-7:]), _med(m30)
    ndays = sum(1 for v in m30 if v is not None)
    nsnap = sum(d.get("n") or 0 for d in days[-30:])
    full = [d for d in days if d.get("full")]
    sold_days = [d["sold"] for d in full[-7:] if d.get("sold") is not None]
    sold_per_day = None
    if len(sold_days) >= 2:
        sold_per_day = median(sold_days)
        if sold_per_day < 1:            # objet qui se vend rarement : la médiane serait trompeuse
            sold_per_day = sum(sold_days) / len(sold_days)
    qty_med = _med([d["qty"] for d in days[-14:] if d.get("qty")])

    cur_mkt = current.mkt if current else None
    pct = percentile(cur_mkt, m30)
    tr = trend(mkts[-30:])
    vol = volatility(m30)
    stock = (current.qty / qty_med) if current and qty_med else None

    if ndays < 7 or nsnap < 20:
        conf = 0
    elif ndays < 14:
        conf = 1
    elif ndays < 28:
        conf = 2
    else:
        conf = 3 if sold_per_day else 2

    floor = price_floor(sell_price, cut, cfg["deposit_rate_12h"], hours, cfg["expected_failures"])
    raw = recommended_price(current, med7, sold_per_day, hours) if current else (round(med30) if med30 else None)
    pstar = max(raw, floor) if raw else None

    # glissade de fond : la semaine est nettement sous le mois et le prix ne remonte pas. Attendre coûterait.
    slide = bool(med7 and med30 and cur_mkt and med7 < 0.93 * med30 and cur_mkt <= med7)

    target = None
    if raw is not None and sell_price and raw < floor:
        verdict = "marchand"
    elif current is None:
        verdict = "seul"
    elif conf == 0:
        verdict = "insuffisant"
    elif slide or (tr is not None and tr < -0.08 and stock is not None and stock > 1.3):
        verdict = "vite"
    elif pct is not None and pct >= 0.7 and med30 and cur_mkt >= med30 * 1.02:
        verdict = "maintenant"
    elif pct is not None and pct <= 0.3 and med7 and med30 and cur_mkt <= min(med7, med30) * 0.95 \
            and (tr is None or tr >= -0.08):
        verdict = "attends"         # creux passager : la semaine et le mois sont tous deux plus hauts
        target = round(min(med7, med30))
    elif vol is not None and vol < 0.03:
        verdict = "stable"
    else:
        verdict = "correct"

    return {
        "med7": round(med7) if med7 else None, "med30": round(med30) if med30 else None,
        "pct": round(pct, 2) if pct is not None else None, "trend": round(tr, 3) if tr is not None else None,
        "vol": round(vol, 3) if vol is not None else None, "stock": round(stock, 2) if stock is not None else None,
        "sold_day": round(sold_per_day, 1 if sold_per_day >= 1 else 2) if sold_per_day is not None else None, "conf": conf, "ndays": ndays,
        "floor": floor, "price": pstar, "net": math.floor(pstar * (1 - cut)) if pstar else None,
        "verdict": verdict, "target": target,
    }


def best_slots(profile: dict | None, min_hour_obs: int = 7, min_day_obs: int = 72) -> dict:
    """Meilleure heure et meilleur jour d'après le profil cumulé d'un objet (ratio prix / médiane 7 j)."""
    out = {}
    if not profile:
        return out
    # heures : au moins 7 relevés par heure (≈ 7 jours) ; jours : ≈ 3 semaines de relevés horaires
    hours = [(s / n, h) for h, (s, n) in enumerate(profile.get("h", [])) if n >= min_hour_obs]
    if len(hours) >= 12:
        out["hour"] = max(hours)[1]
        out["hour_gain"] = round(max(hours)[0] - 1, 3)
    days = [(s / n, d) for d, (s, n) in enumerate(profile.get("d", [])) if n >= min_day_obs]
    if len(days) == 7:
        out["day"] = max(days)[1]
        out["day_gain"] = round(max(days)[0] - 1, 3)
    return out
