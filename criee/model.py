"""Prévision du prix à quelques jours, apprise sur l'historique de l'HV et notée sur des jours qu'elle n'a pas vus.

Constat sur les données réelles (novembre-décembre 2026) : suivre la tendance ne marche pas à l'HV. Un prix qui
s'écarte de sa normale y revient, et un stock qui gonfle annonce une baisse. Le modèle est une régression
robuste (moindre écart absolu) sur ces signaux, une par HV et par famille (matériaux et consommables à gros ou
petit volume, équipement).

Chaque prévision est ensuite comparée à toutes les prévisions semblables faites dans le passé, avec seulement
ce qui était connu ce jour-là : on affiche ce qui s'est réellement passé, pas la sortie brute du modèle.
"""
from __future__ import annotations

import warnings

import numpy as np

SIGNALS = ["écart à la semaine", "écart au mois", "tendance", "variation d'hier", "stock", "variation du stock",
           "variabilité"]
AHEAD = (2, 6)              # on prévoit le prix médian des jours +2 à +6
MIN_PAST = 13               # jours d'historique nécessaires avant une prévision
MIN_TRAIN_DAYS = 5
EVAL_DAYS = 45
TRAIN_DAYS = 90
EDGES = [-0.4, -0.2, -0.1, -0.05, -0.02, 0.02, 0.05, 0.1, 0.2]
# familles : nom, équipement ?, stock médian minimal et maximal
FAMILIES = [("gros", False, 1000, np.inf), ("petit", False, 50, 1000), ("equip", True, 8, np.inf)]
MIN_PRICE = 20
MIN_CASES = 40


def _med(a):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        return np.nanmedian(a, axis=1)


def signals(L, LQ, t):
    p = L[:, t]
    prev = _med(L[:, t - 1:t])
    prev = np.where(np.isfinite(prev), prev, p)
    diffs = np.abs(np.diff(L[:, max(0, t - 13):t + 1], axis=1))
    F = np.stack([
        p - _med(L[:, max(0, t - 6):t + 1]),
        p - _med(L[:, max(0, t - 29):t + 1]),
        _med(L[:, t - 2:t + 1]) - _med(L[:, max(0, t - 9):t - 2]),
        p - prev,
        LQ[:, t] - _med(LQ[:, max(0, t - 13):t + 1]),
        LQ[:, t] - _med(LQ[:, t - 3:t]),
        _med(diffs)], axis=1)
    F[:, :4] = np.clip(F[:, :4], -0.7, 0.7)
    F[:, 4:6] = np.clip(F[:, 4:6], -1.5, 1.5)
    F[:, 6] = np.clip(F[:, 6], 0, 0.4)
    return F


def fit(X, y, ridge=30.0, steps=12):
    """Régression par moindre écart absolu (moindres carrés repondérés)."""
    X1 = np.c_[X, np.ones(len(X))]
    R = ridge * np.diag([1.0] * X.shape[1] + [0.0])
    s = np.ones(len(X))
    for _ in range(steps + 1):
        A = X1 * s[:, None]
        w = np.linalg.solve(A.T @ X1 + R, A.T @ y)
        s = 1 / np.maximum(np.abs(y - X1 @ w), 0.03)
        s /= s.mean()
    return w


def _predict(w, X):
    return X @ w[:-1] + w[-1]


def forecast(P, Q, gear) -> tuple[dict[int, dict], list[dict]]:
    """P, Q : prix et stock [objet, jour] (NaN = inconnu), dernier jour = maintenant. gear : équipement ou non.

    Renvoie ({ligne: {down, up, move, n}}, bilan par famille et par tranche de prévision).
    """
    T = P.shape[1]
    out: dict[int, dict] = {}
    report: list[dict] = []
    if T < MIN_PAST + AHEAD[1] + MIN_TRAIN_DAYS + 2:
        return out, report
    L = np.log(np.where(P > 0, P, np.nan))
    LQ = np.log(np.where(np.isfinite(Q), np.maximum(Q, 1), np.nan))
    now = T - 1
    first = max(MIN_PAST, now - TRAIN_DAYS)
    F = {t: signals(L, LQ, t) for t in range(first, T)}
    last_known = now - AHEAD[1]
    Y = {t: np.clip(_med(L[:, t + AHEAD[0]:t + AHEAD[1] + 1]) - L[:, t], -1, 1) for t in range(first, last_known + 1)}
    seen = np.isfinite(P[:, max(0, now - 13):]).sum(1)
    medq, medp = _med(Q[:, max(0, now - 29):]), _med(P[:, max(0, now - 29):])

    for family, is_gear, qmin, qmax in FAMILIES:
        grp = (gear == is_gear) & (medq >= qmin) & (medq < qmax) & (medp >= MIN_PRICE)
        ok = {t: grp & np.isfinite(F[t]).all(1) for t in F}

        def train(until):
            days = [s for s in Y if s <= until]
            if len(days) < MIN_TRAIN_DAYS:
                return None
            X = np.concatenate([F[s][ok[s]] for s in days])
            y = np.concatenate([Y[s][ok[s]] for s in days])
            g = np.isfinite(y)
            return fit(X[g], y[g]) if g.sum() >= 500 else None

        preds, reals = [], []
        for t in range(max(first, last_known - EVAL_DAYS + 1), last_known + 1):
            w = train(t - AHEAD[1])         # rien de postérieur à t n'est utilisé
            if w is None:
                continue
            k = ok[t] & np.isfinite(Y[t])
            preds.append(_predict(w, F[t][k]))
            reals.append(Y[t][k])
        w = train(last_known)
        if not preds or w is None:
            continue
        p, y = np.concatenate(preds), np.concatenate(reals)
        bins = np.digitize(p, EDGES)
        stats, bias = {}, {}
        for b in range(len(EDGES) + 1):
            r = y[bins == b]
            if len(r) < MIN_CASES:
                continue
            stats[b] = {"down": float(np.mean(r < -0.01)), "up": float(np.mean(r > 0.01)),
                        "move": float(np.expm1(np.median(r))), "n": int(len(r))}
            bias[b] = float(np.median(r - p[bins == b]))        # erreur habituelle du modèle dans cette tranche
            report.append({"family": family, "lo": EDGES[b - 1] if b else None,
                           "hi": EDGES[b] if b < len(EDGES) else None,
                           **{k: round(v, 3) for k, v in stats[b].items()}})
        usable = ok[now] & (seen >= 9)
        for i, v in zip(np.where(usable)[0], _predict(w, F[now][usable])):
            b = int(np.digitize(v, EDGES))
            while b not in stats and b != len(EDGES) // 2:      # tranche extrême trop rare : la voisine, plus prudente
                b += 1 if b < len(EDGES) // 2 else -1
            if b in stats:      # fréquences de la tranche, ampleur propre à l'objet et corrigée du biais
                out[int(i)] = {**stats[b], "move": float(np.expm1(v + bias[b]))}
    return out, report
