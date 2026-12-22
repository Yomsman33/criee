-- Prix et conseil au survol d'un objet.
local _, ns = ...

local GRAY = { 0.62, 0.58, 0.5 }

-- Phrase de prévision, commune à l'infobulle et à la fenêtre
function ns.Forecast(r)
	if not r.move then return end
	local down = (r.down or 0) >= (r.up or 0)
	return ("%s d'ici 2 à 6 jours"):format(ns.Pct(r.move)), ("%s %d fois sur 10"):format(down and "a baissé" or "a monté",
		math.max(1, math.min(9, math.floor((down and r.down or r.up) / 10 + 0.5))))
end

-- Prix de mise en vente conseillé, en clair
function ns.Advice(r)
	if r.verdict == "R" then return "Vends-le au marchand" end
	if r.verdict == "A" and r.target then return "Attends, vise " .. ns.Money(r.target, true) end
	if r.price then return "Mets-le à " .. ns.Money(r.price) end
	return ns.VERDICT[r.verdict].text
end

function ns.AddToTooltip(tip, r, count)
	local v = ns.VERDICT[r.verdict] or ns.VERDICT.I
	tip:AddLine(" ")
	tip:AddDoubleLine(ns.Color("Criée ", "d4a94a") .. ns.Color(v.text, v.color), ns.Age(ns.ts), 1, 1, 1, GRAY[1], GRAY[2], GRAY[3])
	tip:AddDoubleLine(ns.Advice(r), count > 1 and r.verdict ~= "R" and r.price
		and ("x%d : %s"):format(count, ns.Money(r.price * count, true)) or "", 1, 1, 1, GRAY[1], GRAY[2], GRAY[3])
	if r.verdict == "A" and r.price then
		tip:AddDoubleLine("Pour vendre tout de suite", ns.Money(r.price), GRAY[1], GRAY[2], GRAY[3], 1, 1, 1)
	end
	if r.mkt then
		tip:AddDoubleLine("Prix du marché", ns.Money(r.mkt), GRAY[1], GRAY[2], GRAY[3], 1, 1, 1)
	end
	if r.med7 then
		local diff = r.mkt and math.floor((r.mkt / r.med7 - 1) * 100 + 0.5)
		tip:AddDoubleLine("Médiane sur 7 jours", ns.Money(r.med7) .. (diff and " (" .. ns.Pct(diff) .. ")" or ""), GRAY[1], GRAY[2], GRAY[3], 1, 1, 1)
	end
	local move, odds = ns.Forecast(r)
	if move and r.verdict ~= "R" and r.verdict ~= "S" and r.verdict ~= "C" then
		tip:AddDoubleLine("Prévision", move, GRAY[1], GRAY[2], GRAY[3], 1, 1, 1)
		tip:AddDoubleLine("Dans des cas semblables", odds, GRAY[1], GRAY[2], GRAY[3], GRAY[1], GRAY[2], GRAY[3])
	end
	if r.patch then
		tip:AddDoubleLine("Patch du " .. ns.Day(r.patchDay), ns.Pct(r.patch), 0.94, 0.76, 0.48, 1, 1, 1)
	end
	if CrieeDB.other then
		local b, gain, net = ns.BetterElsewhere(r)
		if b then
			tip:AddDoubleLine(ns.houses[b.house].name .. ", net de commission", ns.Money(net, true) .. " (" .. ns.Pct(gain) .. ")", 0.7, 0.6, 0.9, 1, 1, 1)
		end
	end
end

-- ---------------------------------------------------------------- courbe collée à l'infobulle
local panel
local function hideChart()
	if panel then panel:Hide() end
end

local function showChart(tip, r)
	if not panel then
		panel = CreateFrame("Frame", nil, UIParent)
		panel:SetFrameStrata("TOOLTIP")
		panel:SetSize(214, 76)
		local bg = panel:CreateTexture(nil, "BACKGROUND")
		bg:SetAllPoints()
		bg:SetColorTexture(0.07, 0.06, 0.045, 0.95)
		panel.title = panel:CreateFontString(nil, "OVERLAY", "GameFontNormalSmall")
		panel.title:SetPoint("TOPLEFT", 7, -5)
		panel.range = panel:CreateFontString(nil, "OVERLAY", "GameFontHighlightSmall")
		panel.range:SetPoint("TOPRIGHT", -7, -5)
		panel.chart = ns.CreateChart(panel, 198, 48)
		panel.chart:SetPoint("BOTTOMLEFT", 8, 5)
	end
	if not panel.chart:Draw(r) then return hideChart() end
	panel.title:SetText("30 jours")
	panel.range:SetText(ns.Money(panel.chart.lo, true) .. " à " .. ns.Money(panel.chart.hi, true))
	panel:SetScale(tip:GetEffectiveScale() / UIParent:GetEffectiveScale())
	panel:ClearAllPoints()
	local top = tip:GetTop()
	if top and top * tip:GetEffectiveScale() + 90 * tip:GetEffectiveScale() < UIParent:GetHeight() * UIParent:GetEffectiveScale() then
		panel:SetPoint("BOTTOMLEFT", tip, "TOPLEFT", 0, 2)
	else
		panel:SetPoint("TOPLEFT", tip, "BOTTOMLEFT", 0, -2)
	end
	panel:Show()
end

-- Nombre d'exemplaires dans la case de sac survolée, et si l'objet est lié
local function slotInfo(tip)
	local owner = tip.GetOwner and tip:GetOwner()
	if not owner or type(owner.GetBagID) ~= "function" or type(owner.GetID) ~= "function" then return 1, false end
	local ok, info = pcall(function() return C_Container.GetContainerItemInfo(owner:GetBagID(), owner:GetID()) end)
	if not ok or not info then return 1, false end
	return info.stackCount or 1, info.isBound
end

local current
local function onItem(tip, data)
	if tip ~= GameTooltip and tip ~= ItemRefTooltip then return end
	if not ns.ready or not CrieeDB.tooltip or not data then return end
	local id = data.id
	if issecretvalue and issecretvalue(id) then return end
	local r = id and ns.Get(id)
	if not r then return end
	local count, bound = slotInfo(tip)
	if bound then return end
	ns.AddToTooltip(tip, r, count)
	if tip == GameTooltip then
		current = r
		if CrieeDB.chart == "always" or (CrieeDB.chart == "shift" and IsShiftKeyDown()) then
			C_Timer.After(0, function() if current == r and GameTooltip:IsShown() then showChart(GameTooltip, r) end end)
		else
			hideChart()
		end
	end
end

if TooltipDataProcessor and Enum.TooltipDataType then
	TooltipDataProcessor.AddTooltipPostCall(Enum.TooltipDataType.Item, onItem)
end
GameTooltip:HookScript("OnHide", function() current = nil hideChart() end)
if GameTooltip:HasScript("OnTooltipCleared") then
	GameTooltip:HookScript("OnTooltipCleared", function() current = nil hideChart() end)
end

-- Maj enfoncée ou relâchée pendant le survol
local keys = CreateFrame("Frame")
keys:RegisterEvent("MODIFIER_STATE_CHANGED")
keys:SetScript("OnEvent", function(_, _, key, down)
	if not ns.ready or CrieeDB.chart ~= "shift" or not current or (key ~= "LSHIFT" and key ~= "RSHIFT") then return end
	if down == 1 and GameTooltip:IsShown() then showChart(GameTooltip, current) else hideChart() end
end)
