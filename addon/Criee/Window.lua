-- Fenêtre de Criée : liste à gauche, fiche de l'objet à droite.
local _, ns = ...

local W, H, LIST_W, ROW_H, ROWS = 930, 560, 590, 24, 18
local GOLD = { 0.83, 0.66, 0.29 }
local win, rowFrames, scroll, detail, tabs, search, footer, hint, headers, allBox, options, houseBtn, empty
local tab, selected, rows = "bags", nil, {}

local TABS = {
	{ key = "bags", text = "Mes sacs" }, { key = "list", text = "Ma liste" }, { key = "search", text = "Recherche" },
	{ key = "deals", text = "Affaires" }, { key = "options", text = "Réglages" },
}
local HINTS = {
	bags = "Tes objets non liés, sacs et banque (ouvre ta banque une fois pour la compter). Valeur nette de commission.",
	list = "Tes objets suivis : clic droit sur un objet dans n'importe quelle liste pour l'ajouter ou l'enlever.",
	search = "Tape au moins 2 lettres du nom, ou fais Maj + clic sur un objet.",
	deals = "Acheter bas, revendre plus haut, net de commission. Ce sont des paris : commence petit et vérifie le prix en jeu.",
}
local HEAD = {
	bags = { "Quantité", "Conseil", "Prix conseillé", "Valeur" },
	list = { "Possédés", "Conseil", "Prix conseillé", "Valeur" },
	search = { "En vente", "Conseil", "Prix conseillé", "Net / unité" },
	deals = { "Marge", "Où revendre", "Acheter à", "Gain / unité" },
}

local function text(parent, font, justify)
	local s = parent:CreateFontString(nil, "OVERLAY", font or "GameFontHighlightSmall")
	s:SetJustifyH(justify or "LEFT")
	s:SetWordWrap(false)
	return s
end

local function fill(frame, r, g, b, a, layer)
	local t = frame:CreateTexture(nil, layer or "BACKGROUND")
	t:SetAllPoints()
	t:SetColorTexture(r, g, b, a)
	return t
end

local function border(frame)
	for _, p in ipairs({ { "TOPLEFT", "TOPRIGHT", true }, { "BOTTOMLEFT", "BOTTOMRIGHT", true }, { "TOPLEFT", "BOTTOMLEFT" }, { "TOPRIGHT", "BOTTOMRIGHT" } }) do
		local t = frame:CreateTexture(nil, "BORDER")
		t:SetColorTexture(0.32, 0.26, 0.16, 1)
		t:SetPoint(p[1])
		t:SetPoint(p[2])
		if p[3] then t:SetHeight(1) else t:SetWidth(1) end
	end
end

local function button(parent, label, width, onClick)
	local b = CreateFrame("Button", nil, parent)
	b:SetSize(width, 24)
	b.bg = fill(b, 0.17, 0.14, 0.1, 1)
	border(b)
	local hl = b:CreateTexture(nil, "HIGHLIGHT")
	hl:SetAllPoints()
	hl:SetColorTexture(1, 0.85, 0.5, 0.1)
	b.text = text(b, "GameFontNormalSmall", "CENTER")
	b.text:SetPoint("CENTER")
	b.text:SetText(label)
	b:SetScript("OnClick", onClick)
	return b
end

local function nameOf(id)
	local quality = select(3, C_Item.GetItemInfo(id))
	local c = quality and ITEM_QUALITY_COLORS and ITEM_QUALITY_COLORS[quality]
	return (c and c.hex or "|cffffffff") .. ns.Name(id) .. "|r"
end

local function iconOf(id) return C_Item.GetItemIconByID and C_Item.GetItemIconByID(id) or 134400 end

function ns.ToggleList(id)
	CrieeDB.list[id] = not CrieeDB.list[id] or nil
	ns.Print(ns.Name(id) .. (CrieeDB.list[id] and " ajouté à ta liste." or " enlevé de ta liste."))
	ns.Refresh()
end

-- ---------------------------------------------------------------- fiche
local FACTS = {
	{ "Plus bas maintenant", function(r) return ns.Money(r.qty > 0 and r.min or nil) end },
	{ "Prix du marché", function(r) return ns.Money(r.mkt) end },
	{ "Médiane 7 jours", function(r) return ns.Money(r.med7) end },
	{ "Médiane 30 jours", function(r) return ns.Money(r.med30) end },
	{ "En vente", function(r) return tostring(r.qty) end },
	{ "Ventes estimées / jour", function(r) return r.sold and (tostring(r.sold):gsub("%.", ",")) or "-" end },
	{ "Tendance 3 jours", function(r) return ns.Pct(r.trend) end },
}

local function drawDetail()
	local id = selected
	local r = id and ns.Get(id)
	detail.content:SetShown(r ~= nil)
	detail.none:SetShown(r == nil)
	if not r then
		detail.none:SetText(id and "Aucun prix connu pour cet objet à cet HV." or "Choisis un objet dans la liste.")
		return
	end
	detail.id = id
	detail.icon:SetTexture(iconOf(id))
	detail.name:SetText(nameOf(id))
	detail.star.text:SetText(CrieeDB.list[id] and "Ne plus suivre" or "Suivre")
	detail.verdict:SetText(ns.VerdictText(r.verdict))
	detail.advice:SetText(ns.Advice(r))
	local why = {}
	local move, odds = ns.Forecast(r)
	if r.verdict == "R" then
		why[1] = "Une fois la commission et le dépôt payés, l'HV te rapporterait moins que le marchand. Vérifie qu'il accepte l'objet avant d'en acheter."
	elseif move then
		why[1] = "Prévision : " .. move .. "."
		why[2] = "Dans des situations semblables, le prix " .. odds .. "."
	elseif r.verdict == "I" then
		why[1] = "Trop peu d'exemplaires en vente, ou objet trop récent, pour prévoir le prix."
	end
	if r.verdict == "A" and r.price then
		why[#why + 1] = "Pour vendre tout de suite : " .. ns.Money(r.price) .. "."
	elseif r.net and r.verdict ~= "R" then
		why[#why + 1] = "Il te reste " .. ns.Money(r.net) .. " par unité après la commission."
	end
	if r.patch then
		why[#why + 1] = ns.Color("Patch du " .. ns.Day(r.patchDay) .. " : ", "f0c27a") .. ns.Pct(r.patch)
			.. (r.patch < 0 and ns.Color(". L'ancien prix peut ne pas revenir.", "f0c27a") or "")
	end
	local b, gain, net = ns.BetterElsewhere(r)
	if b then
		why[#why + 1] = ns.Color(ns.houses[b.house].name .. " : ", "b39ddb") .. ns.Money(net) .. " net par unité (" .. ns.Pct(gain) .. ")."
	end
	detail.why:SetText(table.concat(why, "\n"))
	for i, fact in ipairs(FACTS) do detail.facts[i]:SetText(fact[2](r)) end
	local ok = detail.chart:Draw(r)
	detail.chartTitle:SetText(ok and "30 derniers jours" or "Pas encore d'historique")
	detail.chartRange:SetText(ok and (ns.Money(detail.chart.lo, true) .. " à " .. ns.Money(detail.chart.hi, true)) or "")
end

local function buildDetail()
	detail = CreateFrame("Frame", nil, win)
	detail:SetPoint("TOPLEFT", LIST_W + 22, -74)
	detail:SetPoint("BOTTOMRIGHT", -12, 34)
	fill(detail, 0.11, 0.095, 0.07, 1)
	border(detail)
	detail.none = text(detail, "GameFontDisable", "CENTER")
	detail.none:SetPoint("CENTER")
	local c = CreateFrame("Frame", nil, detail)
	c:SetAllPoints()
	detail.content = c
	detail.icon = c:CreateTexture(nil, "ARTWORK")
	detail.icon:SetSize(36, 36)
	detail.icon:SetPoint("TOPLEFT", 12, -12)
	local over = CreateFrame("Button", nil, c)
	over:SetAllPoints(detail.icon)
	over:SetScript("OnEnter", function(self)
		GameTooltip:SetOwner(self, "ANCHOR_LEFT")
		GameTooltip:SetItemByID(detail.id)
		GameTooltip:Show()
	end)
	over:SetScript("OnLeave", function() GameTooltip:Hide() end)
	detail.name = text(c, "GameFontNormal")
	detail.name:SetPoint("TOPLEFT", detail.icon, "TOPRIGHT", 10, -1)
	detail.name:SetPoint("RIGHT", -10, 0)
	detail.star = button(c, "Suivre", 100, function() ns.ToggleList(detail.id) end)
	detail.star:SetHeight(18)
	detail.star:SetPoint("TOPLEFT", detail.name, "BOTTOMLEFT", 0, -5)
	detail.verdict = text(c, "GameFontNormalSmall")
	detail.verdict:SetPoint("TOPLEFT", detail.icon, "BOTTOMLEFT", 0, -12)
	detail.advice = text(c, "GameFontHighlightLarge")
	detail.advice:SetPoint("TOPLEFT", detail.verdict, "BOTTOMLEFT", 0, -4)
	detail.advice:SetPoint("RIGHT", -10, 0)
	detail.why = text(c, "GameFontHighlightSmall")
	detail.why:SetWordWrap(true)
	detail.why:SetSpacing(3)
	detail.why:SetPoint("TOPLEFT", detail.advice, "BOTTOMLEFT", 0, -6)
	detail.why:SetWidth(W - LIST_W - 58)
	detail.facts = {}
	for i, fact in ipairs(FACTS) do
		local y = 146 + (#FACTS - i) * 16
		local l = text(c, "GameFontDisableSmall")
		l:SetPoint("BOTTOMLEFT", 12, y)
		l:SetText(fact[1])
		local v = text(c, "GameFontHighlightSmall", "RIGHT")
		v:SetPoint("BOTTOMRIGHT", -12, y)
		detail.facts[i] = v
	end
	detail.chart = ns.CreateChart(c, W - LIST_W - 60, 92, true)
	detail.chart:SetPoint("BOTTOMLEFT", 13, 12)
	detail.chartTitle = text(c, "GameFontNormalSmall")
	detail.chartTitle:SetPoint("BOTTOMLEFT", detail.chart, "TOPLEFT", 0, 8)
	detail.chartRange = text(c, "GameFontHighlightSmall", "RIGHT")
	detail.chartRange:SetPoint("BOTTOMRIGHT", detail.chart, "TOPRIGHT", 0, 8)
end

-- ---------------------------------------------------------------- liste
local function setRow(f, row)
	f.row = row
	f:SetShown(row ~= nil)
	if not row then return end
	local r = row.r
	f.icon:SetTexture(iconOf(row.id))
	f.name:SetText(nameOf(row.id))
	f.sel:SetShown(row.id == selected)
	if tab == "deals" then
		f.c1:SetText(ns.Pct(row.roi))
		f.c2:SetText(row.kind == "wait" and ns.Color(("ici, %d %% de chances"):format(row.odds), "6fa8ef") or ns.Color(ns.houses[row.house].name, "b39ddb"))
		f.c3:SetText(ns.Money(r.mkt, true))
		f.c4:SetText(ns.Money(row.gain, true))
	else
		f.c1:SetText(row.count > 0 and tostring(row.count) or "-")
		f.c2:SetText(ns.VerdictText(r.verdict))
		f.c3:SetText(r.verdict == "R" and ns.Color("marchand", "c8814e") or ns.Money(r.verdict == "A" and r.target or r.price, true))
		f.c4:SetText(ns.Money(row.value, true))
	end
end

local function drawRows()
	FauxScrollFrame_Update(scroll, #rows, ROWS, ROW_H)
	local o = FauxScrollFrame_GetOffset(scroll)
	for i = 1, ROWS do setRow(rowFrames[i], rows[o + i]) end
end

local function buildList()
	headers = {}
	local head = CreateFrame("Frame", nil, win)
	head:SetPoint("TOPLEFT", 12, -78)
	head:SetSize(LIST_W, 16)
	local function columns(parent, font)
		local c1 = text(parent, font, "RIGHT") c1:SetPoint("RIGHT", parent, "LEFT", 256, 0) c1:SetWidth(50)
		local c2 = text(parent, font) c2:SetPoint("LEFT", 268, 0) c2:SetWidth(112)
		local c3 = text(parent, font, "RIGHT") c3:SetPoint("RIGHT", parent, "LEFT", 464, 0) c3:SetWidth(82)
		local c4 = text(parent, font, "RIGHT") c4:SetPoint("RIGHT", -26, 0) c4:SetWidth(92)
		return c1, c2, c3, c4
	end
	headers[1], headers[2], headers[3], headers[4] = columns(head, "GameFontDisableSmall")
	win.head = head

	scroll = CreateFrame("ScrollFrame", "CrieeScroll", win, "FauxScrollFrameTemplate")
	scroll:SetPoint("TOPLEFT", 12, -98)
	scroll:SetSize(LIST_W - 22, ROWS * ROW_H)
	scroll:SetScript("OnVerticalScroll", function(self, offset) FauxScrollFrame_OnVerticalScroll(self, offset, ROW_H, drawRows) end)
	rowFrames = {}
	for i = 1, ROWS do
		local f = CreateFrame("Button", nil, win)
		f:SetSize(LIST_W, ROW_H)
		f:SetPoint("TOPLEFT", 12, -98 - (i - 1) * ROW_H)
		f:SetFrameLevel(scroll:GetFrameLevel() + 2)
		f:SetHitRectInsets(0, 24, 0, 0)
		if i % 2 == 1 then
			local t = f:CreateTexture(nil, "BACKGROUND")
			t:SetPoint("TOPLEFT") t:SetPoint("BOTTOMRIGHT", -24, 0)
			t:SetColorTexture(1, 0.9, 0.7, 0.03)
		end
		f.sel = f:CreateTexture(nil, "BORDER")
		f.sel:SetPoint("TOPLEFT") f.sel:SetPoint("BOTTOMRIGHT", -24, 0)
		f.sel:SetColorTexture(GOLD[1], GOLD[2], GOLD[3], 0.18)
		local hl = f:CreateTexture(nil, "HIGHLIGHT")
		hl:SetPoint("TOPLEFT") hl:SetPoint("BOTTOMRIGHT", -24, 0)
		hl:SetColorTexture(1, 0.85, 0.5, 0.08)
		f.icon = f:CreateTexture(nil, "ARTWORK")
		f.icon:SetSize(18, 18)
		f.icon:SetPoint("LEFT", 4, 0)
		f.name = text(f)
		f.name:SetPoint("LEFT", 28, 0)
		f.name:SetWidth(176)
		f.c1, f.c2, f.c3, f.c4 = columns(f, "GameFontHighlightSmall")
		f:RegisterForClicks("LeftButtonUp", "RightButtonUp")
		f:SetScript("OnClick", function(self, btn)
			local id = self.row.id
			if btn == "RightButton" then return ns.ToggleList(id) end
			if IsModifiedClick("CHATLINK") then
				local link = select(2, C_Item.GetItemInfo(id))
				if link and ChatFrameUtil and ChatFrameUtil.InsertLink and ChatFrameUtil.InsertLink(link) then return end
			end
			selected = id
			drawRows()
			drawDetail()
		end)
		f:SetScript("OnEnter", function(self)
			GameTooltip:SetOwner(self, "ANCHOR_RIGHT", -24, 0)
			GameTooltip:SetItemByID(self.row.id)
			if tab == "deals" then
				GameTooltip:AddLine(self.row.kind == "wait" and ("Pari : le prix ne remonte pas dans %d cas sur 100."):format(100 - self.row.odds)
					or "Écart de prix entre les deux HV. Criée ne sait pas encore si cet objet se vend bien là-bas : teste avec un ou deux exemplaires.", 0.94, 0.76, 0.48, true)
			end
			GameTooltip:Show()
		end)
		f:SetScript("OnLeave", function() GameTooltip:Hide() end)
		f:EnableMouseWheel(true)
		f:SetScript("OnMouseWheel", function(_, delta)
			local bar = scroll.ScrollBar or _G.CrieeScrollScrollBar
			if bar then bar:SetValue(bar:GetValue() - delta * ROW_H * 3) end
		end)
		rowFrames[i] = f
	end
	empty = text(win, "GameFontDisable", "CENTER")
	empty:SetPoint("CENTER", win, "TOPLEFT", LIST_W / 2, -260)
end

-- ---------------------------------------------------------------- réglages
local function buildOptions()
	options = CreateFrame("Frame", nil, win)
	options:SetPoint("TOPLEFT", 12, -84)
	options:SetPoint("BOTTOMRIGHT", -12, 34)
	options.checks = {}
	local y = 0
	local function check(key, label, get, set)
		local b = CreateFrame("CheckButton", nil, options, "UICheckButtonTemplate")
		b:SetSize(26, 26)
		b:SetPoint("TOPLEFT", 4, y)
		local l = text(b, "GameFontHighlight")
		l:SetPoint("LEFT", b, "RIGHT", 6, 0)
		l:SetText(label)
		b.get = get or function() return CrieeDB[key] end
		b:SetScript("OnClick", function(self)
			local v = self:GetChecked() and true or false
			if set then set(v) else CrieeDB[key] = v end
			ns.Refresh()
		end)
		options.checks[#options.checks + 1] = b
		y = y - 30
	end
	check("tooltip", "Afficher le prix et le conseil au survol des objets")
	check("chart", "Toujours afficher la courbe des 30 jours au survol (sinon : maintenir Maj)",
		function() return CrieeDB.chart == "always" end, function(v) CrieeDB.chart = v and "always" or "shift" end)
	check("other", "Au survol, signaler quand l'autre HV rapporte au moins 20 % de plus")
	check("login", "À la connexion, dire quels objets de mes sacs sont à vendre maintenant")
	check("alerts", "En cours de partie, prévenir quand un objet de mes sacs ou de ma liste devient bon à vendre")
	options.status = text(options, "GameFontHighlight")
	options.status:SetWordWrap(true)
	options.status:SetSpacing(4)
	options.status:SetPoint("TOPLEFT", 8, y - 18)
	options.status:SetWidth(W - 60)
end

local function drawOptions()
	for _, b in ipairs(options.checks) do b:SetChecked(b.get()) end
	local lines = { ns.Color("Mise à jour des prix", "d4a94a"), (ns.Status()) .. "." }
	if ns.autoUpdate == false then
		lines[#lines + 1] = ns.Color("Mises à jour en cours de partie indisponibles : lance l'installeur de Criée, puis relance complètement le jeu.", "ff9a4d")
	else
		lines[#lines + 1] = ("Les prix se rechargent tout seuls en cours de partie, hors combat (%d emplacements sur %d utilisés, remis à zéro par /reload)."):format(ns.Slot(), ns.SLOTS)
	end
	lines[#lines + 1] = " "
	lines[#lines + 1] = "Commandes : /criee, /criee <nom ou lien d'objet>, /criee maj, /criee état"
	lines[#lines + 1] = "Site, patchs et bilan des prévisions : " .. ns.SITE
	lines[#lines + 1] = " "
	lines[#lines + 1] = ns.Color("Prix : API de Blizzard. Avant le 22/12/2026 : Data by Umbral Market (umbralmarket.com/forever). Les prévisions sont des probabilités, pas des certitudes.", "9a917d")
	options.status:SetText(table.concat(lines, "\n"))
end

-- ---------------------------------------------------------------- fenêtre
local pending
function ns.Refresh(soon)
	if not win or not win:IsShown() then return end
	if soon then        -- plusieurs événements de sacs d'affilée : un seul dessin
		if pending then return end
		pending = true
		C_Timer.After(0.3, function() pending = false ns.Refresh() end)
		return
	end
	local isOptions = tab == "options"
	for _, b in ipairs(tabs) do
		b.text:SetTextColor(b.key == tab and 1 or GOLD[1], b.key == tab and 1 or GOLD[2], b.key == tab and 1 or GOLD[3])
		b.bg:SetColorTexture(b.key == tab and 0.3 or 0.17, b.key == tab and 0.23 or 0.14, b.key == tab and 0.12 or 0.1, 1)
	end
	options:SetShown(isOptions)
	scroll:SetShown(not isOptions)
	win.head:SetShown(not isOptions)
	detail:SetShown(not isOptions)
	search:SetShown(tab == "search")
	allBox:SetShown(tab == "bags")
	local house = ns.houses[ns.House()]
	houseBtn.text:SetText("HV : " .. (house and house.name or "?"))
	local status, bad = ns.Status()
	footer:SetText(ns.Color(status, bad and "ff9a4d" or "9a917d"))
	if isOptions then
		for _, f in ipairs(rowFrames) do f:Hide() end
		empty:SetText("")
		hint:SetText("")
		drawOptions()
		return
	end
	local total
	if tab == "bags" then rows, total = ns.BagRows()
	elseif tab == "list" then rows = ns.ListRows()
	elseif tab == "deals" then rows = ns.DealRows()
	else rows = ns.SearchRows(search:GetText()) end
	for i = 1, 4 do headers[i]:SetText(HEAD[tab][i]) end
	hint:SetText(total and total > 0 and ("Total : " .. ns.Money(total, true) .. " net. " .. HINTS.bags) or HINTS[tab])
	allBox:SetChecked(CrieeDB.allChars)
	empty:SetText(#rows > 0 and "" or not ns.loaded and "Aucune donnée pour l'instant."
		or tab == "bags" and "Rien à vendre à l'HV dans tes sacs."
		or tab == "list" and "Ta liste est vide."
		or tab == "deals" and "Aucune affaire intéressante en ce moment."
		or #strtrim(search:GetText()) >= 2 and "Aucun objet trouvé." or "")
	if not selected and rows[1] then selected = rows[1].id end
	drawRows()
	drawDetail()
end

local function setTab(key)
	tab, rows = key, {}
	local bar = scroll.ScrollBar or _G.CrieeScrollScrollBar
	if bar then bar:SetValue(0) end
	if key ~= "options" then selected = nil end
	ns.Refresh()
	if key == "search" then search:SetFocus() end
end

local function build()
	win = CreateFrame("Frame", "CrieeWindow", UIParent)
	win:SetSize(W, H)
	win:SetPoint("CENTER")
	win:SetFrameStrata("HIGH")
	win:SetToplevel(true)
	win:SetClampedToScreen(true)
	win:SetMovable(true)
	win:EnableMouse(true)
	win:RegisterForDrag("LeftButton")
	win:SetScript("OnDragStart", win.StartMoving)
	win:SetScript("OnDragStop", win.StopMovingOrSizing)
	win:Hide()
	fill(win, 0.075, 0.063, 0.045, 0.97)
	border(win)
	tinsert(UISpecialFrames, "CrieeWindow")     -- Échap ferme la fenêtre

	local title = text(win, "GameFontNormalLarge")
	title:SetPoint("TOPLEFT", 14, -12)
	title:SetText("Criée")
	local close = CreateFrame("Button", nil, win, "UIPanelCloseButton")
	close:SetPoint("TOPRIGHT", 0, 0)
	houseBtn = button(win, "", 150, function()
		local other = ns.OtherHouse(ns.House())
		if other then CrieeDB.house = other ns.Refresh() end
	end)
	houseBtn:SetPoint("TOPRIGHT", -40, -8)
	houseBtn:SetScript("OnEnter", function(self)
		GameTooltip:SetOwner(self, "ANCHOR_BOTTOM")
		GameTooltip:AddLine("Changer d'hôtel des ventes", 1, 1, 1)
		GameTooltip:AddLine("Vaut aussi pour les prix au survol. Blackwater : commission de 15 %.", 0.62, 0.58, 0.5, true)
		GameTooltip:Show()
	end)
	houseBtn:SetScript("OnLeave", function() GameTooltip:Hide() end)

	tabs = {}
	local prev
	for i, t in ipairs(TABS) do
		local b = button(win, t.text, 92, function() setTab(t.key) end)
		b.key = t.key
		if prev then b:SetPoint("LEFT", prev, "RIGHT", 4, 0) else b:SetPoint("TOPLEFT", 90, -8) end
		tabs[i], prev = b, b
	end

	hint = text(win, "GameFontDisableSmall")
	hint:SetPoint("TOPLEFT", 14, -46)
	hint:SetPoint("RIGHT", -210, 0)

	search = CreateFrame("EditBox", nil, win, "InputBoxTemplate")
	search:SetSize(180, 20)
	search:SetPoint("TOPRIGHT", -14, -42)
	search:SetAutoFocus(false)
	search:SetScript("OnTextChanged", function() if tab == "search" then selected = nil ns.Refresh(true) end end)
	search:SetScript("OnEscapePressed", search.ClearFocus)
	search:SetScript("OnEnterPressed", search.ClearFocus)

	allBox = CreateFrame("CheckButton", nil, win, "UICheckButtonTemplate")
	allBox:SetSize(22, 22)
	allBox:SetPoint("TOPRIGHT", -150, -41)
	local l = text(allBox)
	l:SetPoint("LEFT", allBox, "RIGHT", 2, 0)
	l:SetText("Tous mes personnages")
	allBox:SetScript("OnClick", function(self) CrieeDB.allChars = self:GetChecked() and true or false ns.Refresh() end)

	footer = text(win, "GameFontDisableSmall")
	footer:SetPoint("BOTTOMLEFT", 14, 12)
	local credit = text(win, "GameFontDisableSmall", "RIGHT")
	credit:SetPoint("BOTTOMRIGHT", -14, 12)
	credit:SetText("API Blizzard · Data by Umbral Market · " .. ns.SITE)

	buildList()
	buildDetail()
	buildOptions()
	win:SetScript("OnShow", function() ns.Refresh() end)
end

function ns.Toggle()
	if not win then build() end
	win:SetShown(not win:IsShown())
end

-- Ouvre la fiche d'un objet, ou une recherche par nom
function ns.Open(id, query)
	if not win then build() end
	tab, rows = "search", {}
	search:SetText(id and ns.Name(id) or query or "")
	selected = id
	win:Show()
	ns.Refresh()
end

-- Maj + clic sur un objet pendant que la recherche est ouverte
if ChatFrameUtil and ChatFrameUtil.InsertLink then
	hooksecurefunc(ChatFrameUtil, "InsertLink", function(link)
		local id = win and win:IsShown() and search:IsShown() and search:HasFocus() and tonumber(tostring(link):match("item:(%d+)"))
		if id then ns.Open(id) end
	end)
end
