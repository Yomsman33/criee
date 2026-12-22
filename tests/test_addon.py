"""L'addon, exécuté dans le mini-WoW de tests/addon avec des données produites par criee/addon.py."""
import sys
from pathlib import Path

import pytest

pytest.importorskip("lupa")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent / "addon"))

from criee import addon  # noqa: E402
from sim import Sim  # noqa: E402

TS = 1_797_944_556
ITEMS = {"1": ["Iron Bar", 1, 200], "2": ["Mageweave Cloth", 1, 60], "3": ["Black Lotus", 2, 1000], "4": ["Junk Sword", 1, 900],
         "5": ["Ironweb Spider Silk", 1, 50]}


def r(verdict, mkt=1000, price=999, fc=None, **k):
    return {"mkt": mkt, "min": mkt - 10, "qty": 300, "med7": 800, "med30": 700, "verdict": verdict, "conf": 2, "price": price,
            "target": None, "trend": -0.1, "sold_day": 12.5, "floor": 300, "fc": fc, **k}


def files(tmp_path, ts=TS, iron="vite"):
    rows = {1: addon.row(1, r(iron, fc=[.9, .08, -.3, 500]), None),
            2: addon.row(2, r("attends", target=1400, fc=[.25, .7, .4, 500]), None),
            3: addon.row(3, r("correct", mkt=100000, price=99999, fc=[.4, .4, 0, 500]), ("2026-12-17", -.36)),
            4: addon.row(4, r("marchand", mkt=800, price=1000), None)}
    series = [{"date": f"2026-12-{d:02d}", "mkt": 500 + 20 * d} for d in range(1, 22)]
    h = {111: {"name": "Alliance", "cut": .05, "ts": ts, "rows": rows, "hist": {1: addon.history(series, "2026-12-22")}},
         117: {"name": "Blackwater", "cut": .15, "ts": ts, "rows": {1: addon.row(1, r("correct", mkt=3000, price=2999, med7=2500), None)}, "hist": {}}}
    addon.write(tmp_path, h, ITEMS, "2026-12-22")
    return (tmp_path / "addon" / "data.lua").read_text(), (tmp_path / "addon" / "static.lua").read_text()


@pytest.fixture
def sim(tmp_path):
    s = Sim(*files(tmp_path), ITEMS, clock=TS + 600)
    s.run("BAGS[0] = { {1, 20}, {2, 5}, {3, 1}, {4, 1}, {1, 7, true} }")
    s.fire("BAG_UPDATE_DELAYED")
    return s


def test_tooltip(sim):
    t = sim.tooltip(1, 0, 1)
    flat = " / ".join(" ".join(l) for l in t)
    assert "Criée Vends vite" in flat and "Mets-le à 9pa 99pc" in flat and "x20 : 1po 99pa" in flat
    assert "-30 %" in flat and "9 fois sur 10" in flat and "il y a 10 min" in flat
    assert "Blackwater" in flat                                 # 2500 x 0,85 contre 999 x 0,95
    assert "vise 14pa" in " ".join(" ".join(l) for l in sim.tooltip(2))
    assert "-36 %" in str(sim.tooltip(3)) and "17 déc." in str(sim.tooltip(3))
    assert "marchand" in str(sim.tooltip(4))
    assert len(sim.tooltip(1, 0, 5)) == 1                       # objet lié : rien
    assert len(sim.tooltip(999)) == 1                           # objet inconnu : rien


def test_curve_round_trip(sim):
    c = sim.run("local c = Criee.Curve(1, 111) return { c.n, c[30], c[10], c.lo, c.hi, Criee.CurveDay(30, 30) }")
    assert c[1] == 30 and abs(c[2] - 920) < 7 and abs(c[3] - 520) < 7 and (c[4], c[5]) == (520, 920)
    assert sim.run("return Criee.CurveDay(30, 30)") == "21 déc."


def test_login_report_and_search(sim):
    sim.run("Advance(10)")
    assert any("bon moment pour vendre Iron Bar" in p for p in sim.prints())
    ids = sim.run("return Criee.Search('iron', 10)")
    assert list(ids.values()) == [1]                            # 5 n'a pas de prix, donc pas de nom publié
    assert list(sim.run("return Criee.Search('cloth', 10)").values()) == [2]
    assert list(sim.run("return Criee.Search('1', 10)").values()) == []      # on ne cherche pas dans les numéros


def test_prices_reload_while_playing(sim, tmp_path):
    new, _ = files(tmp_path, ts=TS + 3600, iron="correct")
    newer, _ = files(tmp_path, ts=TS + 7200, iron="vite")
    old = (sim.run("return Criee.ts"))
    assert old == TS
    sim.run("Advance(20)")
    for i in range(1, 21):
        sim.g.DISK[f"Criee_MAJ{i:02d}"] = new
    sim.run("Advance(40 * 60)")
    assert sim.run("return Criee.Slot()") == 0                  # prix encore frais : on ne touche à rien
    sim.run("COMBAT = true Advance(30 * 60)")
    assert sim.run("return Criee.ts") == TS                     # jamais en combat
    sim.run("COMBAT = false Advance(120)")
    assert sim.run("return Criee.ts") == TS + 3600 and sim.run("return Criee.Slot()") == 1
    assert "Prix normal" in str(sim.tooltip(1))
    # site en retard : les essais s'espacent, les emplacements ne partent pas tous
    sim.run("Advance(3 * 3600)")
    assert sim.run("return Criee.Slot()") <= 7
    for i in range(1, 21):
        sim.g.DISK[f"Criee_MAJ{i:02d}"] = newer
    sim.run("Advance(46 * 60)")
    assert sim.run("return Criee.ts") == TS + 7200
    assert any("c'est le moment de vendre : Iron Bar" in p for p in sim.prints())


def test_without_slots(sim):
    sim.run("Advance(3 * 3600)")
    assert sim.run("return Criee.autoUpdate") is False
    sim.run('SlashCmdList.CRIEE("maj")')
    assert "lance l'installeur" in sim.prints()[-1]


def test_auction_helper(sim):
    sim.run("""
        local function sell()
            local s = CreateFrame("Frame", nil, UIParent)
            s.PostButton = CreateFrame("Button", nil, s)
            s.PriceInput = { SetAmount = function(_, v) FILLED = v end }
            function s:SetItem(loc) self.loc = loc end
            function s:GetItem() return self.loc end
            return s
        end
        AuctionHouseFrame = { CommoditiesSellFrame = sell(), ItemSellFrame = sell() }
        function PUT(id) AuctionHouseFrame.CommoditiesSellFrame:SetItem({ id = id, IsValid = function() return true end }) end
        function PANEL() local k = AuctionHouseFrame.CommoditiesSellFrame.kids return k[#k] end
    """)
    sim.fire("AUCTION_HOUSE_SHOW")
    sim.run("PUT(1)")
    assert sim.run("return PANEL():IsShown()")
    click = "PANEL().button:Run('OnClick') return FILLED"
    assert sim.run(click) == 999
    sim.run("LIVE[1] = 900")                                    # quelqu'un est passé dessous
    sim.fire("COMMODITY_SEARCH_RESULTS_UPDATED", 1)
    assert sim.run(click) == 899
    sim.run("LIVE[1] = 5")                                      # appât
    sim.fire("COMMODITY_SEARCH_RESULTS_UPDATED", 1)
    assert sim.run(click) == 999
    sim.run("ZONE = 'Booty Bay' LIVE[1] = nil PUT(1)")          # HV neutre : prix du Blackwater
    assert sim.run(click) == 2999
    sim.run("PUT(999)")
    assert not sim.run("return PANEL():IsShown()")


def test_window_tabs(sim):
    sim.run('SlashCmdList.CRIEE("")')
    sim.run("""for _, k in ipairs(CrieeWindow.kids) do if k.key then k:Run("OnClick") end end""")
    sim.run('SlashCmdList.CRIEE("lotus") Advance(1)')
    sim.run("ENTRY = nil for _, k in ipairs(CrieeWindow.kids) do if k.kind == 'EditBox' then ENTRY = k end end ENTRY:SetFocus()")
    sim.run("ChatFrameUtil.InsertLink('|Hitem:1::::|h[Iron Bar]|h')")       # Maj + clic dans la recherche
    assert sim.run("return ENTRY:GetText()") == "Iron Bar"
    sim.run("Criee.ToggleList(3) Criee.Open(3)")
    assert sim.run("return CrieeDB.list[3]") is True
    deals = [dict(d) for d in sim.run("return Criee.DealRows()").values()]
    assert {(d["id"], d["kind"]) for d in deals} == {(1, "other"), (2, "wait")} or {(d["id"], d["kind"]) for d in deals} == {(2, "wait")}
    assert all(d["gain"] > 0 for d in deals)


def test_bad_format_is_reported(tmp_path):
    data, static = files(tmp_path)
    s = Sim(data.replace("format = 1", "format = 9"), static, ITEMS, clock=TS)
    s.run("Advance(10)")
    assert "réinstalle Criée" in s.prints()[0] and len(s.tooltip(1)) == 1
