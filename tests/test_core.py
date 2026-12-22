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
    assert s.mkt > 100          # l'appât à 1 pc ne fait pas le prix du marché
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
    assert recommended_price(book, None, 24) == 9
    assert recommended_price(book, 60, 24) == 11       # 25 moins chers <= 30 écoulés en 12 h


class Cur:
    def __init__(self, mn, mkt, qty, book):
        self.min, self.mkt, self.qty, self.book = mn, mkt, qty, book


def days(values, sold=10):
    return [{"date": f"2026-11-{i + 1:02d}", "min": v, "mkt": v, "qty": 100, "sold": sold, "n": 24, "full": True}
            for i, v in enumerate(values)]


def test_verdicts():
    high = analyze(days([100 + (i % 5) for i in range(30)]), Cur(120, 125, 100, [[120, 50]]), 10, 0.05, CFG)
    assert high["verdict"] == "maintenant" and high["conf"] == 3
    low = analyze(days([100 + (i % 7) * 3 for i in range(30)]), Cur(80, 85, 100, [[80, 50]]), 10, 0.05, CFG)
    assert low["verdict"] == "attends" and low["target"]
    vendor = analyze(days([100] * 30), Cur(100, 100, 100, [[100, 50]]), 98, 0.05, CFG)
    assert vendor["verdict"] == "marchand"
    flat = analyze(days([100 + (i % 2) for i in range(30)]), Cur(100, 100, 100, [[100, 50]]), 1, 0.05, CFG)
    assert flat["verdict"] == "stable"
    young = analyze(days([100] * 3), Cur(100, 100, 100, [[100, 50]]), 1, 0.05, CFG)
    assert young["verdict"] == "insuffisant" and young["conf"] == 0
    capped = analyze(days([100 + (i % 3) for i in range(30)], sold=10000), Cur(100, 100, 30, [[100, 10], [400, 20]]), 1, 0.05, CFG)
    assert capped["price"] <= 111                       # plafonné à 10 % au-dessus du marché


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
