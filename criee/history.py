"""Historique de départ : prix jour par jour d'Umbral Market (https://umbralmarket.com/forever).

Leur API est gratuite, sans clé : une requête par HV, une seule fois. Conditions : afficher un lien
« Data by Umbral Market » là où les prix apparaissent, ne pas revendre ni republier comme son propre flux.
Les données importées restent à part (dossier import/) et ne contiennent pas de ventes.
"""
from __future__ import annotations

import gzip
import json
import os
import urllib.request
from collections import deque
from datetime import date
from statistics import median

from .store import DAILY_FIELDS, Store, utc, write_csv_gz

URL = "https://umbralmarket.com/api/forever/v1/history"
USER_AGENT = "Criee/1.0 (+https://github.com/Yomsman33/criee)"
CREDIT = ("Prix d'avant le premier relevé de Criée : Data by Umbral Market, https://umbralmarket.com/forever\n"
          "Ne pas revendre ni republier comme son propre flux de prix.\n")


def download(region: str, house: int) -> dict:
    base = os.environ.get("CRIEE_HISTORY_URL") or URL
    req = urllib.request.Request(f"{base}?region={region}&house={house}",
                                 headers={"User-Agent": USER_AGENT, "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=120) as r:
        raw = r.read()
        if r.headers.get("Content-Encoding") == "gzip":
            raw = gzip.decompress(raw)
    return json.loads(raw)


def parse(payload: dict, house: int, today: str) -> dict[str, list[list]]:
    """{jour: lignes au format journalier}, jours terminés seulement."""
    if int(payload.get("house", house)) != house or payload.get("res", "1d") != "1d":
        raise ValueError("historique inattendu (autre HV ou autre résolution)")
    col = {name: i for i, name in enumerate(payload["fields"])}
    days = [utc(int(t)).strftime("%Y-%m-%d") for t in payload["days"]]
    out: dict[str, list[list]] = {}
    for item, values in payload["items"].items():
        if len(values) != len(days):
            continue
        for day, v in zip(days, values):
            if not v or day >= today or not v[col["mkt"]]:
                continue
            mkt = round(v[col["mkt"]])
            # ventes vides : inconnues. n = 24 : moyenne des relevés horaires de la journée.
            out.setdefault(day, []).append(
                [day, int(item), round(v[col["minp"]] or mkt), mkt, mkt, round(v[col["qty"]] or 0), "", 24])
    for rows in out.values():
        rows.sort(key=lambda r: r[1])
    return out


def seed_weekdays(prof: dict, by_day: dict[str, list[list]], ts: int, new_profile):
    """Amorce le profil « jour de la semaine » : prix du jour / médiane des 7 jours précédents."""
    recent: dict[int, deque] = {}
    for day in sorted(by_day):
        wd = date.fromisoformat(day).weekday()
        for row in by_day[day]:
            item, mkt = row[1], row[3]
            last = recent.setdefault(item, deque(maxlen=7))
            if len(last) >= 4:
                r = min(5.0, max(0.2, mkt / median(last)))
                p = prof["items"].setdefault(str(item), new_profile())
                p["t"] = ts
                p["d"][wd][0] = round(p["d"][wd][0] + 24 * r, 3)
                p["d"][wd][1] += 24
            last.append(mkt)


def import_house(store: Store, region: str, house: int, ts: int, new_profile) -> int:
    """Télécharge et enregistre l'historique d'un HV. Renvoie le nombre de jours importés."""
    by_day = parse(download(region, house), house, utc(ts).strftime("%Y-%m-%d"))
    if not by_day:
        raise ValueError("historique vide")
    for day, rows in by_day.items():
        write_csv_gz(store.import_path(house, day), DAILY_FIELDS, rows)
    (store.root / "import" / "SOURCE.txt").write_text(CREDIT, encoding="utf-8")
    prof = store.profiles(house)
    seed_weekdays(prof, by_day, ts, new_profile)
    store.save_profiles(house, prof)
    return len(by_day)
