-- Petit graphique des 30 derniers jours, utilisé dans l'infobulle et dans la fenêtre.
local _, ns = ...

local GOLD, DIM, BLUE = { 0.83, 0.66, 0.29 }, { 0.42, 0.35, 0.24 }, { 0.44, 0.66, 0.94 }

function ns.CreateChart(parent, w, h, hover)
	local c = CreateFrame("Frame", nil, parent)
	c:SetSize(w, h)
	c.w, c.h, c.bars, c.lines = w, h, {}, {}
	c.median = c:CreateLine(nil, "ARTWORK")
	c.median:SetThickness(1)
	c.median:SetColorTexture(BLUE[1], BLUE[2], BLUE[3], 0.8)
	c.dot = c:CreateTexture(nil, "OVERLAY")
	c.dot:SetSize(5, 5)
	c.dot:SetColorTexture(1, 1, 1, 1)
	if hover then
		c:EnableMouse(true)
		c.cursor = c:CreateTexture(nil, "OVERLAY")
		c.cursor:SetSize(1, h)
		c.cursor:SetColorTexture(1, 1, 1, 0.35)
		c.cursor:Hide()
		local function update(self)
			local x = GetCursorPosition() / self:GetEffectiveScale() - (self:GetLeft() or 0)
			local i = math.max(1, math.min(self.n, math.floor(x / self.step + 0.5) + 1))
			if i == self.at then return end
			self.at = i
			self.cursor:ClearAllPoints()
			self.cursor:SetPoint("BOTTOM", self, "BOTTOMLEFT", (i - 1) * self.step, 0)
			self.cursor:Show()
			GameTooltip:SetOwner(self, "ANCHOR_CURSOR_RIGHT")
			GameTooltip:AddLine(i == self.n and "Maintenant" or ns.CurveDay(i, self.n - 1), 0.83, 0.66, 0.29)
			GameTooltip:AddLine(self.values[i] and ns.Money(self.values[i]) or "Pas en vente", 1, 1, 1)
			GameTooltip:Show()
		end
		c:SetScript("OnEnter", function(self) self.at = nil if self.n then self:SetScript("OnUpdate", update) end end)
		c:SetScript("OnLeave", function(self) self:SetScript("OnUpdate", nil) self.cursor:Hide() GameTooltip:Hide() end)
	end
	c.Draw = ns.DrawChart
	return c
end

-- Renvoie false s'il n'y a rien à dessiner
function ns.DrawChart(c, r)
	local curve = r and ns.Curve(r.id, r.house)
	for _, b in ipairs(c.bars) do b:Hide() end
	for _, l in ipairs(c.lines) do l:Hide() end
	c.median:Hide()
	c.dot:Hide()
	c.n = nil
	if not curve then return false end
	local v, n = {}, curve.n + 1
	local lo, hi = curve.lo, curve.hi
	for i = 1, curve.n do v[i] = curve[i] end
	if r.mkt then
		v[n] = r.mkt
		lo, hi = math.min(lo, r.mkt), math.max(hi, r.mkt)
	end
	-- un pic isolé écraserait tout le reste : on coupe à 3 fois la médiane du mois
	if r.med30 and hi > 3 * r.med30 then hi = 3 * r.med30 end
	local span = hi > lo and hi - lo or 1
	local function y(x) return 2 + (math.min(x, hi) - lo) / span * (c.h - 6) end
	local step = c.w / (n - 1)
	c.n, c.step, c.values, c.lo, c.hi = n, step, v, lo, hi
	local k, px, py = 0, nil, nil
	for i = 1, n do
		local x = (i - 1) * step
		if v[i] then
			local yy = y(v[i])
			local b = c.bars[i]
			if not b then
				b = c:CreateTexture(nil, "BACKGROUND")
				c.bars[i] = b
			end
			b:ClearAllPoints()
			b:SetPoint("BOTTOM", c, "BOTTOMLEFT", x, 0)
			b:SetSize(math.max(1, step - 1), math.max(1, yy))
			b:SetColorTexture(DIM[1], DIM[2], DIM[3], 0.45)
			b:Show()
			if px then
				k = k + 1
				local l = c.lines[k]
				if not l then
					l = c:CreateLine(nil, "ARTWORK")
					l:SetThickness(2)
					l:SetColorTexture(GOLD[1], GOLD[2], GOLD[3], 1)
					c.lines[k] = l
				end
				l:SetStartPoint("BOTTOMLEFT", c, px, py)
				l:SetEndPoint("BOTTOMLEFT", c, x, yy)
				l:Show()
			end
			px, py = x, yy
		end
	end
	if r.med7 and r.med7 >= lo and r.med7 <= hi then
		c.median:SetStartPoint("BOTTOMLEFT", c, 0, y(r.med7))
		c.median:SetEndPoint("BOTTOMLEFT", c, c.w, y(r.med7))
		c.median:Show()
	end
	if v[n] then
		c.dot:ClearAllPoints()
		c.dot:SetPoint("CENTER", c, "BOTTOMLEFT", c.w, y(v[n]))
		c.dot:Show()
	end
	return true
end
