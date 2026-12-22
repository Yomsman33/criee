-- Mini-WoW : assez de l'API de Forever pour exécuter l'addon hors du jeu et dessiner ses fenêtres.
CLOCK = 1797950000
PRINTS, TIMERS, FRAMES, COMBAT, SHIFT = {}, {}, {}, false, false
function GetServerTime() return CLOCK end
function GetTime() return CLOCK end
time, date = os.time, os.date
function strtrim(s) return (s:gsub("^%s+", ""):gsub("%s+$", "")) end
function wipe(t) for k in pairs(t) do t[k] = nil end return t end
tinsert = table.insert
function UnitName() return "Purrinavoine" end
function GetRealmName() return "Forever" end
function UnitFactionGroup() return "Alliance" end
function InCombatLockdown() return COMBAT end
function IsShiftKeyDown() return SHIFT end
function IsModifiedClick() return false end
ZONE = "Stormwind City"
function GetMinimapZoneText() return ZONE end
function GetSubZoneText() return "" end
function GetCursorPosition() return 0, 0 end
ChatFrameUtil = { InsertLink = function() return false end }
DEFAULT_CHAT_FRAME = { AddMessage = function(_, m) PRINTS[#PRINTS + 1] = m end }
SlashCmdList, UISpecialFrames = {}, {}
ITEM_QUALITY_COLORS = { [0] = { hex = "|cff9d9d9d" }, { hex = "|cffffffff" }, { hex = "|cff1eff00" }, { hex = "|cff0070dd" }, { hex = "|cffa335ee" } }
NUM_BAG_SLOTS = 4
NUM_TOTAL_EQUIPPED_BAG_SLOTS = 5
Enum = { BagIndex = { Backpack = 0, Bag_1 = 1, CharacterBankTab_1 = 6 }, TooltipDataType = { Item = 0 }, ItemCommodityStatus = { Unknown = 0, Item = 1, Commodity = 2 } }
C_Timer = {
	After = function(d, fn) TIMERS[#TIMERS + 1] = { at = CLOCK + d, fn = fn } end,
	NewTicker = function(d, fn) TIMERS[#TIMERS + 1] = { at = CLOCK + d, fn = fn, every = d } end,
}
function Advance(dt)
	local stop = CLOCK + dt
	while true do
		local bi
		for i, t in ipairs(TIMERS) do if t.at <= stop and (not bi or t.at < TIMERS[bi].at) then bi = i end end
		if not bi then break end
		local t = TIMERS[bi]
		CLOCK = math.max(CLOCK, t.at)
		if t.every then t.at = t.at + t.every else table.remove(TIMERS, bi) end
		t.fn()
	end
	CLOCK = stop
end

-- ---------------------------------------------------------------- cadres
local M = {}
M.__index = function(_, k)
	local v = rawget(M, k)
	if v == nil and type(k) == "string" and k:match("^%u") and k ~= "GetBagID" then error("API absente du simulateur : " .. k, 2) end
	return v
end
local SEQ = 0
local function new(kind, parent, layer)
	SEQ = SEQ + 1
	local o = setmetatable({ kind = kind, parent = parent, layer = layer, points = {}, shown = true, w = 0, h = 0, scripts = {}, hooks = {}, events = {}, kids = {}, seq = SEQ, level = parent and (parent.level or 0) + 1 or 0 }, M)
	if parent and parent.kids then parent.kids[#parent.kids + 1] = o end
	return o
end
function CreateFrame(kind, name, parent, template)
	local f = new(kind, parent)
	f.template = template
	if name then _G[name] = f end
	if template == "FauxScrollFrameTemplate" then
		f.ScrollBar = { v = 0, GetValue = function(s) return s.v end, SetValue = function(s, v) s.v = math.max(0, v) f.offset = math.floor(s.v / 24 + 0.5) if f.scripts.OnVerticalScroll then f.scripts.OnVerticalScroll(f, s.v) end end }
	end
	FRAMES[#FRAMES + 1] = f
	return f
end
function M:SetSize(w, h) self.w, self.h = w, h end
function M:SetWidth(w) self.w = w end
function M:SetHeight(h) self.h = h end
function M:GetWidth() return self.w end
function M:GetHeight() return self.h end
function M:SetPoint(p, a, b, c, d)
	local rel, rp, x, y
	if type(a) == "table" then rel, rp, x, y = a, b, c, d
		if type(b) == "number" then rp, x, y = p, b, c end
	else rel, rp, x, y = self.parent, p, a, b end
	self.points[#self.points + 1] = { p, rel, rp or p, x or 0, y or 0 }
end
function M:ClearAllPoints() self.points = {} end
function M:SetAllPoints(o) self.points = { { "TOPLEFT", o or self.parent, "TOPLEFT", 0, 0 }, { "BOTTOMRIGHT", o or self.parent, "BOTTOMRIGHT", 0, 0 } } end
function M:Show() if not self.shown then self.shown = true if self.scripts.OnShow then self.scripts.OnShow(self) end end end
function M:Hide() local was = self.shown self.shown = false if was then if self.scripts.OnHide then self.scripts.OnHide(self) end for _, h in ipairs(self.hooks.OnHide or {}) do h(self) end end end
function M:SetShown(v) if v then self:Show() else self:Hide() end end
function M:IsShown() return self.shown end
function M:IsVisible() local f = self while f do if not f.shown then return false end f = f.parent end return true end
function M:SetScript(e, fn) self.scripts[e] = fn end
function M:GetScript(e) return self.scripts[e] end
function M:HookScript(e, fn) self.hooks[e] = self.hooks[e] or {} table.insert(self.hooks[e], fn) end
function M:HasScript() return true end
function M:Run(e, ...) if self.scripts[e] then self.scripts[e](self, ...) end for _, h in ipairs(self.hooks[e] or {}) do h(self, ...) end end
function M:RegisterEvent(e) self.events[e] = true end
function M:UnregisterEvent(e) self.events[e] = nil end
function M:CreateTexture(_, layer) return new("Texture", self, layer or "ARTWORK") end
function M:CreateLine(_, layer) return new("Line", self, layer or "ARTWORK") end
function M:CreateFontString(_, layer, font) local s = new("Font", self, layer or "OVERLAY") s.font = font s.wrap = true return s end
function M:SetColorTexture(r, g, b, a) self.color = { r, g, b, a or 1 } end
function M:SetTexture(t) self.tex = t end
function M:SetThickness(t) self.thick = t end
function M:SetStartPoint(p, rel, x, y) self.from = { p, rel, x, y } end
function M:SetEndPoint(p, rel, x, y) self.to = { p, rel, x, y } end
function M:SetText(t) self.str = t == nil and "" or tostring(t) if self.kind == "EditBox" and self.scripts.OnTextChanged then self.scripts.OnTextChanged(self) end end
function M:GetText() return self.str or "" end
function M:GetStringWidth() return #((self.str or ""):gsub("|c%x%x%x%x%x%x%x%x", ""):gsub("|r", "")) * 6 end
function M:SetJustifyH(j) self.just = j end
function M:SetWordWrap(v) self.wrap = v end
function M:SetSpacing(v) self.spacing = v end
function M:SetTextColor(r, g, b) self.tcolor = { r, g, b } end
function M:SetChecked(v) self.checked = v and true or false end
function M:GetChecked() return self.checked end
function M:GetTextWidth() return self:GetStringWidth() end
function M:GetFrameLevel() return self.level end
function M:SetFrameLevel(l) self.level = l end
function M:GetFontString() return self.fs end
function M:SetFontString(f) self.fs = f end
function M:GetEffectiveScale() return 1 end
function M:GetTop() return 400 end
function M:GetLeft() return 0 end
function M:HasFocus() return self.focus or false end
function M:SetFocus() self.focus = true end
function M:ClearFocus() self.focus = false end
function M:GetOwner() return self.owner end
for _, k in ipairs({ "SetFrameStrata", "SetToplevel", "SetClampedToScreen", "SetMovable", "EnableMouse", "EnableMouseWheel", "RegisterForDrag", "RegisterForClicks", "SetHitRectInsets", "SetAutoFocus", "SetScale", "StartMoving", "StopMovingOrSizing" }) do M[k] = function() end end
UIParent = new("Frame") UIParent.w, UIParent.h = 1280, 720
local function tooltip()
	local t = CreateFrame("GameTooltip", nil, UIParent) t.lines = {}
	t.shown = false
	function t:SetOwner(o) self.owner = o self.lines = {} end
	function t:AddLine(a) self.lines[#self.lines + 1] = { a } end
	function t:AddDoubleLine(a, b) self.lines[#self.lines + 1] = { a, b } end
	function t:SetItemByID(id) self.lines[#self.lines + 1] = { ITEM_NAME(id) } for _, fn in ipairs(POSTCALLS) do fn(self, { id = id }) end end
	return t
end
GameTooltip, ItemRefTooltip = tooltip(), tooltip()
POSTCALLS = {}
TooltipDataProcessor = { AddTooltipPostCall = function(_, fn) POSTCALLS[#POSTCALLS + 1] = fn end }
function FauxScrollFrame_Update(f, n) f.total = n end
function FauxScrollFrame_GetOffset(f) return f.offset or 0 end
function FauxScrollFrame_OnVerticalScroll(f, _, _, fn) fn() end
function hooksecurefunc(a, b, c)
	if type(a) == "table" then local old = a[b] a[b] = function(...) local r = { old(...) } c(...) return unpack(r) end
	else local old = _G[a] _G[a] = function(...) local r = { old(...) } b(...) return unpack(r) end end
end
function Fire(event, ...) for _, f in ipairs({ unpack(FRAMES) }) do if f.events[event] and f.scripts.OnEvent then f.scripts.OnEvent(f, event, ...) end end end

-- ---------------------------------------------------------------- objets, sacs, HV
ITEM_INFO = {}      -- [id] = { nom, qualité, prix marchand }
function ITEM_NAME(id) return ITEM_INFO[id] and ITEM_INFO[id][1] or "?" end
C_Item = {
	GetItemInfo = function(id) local i = ITEM_INFO[id] if not i then return end return i[1], "[" .. i[1] .. "]", i[2], 1, 1, "", "", 20, "", 134400, i[3] end,
	GetItemIconByID = function() return 134400 end,
	GetItemID = function(loc) return loc.id end,
}
BAGS = {}           -- [sac] = { { id, quantité, lié } }
C_Container = {
	GetContainerNumSlots = function(b) return BAGS[b] and #BAGS[b] or 0 end,
	GetContainerItemInfo = function(b, s) local i = BAGS[b] and BAGS[b][s] if i then return { itemID = i[1], stackCount = i[2], isBound = i[3] or false } end end,
}
DISK = {}           -- [addon] = code Lua écrit par le programme de mise à jour
LOADED = {}
C_AddOns = {
	EnableAddOn = function() end,
	LoadAddOn = function(name)
		if not DISK[name] then return nil, "MISSING" end
		if not LOADED[name] then LOADED[name] = true assert(loadstring(DISK[name]))() end
		return true
	end,
}
LIVE = {}
C_AuctionHouse = {
	GetItemCommodityStatus = function() return 2 end,
	GetNumCommoditySearchResults = function(id) return LIVE[id] and 1 or 0 end,
	GetCommoditySearchResultInfo = function(id) return { unitPrice = LIVE[id], numOwnerItems = 0 } end,
	SupportsCopperValues = function() return true end,
}
