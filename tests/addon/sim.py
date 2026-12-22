"""Exécute l'addon dans le mini-WoW. `Sim(data, static)` ; `render(sim, png)` dessine les fenêtres visibles."""
from __future__ import annotations

import re
from pathlib import Path

from lupa import lua51

HERE = Path(__file__).resolve().parent
ADDON = HERE.parent.parent / "addon" / "Criee"


class Sim:
    def __init__(self, data: str, static: str, items: dict | None = None, clock: int | None = None):
        self.lua = lua51.LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute((HERE / "wow.lua").read_text(encoding="utf-8"))
        self.g = self.lua.globals()
        if clock:
            self.g.CLOCK = clock
        for k, v in (items or {}).items():
            if k != "_missing":
                self.g.ITEM_INFO[int(k)] = self.lua.table_from([v[0], v[1], v[2]])
        ns = self.lua.table()
        run = self.lua.eval("function(src, name, ns) local f, e = loadstring(src, '@' .. name) if not f then error(e) end f('Criee', ns) end")
        for line in (ADDON / "Criee.toc").read_text(encoding="utf-8").splitlines():
            if line.endswith(".lua"):
                src = {"Data.lua": data, "Static.lua": static}.get(line) or (ADDON / line).read_text(encoding="utf-8")
                run(src, line, ns)
        self.ns = ns
        self.fire("ADDON_LOADED", "Criee")
        self.fire("PLAYER_ENTERING_WORLD")

    def fire(self, *a):
        self.g.Fire(*a)

    def run(self, code):
        return self.lua.execute(code)

    def prints(self):
        return [plain(p) for p in self.g.PRINTS.values()]

    def tooltip(self, item, bag=None, slot=None):
        self.g.BAG, self.g.SLOT = bag, slot
        self.run(f"GameTooltip:SetOwner(BAG and {{ GetBagID = function() return BAG end, GetID = function() return SLOT end }} or UIParent) "
                 f"GameTooltip.shown = true GameTooltip:SetItemByID({item})")
        return [tuple(plain(x) for x in l.values() if x) for l in self.g.GameTooltip.lines.values()]


def plain(s):
    return re.sub(r"\|c[0-9a-fA-F]{8}|\|r", "", str(s))


# ---------------------------------------------------------------- dessin
FX = {"LEFT": 0, "RIGHT": 1, "CENTER": .5, "TOP": .5, "BOTTOM": .5}
FY = {"TOP": 0, "BOTTOM": 1, "CENTER": .5, "LEFT": .5, "RIGHT": .5}


def frac(p):
    x = 0 if "LEFT" in p else 1 if "RIGHT" in p else .5
    y = 0 if "TOP" in p else 1 if "BOTTOM" in p else .5
    return x, y


SIZES = {"GameFontNormalLarge": 16, "GameFontHighlightLarge": 16, "GameFontNormal": 12, "GameFontHighlight": 12, "GameFontDisable": 12}
COLORS = {"Normal": (255, 209, 0), "Highlight": (255, 255, 255), "Disable": (128, 128, 128)}


def render(sim, png, scale=1.6):
    from PIL import Image, ImageDraw, ImageFont
    U = sim.g.UIParent
    img = Image.new("RGB", (int(U.w * scale), int(U.h * scale)), (52, 66, 58))
    dr = ImageDraw.Draw(img, "RGBA")
    face = "/usr/share/fonts/truetype/dejavu/DejaVuSansCondensed.ttf"
    fonts, memo = {}, {}

    def font(name):
        s = SIZES.get(name, 10)
        return fonts.setdefault(s, ImageFont.truetype(face, int(s * scale)))

    def text_size(o):
        lines, f = wrap(o), font(o.font)
        return max([f.getlength(plain(l)) for l in lines] or [0]) / scale, len(lines) * (SIZES.get(o.font, 10) * 1.2 + (o.spacing or 0))

    def wrap(o):
        f, out = font(o.font), []
        wmax = (o.w or 0) * scale
        for l in (o.str or "").split("\n"):
            if not o.wrap or not wmax:
                out.append(l)
                continue
            cur = ""
            for word in l.split(" "):
                t = (cur + " " + word) if cur else word
                if f.getlength(plain(t)) > wmax and cur:
                    out.append(cur)
                    cur = word
                else:
                    cur = t
            out.append(cur)
        return out if (o.str or "") else []

    def rect(o):
        key = o.seq
        if key == U.seq:
            return 0, 0, U.w, U.h
        if key in memo:
            return memo[key]
        w, h = o.w or 0, o.h or 0
        if o.kind == "Font":
            tw, th = text_size(o)
            w, h = w or tw, h or th
        xs, ys = {}, {}
        for p in o.points.values():
            rx, ry, rw, rh = rect(p[2]) if p[2] else (0, 0, U.w, U.h)
            fx, fy = frac(p[3])
            px, py = rx + fx * rw + p[4], ry + fy * rh - p[5]
            sx, sy = frac(p[1])
            if not (p[1] in ("TOP", "BOTTOM") and len(xs)):
                xs[sx] = px
            if not (p[1] in ("LEFT", "RIGHT") and len(ys)):
                ys[sy] = py
        if 0 in xs and 1 in xs:
            x, w = xs[0], xs[1] - xs[0]
        else:
            k, v = next(iter(xs.items()), (0, 0))
            x = v - k * w
        if 0 in ys and 1 in ys:
            y, h = ys[0], ys[1] - ys[0]
        else:
            k, v = next(iter(ys.items()), (0, 0))
            y = v - k * h
        memo[key] = (x, y, w, h)
        return memo[key]

    S = scale
    tip = sim.g.GameTooltip         # l'infobulle est dessinée à part, à une place fixe
    memo[tip.seq] = (30, 130, 214, 15 * len(tip.lines) + 16)
    order = {"BACKGROUND": 0, "BORDER": 1, "ARTWORK": 2, "OVERLAY": 3}
    overflow = []

    def draw(o):
        if not o.shown or o.layer == "HIGHLIGHT":
            return
        if o.kind == "Line" and o["from"]:
            def pt(q):
                rx, ry, rw, rh = rect(q[2])
                return (rx + q[3]) * S, (ry + rh - q[4]) * S
            c = tuple(int(v * 255) for v in o.color.values())
            dr.line([pt(o["from"]), pt(o["to"])], fill=c, width=max(1, int((o.thick or 1) * S)))
            return
        x, y, w, h = rect(o)
        if o.kind == "Texture":
            c = tuple(int(v * 255) for v in o.color.values()) if o.color else (120, 100, 70, 255) if o.tex else None
            if c and w > 0 and h > 0:
                dr.rectangle([x * S, y * S, (x + w) * S - 1, (y + h) * S - 1], fill=c)
        elif o.kind == "Font" and o.str:
            f, lh = font(o.font), SIZES.get(o.font, 10) * 1.2 + (o.spacing or 0)
            base = next((v for k, v in COLORS.items() if k in (o.font or "")), (255, 255, 255))
            if o.tcolor:
                base = tuple(int(v * 255) for v in o.tcolor.values())
            tw, _ = text_size(o)
            if w and tw > w + 1:
                overflow.append((plain(o.str)[:60], round(tw), round(w)))
            for i, l in enumerate(wrap(o)):
                lw = f.getlength(plain(l)) / S
                cx = x + (w - lw if o.just == "RIGHT" else (w - lw) / 2 if o.just == "CENTER" else 0)
                col = base
                for tok in re.split(r"(\|c[0-9a-fA-F]{8}|\|r)", l):
                    if tok == "|r":
                        col = base
                    elif tok.startswith("|c") and len(tok) == 10:
                        col = tuple(int(tok[j:j + 2], 16) for j in (4, 6, 8))
                    elif tok:
                        dr.text((cx * S, (y + i * lh) * S), tok, fill=col, font=f)
                        cx += f.getlength(tok) / S
        elif o.template in ("UICheckButtonTemplate", "InputBoxTemplate", "UIPanelButtonTemplate", "UIPanelCloseButton"):
            dr.rectangle([x * S, y * S, (x + (w or 24)) * S, (y + (h or 24)) * S], outline=(150, 120, 70), fill=(60, 20, 15) if "Panel" in o.template else (20, 18, 14))
            if o.checked:
                dr.line([(x + 6) * S, (y + h / 2) * S, (x + w / 2) * S, (y + h - 7) * S, (x + w - 5) * S, (y + 6) * S], fill=(255, 209, 0), width=3)
            if o.template == "InputBoxTemplate" and o.str:
                dr.text(((x + 5) * S, (y + 4) * S), o.str, fill=(255, 255, 255), font=font("GameFontHighlight"))
        kids = list(o.kids.values())
        for k in sorted((k for k in kids if k.kind in ("Texture", "Line", "Font")), key=lambda k: (order.get(k.layer, 2), k.seq)):
            draw(k)
        for k in sorted((k for k in kids if k.kind not in ("Texture", "Line", "Font")), key=lambda k: (k.level, k.seq)):
            draw(k)

    for k in U.kids.values():
        if k.seq not in (sim.g.GameTooltip.seq, sim.g.ItemRefTooltip.seq):
            draw(k)
    # infobulle
    if tip.shown and len(tip.lines):
        f = font("GameFontHighlight")
        lines = [tuple(l.values()) for l in tip.lines.values()]
        width = max(sum(f.getlength(plain(x)) for x in l if x) + 30 for l in lines)
        x0, y0 = 30 * S, 130 * S
        dr.rectangle([x0, y0, x0 + width + 20, y0 + len(lines) * 15 * S + 16], fill=(12, 12, 24, 235), outline=(140, 140, 150))
        for i, l in enumerate(lines):
            yy = y0 + 8 + i * 15 * S
            dr.text((x0 + 10, yy), plain(l[0]), fill=(255, 255, 255), font=f)
            if len(l) > 1 and l[1]:
                dr.text((x0 + 10 + width - f.getlength(plain(l[1])), yy), plain(l[1]), fill=(230, 220, 190), font=f)
    img.save(png)
    return overflow
