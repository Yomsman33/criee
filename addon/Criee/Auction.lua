-- À l'HV : conseil et bouton « Mettre ce prix » sous le formulaire de vente de Blizzard.
-- L'addon remplit seulement la case du prix. C'est toujours toi qui cliques sur « Create Auction ».
local _, ns = ...

local panels = {}

-- Prix à mettre : le conseil, ou 1 pc sous l'enchère la moins chère du moment si elle est passée dessous
function ns.LivePrice(r, lowest)
	local price = r.price
	if not price then return end
	if lowest and lowest > 0 and lowest <= price then
		if r.mkt and lowest < 0.7 * r.mkt then return price, "appat" end      -- appât ou erreur : on ne le suit pas
		price = lowest - 1
		if r.floor and price < r.floor then return r.floor, "plancher" end
		return math.max(1, price), "direct"
	end
	return price
end

local function lowestNow(id)
	if not C_AuctionHouse.GetItemCommodityStatus or C_AuctionHouse.GetItemCommodityStatus(id) ~= Enum.ItemCommodityStatus.Commodity then return end
	if (C_AuctionHouse.GetNumCommoditySearchResults(id) or 0) == 0 then return end
	local first = C_AuctionHouse.GetCommoditySearchResultInfo(id, 1)
	if first and (first.numOwnerItems or 0) == 0 then return first.unitPrice end
end

local function refresh(p)
	local loc = p.sell:GetItem()
	local id = loc and loc:IsValid() and C_Item.GetItemID(loc)
	local r = id and ns.Get(id, ns.OpenHouse())
	p:SetShown(r ~= nil)
	if not r then return end
	local price, why = ns.LivePrice(r, lowestNow(id))
	if price and C_AuctionHouse.SupportsCopperValues and not C_AuctionHouse.SupportsCopperValues() then
		price = math.max(100, math.floor(price / 100) * 100)
	end
	p.price = price
	local move, odds = ns.Forecast(r)
	p.title:SetText(ns.Color("Criée ", "d4a94a") .. ns.VerdictText(r.verdict) .. (r.move and " (" .. ns.Pct(r.move) .. ")" or ""))
	local lines = {}
	if r.verdict == "R" then lines[1] = "Le marchand te rapporterait plus que l'HV."
	elseif r.verdict == "A" and r.target then lines[1] = "Mieux vaut attendre : vise " .. ns.Money(r.target, true) .. "." end
	if move then lines[#lines + 1] = "Prévision : " .. move .. ". Dans des cas semblables, le prix " .. odds .. "." end
	if why == "direct" then lines[#lines + 1] = "Prix ajusté à l'enchère la moins chère du moment."
	elseif why == "plancher" then lines[#lines + 1] = "Plus bas que ça, le marchand paie mieux."
	elseif why == "appat" then lines[#lines + 1] = "Une enchère anormalement basse est ignorée." end
	lines[#lines + 1] = (ns.Status()) .. "."
	p.lines = lines
	p.button:SetShown(price ~= nil)
	if price then
		p.button:SetText("Mettre " .. ns.Money(price))
		p.button:SetWidth(math.max(150, p.button:GetTextWidth() + 24))
	end
end

local function attach(sell)
	if not sell or not sell.PriceInput or not sell.PostButton or not sell.GetItem then return end
	local p = CreateFrame("Frame", nil, sell)
	p.ignoreInLayout = true
	p.sell = sell
	p:SetSize(320, 42)
	p:SetPoint("TOP", sell.PostButton, "BOTTOM", 0, -6)
	p:SetFrameLevel(sell.PostButton:GetFrameLevel())
	p.title = p:CreateFontString(nil, "OVERLAY", "GameFontNormalSmall")
	p.title:SetPoint("TOP", 0, -1)
	p.button = CreateFrame("Button", nil, p, "UIPanelButtonTemplate")
	p.button:SetSize(150, 22)
	p.button:SetPoint("TOP", p.title, "BOTTOM", 0, -3)
	p.button:SetScript("OnClick", function() if p.price then sell.PriceInput:SetAmount(p.price) end end)
	p.button:SetScript("OnEnter", function(self)
		GameTooltip:SetOwner(self, "ANCHOR_RIGHT")
		GameTooltip:AddLine("Remplir le prix conseillé par Criée", 0.83, 0.66, 0.29)
		for _, l in ipairs(p.lines or {}) do GameTooltip:AddLine(l, 1, 1, 1, true) end
		GameTooltip:Show()
	end)
	p.button:SetScript("OnLeave", function() GameTooltip:Hide() end)
	p:Hide()
	hooksecurefunc(sell, "SetItem", function() refresh(p) end)
	sell:HookScript("OnShow", function() refresh(p) end)
	panels[#panels + 1] = p
end

function ns.RefreshAuction()
	for _, p in ipairs(panels) do
		if p.sell:IsVisible() then refresh(p) end
	end
end

local f = CreateFrame("Frame")
f:RegisterEvent("AUCTION_HOUSE_SHOW")
f:RegisterEvent("COMMODITY_SEARCH_RESULTS_UPDATED")
f:SetScript("OnEvent", function(_, event)
	if event == "AUCTION_HOUSE_SHOW" then
		if #panels == 0 and AuctionHouseFrame then
			attach(AuctionHouseFrame.CommoditiesSellFrame)
			attach(AuctionHouseFrame.ItemSellFrame)
		end
		ns.TryUpdate()      -- au comptoir, autant avoir les prix les plus récents
	end
	ns.RefreshAuction()
end)
