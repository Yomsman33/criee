import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from criee.indicators import analyze, percentile, price_floor, recommended_price, trend, volatility  # noqa: E402
from criee.market import Lot, normalize, summarize  # noqa: E402
from criee.sales import estimate  # noqa: E402
from criee.store import Store  # noqa: E402

CFG = {"deposit_rate_12h": 0.15, "expected_failures": 1}


def test_normalize_items_and_commodities():
    items = {"auctions": [
        {"id": 1, "item": {"id": 100}, "buyout": 5000, "quantity": 5, "time_left": "LONG"},
        {"id": 2, "item": {"id": 100}, "bid": 300, "quantity": 1, "time_left": "SHORT"},
        {"id": 3, "item": {"id": 0}, "buyout": 1, "quantity": 1},
    ]}
    comm = {"auctions": [{"id": 9, "item": {"id": 200}, "quantity": 20, "unit_price": 42, "time_left": "VERY_LONG"}]}
    a = normalize(items, False)
    c = normalize(comm, True)
    assert [(l.aid, l.unit, l.tl) for l in a] == [(1, 1000, 3), (2, None, 1)]
    assert c[0].unit == 42 and c[0].commodity and c[0].tl == 4
    assert normalize(None, True) == []


def test_summarize_market_price_resists_bait():
    lots = [Lot(1, 7, 1, 1, 4, True)] + [Lot(i, 7, 10, 100 + i, 4, True) for i in range(2, 12)]
    s = summarize(lots)[7]
    assert s.min == 1 and s.qty == 101
    assert 95 <= s.mkt <= 102   # l'appât à 1 pc ne fait pas le prix du marché
    assert s.book[0] == [1, 1]


def test_sales_commodity_rules():
    prev = [Lot(1, 5, 10, 10, 4, True), Lot(2, 5, 10, 12, 4, True), Lot(3, 5, 10, 15, 4, True), Lot(4, 5, 5, 11, 1, True)]
    cur = [Lot(1, 5, 4, 10, 4, True), Lot(2, 5, 10, 12, 4, True)]
    # 1 : 6 vendues (certain) ; 3 : disparu alors que 2 (moins cher) est intact -> annulé ;
    # 4 : 11 < 12 intact mais SHORT -> peut avoir expiré, rien
    sold, certain = estimate(prev, cur)[5]
    assert certain == 6 and sold == 6


def test_sales_commodity_floor_sold():
    prev = [Lot(1, 5, 10, 10, 4, True), Lot(2, 5, 10, 12, 4, True)]
    cur = [Lot(2, 5, 10, 12, 4, True)]
    sold, certain = estimate(prev, cur)[5]
    assert certain == 0 and 8 <= sold <= 10


def test_sales_items_rules():
    prev = [Lot(1, 8, 1, 1000, 4, False), Lot(2, 8, 1, 2000, 3, False), Lot(3, 8, 1, 1050, 2, False),
            Lot(4, 9, 1, 500, 4, False)]
    cur = [Lot(50, 9, 1, 450, 4, False)]  # remise en vente de 4 à un autre prix
    res = estimate(prev, cur)
    assert 9 not in res                    # annulé puis remis en vente
    sold, _ = res[8]
    assert abs(sold - (0.9 + 0.1)) < 1e-6  # 1 au plancher (0,9) + 2 très cher (0,1) ; 3 MEDIUM ignoré


def test_indicators_helpers():
    assert percentile(5, [1, 2, 3, 4, 5]) == 0.9
    assert volatility([10] * 10) == 0
    assert abs(trend([10] * 7 + [12] * 3) - 0.2) < 1e-9
    assert price_floor(100, 0.05, 0.15, 24, 1) == 137  # ceil((100 + 30) / 0,95)
    book = [[10, 5], [11, 20], [12, 100]]
    cur = Cur(10, 11, 125, book)
    assert recommended_price(cur, 11, None, 24) == 9
    assert recommended_price(cur, 12, 90, 24) == 11     # 25 moins chers <= 30, plafonné à 11 x 1,05
    assert recommended_price(cur, 12, 9, 24) == 9       # 5 moins chers > 3 : on reste sous le plus bas
    bait = Cur(1, 100, 101, [[1, 1], [100, 100]])
    assert recommended_price(bait, 100, None, 24) == 99 # l'appât à 1 pc ne tire pas le conseil vers le bas


class Cur:
    def __init__(self, mn, mkt, qty, book):
        self.min, self.mkt, self.qty, self.book = mn, mkt, qty, book


def days(values, sold=10):
    return [{"date": f"2026-11-{i + 1:02d}", "min": v, "mkt": v, "qty": 100, "sold": sold, "n": 24, "full": True}
            for i, v in enumerate(values)]


def test_verdicts():
    cur = Cur(100, 100, 100, [[100, 50]])
    hist = days([100 + (i % 5) for i in range(30)])
    run = lambda fc, c=cur, sp=1: analyze(hist, c, sp, 0.05, CFG, fc=fc)
    v = run({"down": 0.9, "up": 0.08, "move": -0.5, "n": 800})
    assert v["verdict"] == "vite" and v["conf"] == 3
    v = run({"down": 0.7, "up": 0.25, "move": -0.1, "n": 800})
    assert v["verdict"] == "maintenant" and v["conf"] == 2
    v = run({"down": 0.25, "up": 0.7, "move": 0.12, "n": 800})
    assert v["verdict"] == "attends" and v["target"] == 112
    assert run({"down": 0.4, "up": 0.4, "move": 0.0, "n": 800})["verdict"] in ("correct", "stable")
    assert run(None)["verdict"] == "insuffisant" and run(None)["conf"] == 0
    assert run(None, sp=98)["verdict"] == "marchand"
    assert run(None, c=None)["verdict"] == "seul"
    capped = analyze(days([100 + (i % 3) for i in range(30)], sold=10000), Cur(100, 100, 30, [[100, 10], [400, 20]]), 1, 0.05, CFG)
    assert capped["price"] <= 105                       # plafonné à 5 % au-dessus du marché


def test_model_learns_reversion_without_peeking():
    import numpy as np
    from criee.model import forecast
    rng = np.random.default_rng(3)
    n, T = 400, 45
    base = rng.uniform(5, 9, n)[:, None]
    dev = np.zeros((n, T))
    for t in range(1, T):                               # écarts qui se résorbent
        dev[:, t] = 0.5 * dev[:, t - 1] + rng.normal(0, 0.15, n)
    dev[0, -1], dev[1, -1] = 0.6, -0.6
    P, Q = np.exp(base + dev), np.full((n, T), 200.0)
    fc, report = forecast(P, Q, np.zeros(n, bool))
    assert fc[0]["down"] > 0.85 and fc[0]["move"] < -0.15
    assert fc[1]["up"] > 0.85 and fc[1]["move"] > 0.15
    assert report and all(r["n"] >= 40 for r in report)
    # marché purement aléatoire : le bilan ne doit rien prétendre savoir
    P = np.exp(base + np.cumsum(rng.normal(0, 0.1, (n, T)), 1))
    _, report = forecast(P, Q, np.zeros(n, bool))
    assert all(max(r["down"], r["up"]) < 0.68 for r in report if r["n"] > 300)


def test_patch_effect():
    from criee.site import patch_effect
    prices = {f"2026-12-{d:02d}": (100 if d < 11 else 60) for d in range(1, 20)}
    assert abs(patch_effect(prices, "2026-12-11", "2026-12-19") + 0.4) < 1e-9
    assert patch_effect(prices, "2026-12-19", "2026-12-19") is None


def test_store_rollup_and_purge(tmp_path):
    from criee.market import summarize as summ
    st = Store(tmp_path)
    base = 1_764_547_200  # 2025-12-01 00:00 UTC
    for h in range(24 * 20):
        ts = base + h * 3600
        st.write_hourly(111, ts, summ([Lot(1, 7, 5, 100 + h % 24, 4, True)]), {7: (2.0, 1)})
    today = "2025-12-21"
    rolled = st.rollup(111, today, hourly_keep_days=14, daily_keep_days=400)
    assert len(rolled) == 20
    daily = st.read_daily(111)
    assert len(daily) == 20 and float(daily[0]["sold"]) == 48.0
    assert st.hourly_days(111)[0] >= "2025-12-07"
    assert st.rollup(111, today, 14, 400) == []         # rien à refaire


def test_two_snapshots_same_hour_are_kept(tmp_path):
    st = Store(tmp_path)
    ts = 1_764_547_200
    one = summarize([Lot(1, 7, 5, 100, 4, True)])
    st.write_hourly(111, ts + 60, one, {7: (3, 0)})
    st.write_hourly(111, ts + 59 * 60, one, {7: (4, 0)})
    snaps = st.read_hourly_day(111, "2025-12-01")
    assert [t - ts for t, _ in snaps] == [60, 3540]
    assert sum(float(r["sold"]) for _, rs in snaps for r in rs) == 7


def test_relisted_commodity_is_mostly_not_a_sale():
    prev = [Lot(1, 5, 20, 50, 4, True), Lot(2, 5, 20, 60, 4, True)]
    cur = [Lot(9, 5, 20, 45, 4, True), Lot(2, 5, 20, 60, 4, True)]
    assert estimate(prev, cur)[5][0] == 6               # 20 x 0,3 au lieu de 17


def test_calendar_gaps():
    from criee.site import fill_calendar
    s = [{"date": "2026-11-01", "mkt": 10, "sold": 2}, {"date": "2026-11-04", "mkt": 12, "sold": 1}]
    out = fill_calendar(s, {"2026-11-01", "2026-11-02", "2026-11-04", "2026-11-05"}, "2026-11-05")
    assert [d["date"][-2:] for d in out] == ["01", "02", "03", "04", "05"]
    assert [d["sold"] for d in out] == [2, 0, None, 1, 0]    # 02 : relevé sans vente ; 03 : pas de relevé


def test_old_prices_are_not_last_30_days():
    series = [{"date": "x", "min": 500, "mkt": 500, "qty": 1, "sold": 0, "n": 24, "full": True}] * 20
    series += [{"date": "x", "min": None, "mkt": None, "qty": 0, "sold": 0, "n": 0, "full": True}] * 30
    a = analyze(series, Cur(100, 100, 1, [[100, 1]]), 0, 0.05, CFG)
    assert a["med30"] is None and a["conf"] == 0 and a["sold_day"] == 0


def test_patch_notes_are_parsed_and_linked():
    from criee.patches import link_items, parse
    html = """<div><p>Intro.</p><script>var x = "December 1, 2026";</script>
    <h3><strong>December 17, 2026</strong></h3><p><strong>Professions</strong></p>
    <ul><li>Herbalism<ul><li>Herb nodes now yield twice as many herbs.</li></ul></li>
    <li>All enemies that drop mana potions now drop mana potions twice as often.</li></ul><hr>
    <p><strong>December 11, 2026</strong></p><p><strong>Alchemy</strong></p>
    <ul><li>Major Mana Potion now requires 2 Dreamfoil (was 3) and 1 Icecap (was 2).
    <ul><li><em>Developers’ notes: Black Lotus stays.</em></li></ul></li>
    <li>Greater Mageblood Elixir now requires 1 Arthas’ Tears (was 2).</li><li>Fixed a quest.</li></ul></div>"""
    e = parse(html)
    assert [x["date"][-2:] for x in e] == ["17", "17", "11", "11", "11"]
    assert e[0]["section"] == "Professions · Herbalism" and e[2]["section"] == "Alchemy"
    items = {"1": ["Major Mana Potion", 1, 0, None, "Consumable"], "2": ["Dreamfoil", 1, 0, None, "Trade Goods"],
             "3": ["Icecap", 1, 0, None, "Trade Goods"], "4": ["Mana Potion", 1, 0, None, "Consumable"],
             "5": ["Arthas' Tears", 1, 0, None, "Trade Goods"], "6": ["Fixed", 1, 0, None, "Armor"], "_missing": {}}
    out = link_items(e, items)
    assert len(out) == 4
    assert out[0]["wide"] == [2, 3, 5] and out[1]["wide"] == [1, 4]
    assert out[2]["ids"] == [1, 2, 3] and out[3]["ids"] == [5]
