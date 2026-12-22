"""Bout en bout : faux serveur Blizzard (OAuth, enchères, objets), trois passages du collecteur."""
import json
import os
import sys
import threading
from email.utils import formatdate
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from criee import collect  # noqa: E402
from criee.store import Store  # noqa: E402

STATE = {"ts": 1_766_300_400, "items": {}, "comm": {}, "calls": [], "bad_token": False}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, obj=None, headers=None):
        body = json.dumps(obj).encode() if obj is not None else b""
        self.send_response(code)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length", 0)))
        if not self.headers.get("Authorization", "").startswith("Basic "):
            return self._send(401, {})
        self._send(200, {"access_token": "tok", "expires_in": 86399})

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        STATE["calls"].append(u.path)
        if self.headers.get("Authorization") != "Bearer tok":
            return self._send(401, {})
        lm = formatdate(STATE["ts"], usegmt=True)
        if u.path.startswith("/data/wow/ruleset/2/auctions/"):
            assert q["namespace"] == ["dynamic-forever-eu"]
            if self.headers.get("If-Modified-Since") == lm:
                return self._send(304)
            parts = u.path.rstrip("/").split("/")
            if parts[-1] == "commodities":
                house = int(parts[-2])
                return self._send(200, {"auctions": STATE["comm"].get(house, [])}, {"Last-Modified": lm})
            house = int(parts[-1])
            return self._send(200, {"auctions": STATE["items"].get(house, [])}, {"Last-Modified": lm})
        if u.path.startswith("/data/wow/item/"):
            item = int(u.path.rsplit("/", 1)[1])
            if q["namespace"] == ["static-forever-eu"] and item != 999:
                return self._send(200, {"id": item, "name": f"Item {item}", "quality": {"type": "UNCOMMON"},
                                        "sell_price": 25, "item_class": {"name": "Trade Goods"}})
            return self._send(404, {})
        if u.path.startswith("/data/wow/media/item/"):
            return self._send(200, {"assets": [{"key": "icon", "value": "https://x/icons/56/inv_fabric_linen_01.jpg"}]})
        return self._send(404, {})


def test_collector_end_to_end(tmp_path, monkeypatch):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_port}"
    monkeypatch.setenv("CRIEE_API_BASE", base)
    monkeypatch.setenv("CRIEE_TOKEN_URL", base + "/token")
    monkeypatch.setenv("BLIZZARD_CLIENT_ID", "id")
    monkeypatch.setenv("BLIZZARD_CLIENT_SECRET", "secret")
    out = tmp_path / "gh_out"
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    data, site = tmp_path / "data", tmp_path / "site"

    def snap(comm_qty, gear):
        STATE["comm"] = {111: [{"id": 1, "item": {"id": 2589}, "quantity": comm_qty, "unit_price": 40, "time_left": "VERY_LONG"},
                               {"id": 2, "item": {"id": 2589}, "quantity": 20, "unit_price": 45, "time_left": "VERY_LONG"}],
                         117: [{"id": 7, "item": {"id": 999}, "quantity": 3, "unit_price": 10, "time_left": "LONG"}]}
        STATE["items"] = {111: gear, 117: []}

    snap(20, [{"id": 10, "item": {"id": 11735}, "buyout": 250000, "quantity": 1, "time_left": "VERY_LONG"}])
    assert collect.main(["--data", str(data), "--site", str(site)]) == 0
    st = Store(data)
    assert st.items()["2589"][0] == "Item 2589" and st.items()["2589"][3] == "inv_fabric_linen_01"
    assert "999" in st.items()["_missing"]
    assert (site / "data" / "index-111.json").exists() and (site / "index.html").exists()
    assert out.read_text().strip().endswith("changed=true")

    # une heure plus tard : 12 linen vendus, l'objet a disparu (VERY_LONG, au plancher)
    STATE["ts"] += 3600
    snap(8, [])
    collect.main(["--data", str(data), "--site", str(site)])
    rows = {int(r["item"]): r for _, rs in st.read_hourly_day(111, "2025-12-21") for r in rs}
    assert float(rows[2589]["sold"]) == 12 and int(rows[2589]["sold_certain"]) == 12
    assert 0.8 < float(rows[11735]["sold"]) <= 1

    # rien de neuf : 304, pas de reconstruction du site
    calls_before = len(STATE["calls"])
    collect.main(["--data", str(data), "--site", str(site)])
    assert out.read_text().strip().endswith("changed=false")
    assert len(STATE["calls"]) - calls_before == 4  # 2 HV x (objets + empilables)

    idx = json.loads((site / "data" / "index-111.json").read_text())
    row = dict(zip(idx["cols"], next(r for r in idx["rows"] if r[0] == 2589)))
    assert row["min"] == 40 and row["verdict"] == "insuffisant"
    meta = json.loads((site / "data" / "meta.json").read_text())
    assert [h["id"] for h in meta["houses"]] == [111, 117]
    srv.shutdown()
