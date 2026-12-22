"""Indicateurs de prix et conseil de vente."""
from __future__ import annotations

import math
from statistics import median

VERDICTS = {
    "marchand": "Vends au marchand",
    "insuffisant": "Données insuffisantes",
    "seul": "Personne n'en vend",
    "stable": "Prix stable : vends quand tu veux",
    "vite": "Vends vite, ça baisse",
    "maintenant": "Vends maintenant",
    "attends": "Attends",
    "correct": "Prix correct",
}
CONFIDENCE = ["insuffisante", "faible", "moyenne", "bonne"]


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
    series = [v for v in series if v is not None]
    if len(series) < 5:
        return None
    last, before = series[-3:], series[-10:-3]
    mb = median(before) if before else None
    return (median(last) / mb - 1) if mb else None


def price_floor(sell_price: int, cut: float, deposit_rate_12h: float, hours: int, failures: int) -> int:
    """Prix unitaire minimal pour que vendre à l'HV rapporte plus que le marchand."""
    deposit = max(1.0, sell_price * deposit_rate_12h * hours / 12) if sell_price else 1.0
    return max(1, math.ceil((sell_price + failures * deposit) / (1 - cut)))


def recommended_price(book, sold_per_day, hours: int) -> int | None:
    """Plus haut palier dont le stock moins cher devrait s'écouler pendant la mise en vente, moins 1 pc."""
    if not book:
        return None
    price = book[0][0]
    if sold_per_day:
        allowed = sold_per_day * hours / 24 * 0.5
        cheaper = 0
        for p, q in book:
            if cheaper <= allowed:
                price = p
            else:
                break
            cheaper += q
    return max(1, price - 1)


def analyze(days: list[dict], current, sell_price: int, cut: float, cfg: dict, hours: int = 24) -> dict:
    """`days` : [{date, min, mkt, qty, sold, n, full}] du plus ancien au plus récent (dernier = aujourd'hui partiel).
    `current` : résumé du dernier relevé (min, mkt, qty, book) ou None si l'objet n'est plus en vente."""
    mkts = [d["mkt"] for d in days]
    m30 = mkts[-30:]
    med7, med30 = _med(mkts[-7:]), _med(m30)
    ndays = sum(1 for v in m30 if v is not None)
    nsnap = sum(d.get("n") or 0 for d in days[-30:])
    full = [d for d in days if d.get("full")]
    sold_days = [d["sold"] for d in full[-7:] if d.get("sold") is not None]
    sold_per_day = median(sold_days) if len(sold_days) >= 2 else None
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
    raw = recommended_price(current.book, sold_per_day, hours) if current else (round(med30) if med30 else None)
    if raw and current:
        # jamais plus de 10 % au-dessus du prix du marché ou de la médiane 7 j (le carnet visible est tronqué)
        cap = round(max(current.mkt, med7 or 0) * 1.10)
        raw = max(1, min(raw, max(cap, current.min - 1)))
    pstar = max(raw, floor) if raw else None

    target = None
    if raw is not None and sell_price and raw < floor:
        verdict = "marchand"
    elif current is None:
        verdict = "seul"
    elif conf == 0:
        verdict = "insuffisant"
    elif tr is not None and tr < -0.08 and stock is not None and stock > 1.3:
        verdict = "vite"
    elif pct is not None and pct >= 0.7 and med30 and cur_mkt >= med30 * 1.02:
        verdict = "maintenant"
    elif pct is not None and pct <= 0.3 and med30 and cur_mkt <= med30 * 0.98 and (tr is None or tr >= -0.08):
        verdict = "attends"
        target = round(med30)
    elif vol is not None and vol < 0.03:
        verdict = "stable"
    else:
        verdict = "correct"

    return {
        "med7": round(med7) if med7 else None, "med30": round(med30) if med30 else None,
        "pct": round(pct, 2) if pct is not None else None, "trend": round(tr, 3) if tr is not None else None,
        "vol": round(vol, 3) if vol is not None else None, "stock": round(stock, 2) if stock is not None else None,
        "sold_day": round(sold_per_day, 1) if sold_per_day else None, "conf": conf, "ndays": ndays,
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
