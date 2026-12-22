-- Criée : données, textes, mise à jour en cours de partie.
local ADDON, ns = ...
Criee = ns

ns.VERSION = "1.0.0"
ns.FORMAT = 1
ns.SLOTS = 20
ns.SITE = "yomsman33.github.io/criee"

ns.VERDICT = {
	V = { text = "Vends vite", color = "ff9a4d", order = 1 },
	M = { text = "Vends maintenant", color = "5fd06f", order = 2 },
	S = { text = "Prix stable", color = "d8cdb4", order = 3 },
	C = { text = "Prix normal", color = "d8cdb4", order = 4 },
	P = { text = "Personne n'en vend", color = "d8cdb4", order = 5 },
	A = { text = "Attends", color = "6fa8ef", order = 6 },
	I = { text = "Peu de volume", color = "9a917d", order = 7 },
	R = { text = "Vends au marchand", color = "c8814e", order = 8 },
}
local MONTHS = { "janv.", "févr.", "mars", "avril", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc." }
local FIELDS = { "mkt", "min", "qty", "med7", "med30", "verdict", "conf", "price", "target", "down", "up", "move",
	"trend", "sold", "floor", "patchDay", "patch" }

ns.houses = {}      -- [id] = { name, cut, ts, rows }
ns.ts = 0
local cache, curves = {}, {}
local static

-- ---------------------------------------------------------------- textes
function ns.Color(text, hex) return "|cff" .. hex .. text .. "|r" end

function ns.Money(copper, short)
	if not copper then return "-" end
	copper = math.floor(copper + 0.5)
	local neg = copper < 0
	copper = math.abs(copper)
	local g, s, c = math.floor(copper / 10000), math.floor(copper % 10000 / 100), copper % 100
	local out = {}
	if g > 0 then
		local n = tostring(g):reverse():gsub("(%d%d%d)", "%1 "):reverse():gsub("^ ", "")
		out[#out + 1] = "|cffffffff" .. n .. "|r|cffffd100po|r"
	end
	if s > 0 and not (short and g >= 100) then out[#out + 1] = "|cffffffff" .. s .. "|r|cffc7c7cfpa|r" end
	if (c > 0 and not (short and g > 0)) or #out == 0 then out[#out + 1] = "|cffffffff" .. c .. "|r|cffeda55fpc|r" end
	return (neg and "-" or "") .. table.concat(out, " ")
end

function ns.Pct(v, plain)
	if not v then return "-" end
	local text = (v > 0 and "+" or "") .. v .. " %"
	if plain or v == 0 then return text end
	return ns.Color(text, v > 0 and "5fd06f" or "ff6b5e")
end

function ns.Age(ts)
	local m = math.max(0, math.floor((GetServerTime() - ts) / 60))
	if m < 60 then return ("il y a %d min"):format(m) end
	if m < 48 * 60 then return ("il y a %d h %02d"):format(math.floor(m / 60), m % 60) end
	return ("il y a %d jours"):format(math.floor(m / 1440))
end

function ns.Day(mmdd)
	local n = tonumber(mmdd)
	if not n then return "" end
	return (n % 100) .. " " .. (MONTHS[math.floor(n / 100)] or "")
end

function ns.Print(text) DEFAULT_CHAT_FRAME:AddMessage(ns.Color("Criée", "d4a94a") .. " : " .. text) end

function ns.More(n) return n > 1 and (" et %d autres"):format(n) or n == 1 and " et 1 autre" or "" end

function ns.VerdictText(code)
	local v = ns.VERDICT[code] or ns.VERDICT.I
	return ns.Color(v.text, v.color)
end

-- ---------------------------------------------------------------- données
-- Appelé par Data.lua, au chargement puis par chaque emplacement de mise à jour.
function Criee_Load(d)
	if type(d) ~= "table" or d.format ~= ns.FORMAT or type(d.houses) ~= "table" then
		ns.badFormat = true
		return
	end
	if (d.ts or 0) <= ns.ts then return end
	ns.ts, ns.houses, cache = d.ts, d.houses, {}
	ns.loaded = true
	if ns.OnData then ns.OnData() end
end

function Criee_LoadStatic(d)
	if type(d) ~= "table" or d.format ~= ns.FORMAT then return end
	static, curves = d, {}
end

-- La ligne « id|… » d'une longue chaîne, sans l'identifiant
local function line(text, id)
	if not text then return end
	local _, e = text:find("\n" .. id .. "|", 1, true)
	if not e then return end
	return text:sub(e + 1, (text:find("\n", e, true) or 0) - 1)
end

local function parse(text, id)
	local r, i = { id = id }, 0
	for v in (text .. ","):gmatch("([^,]*),") do
		i = i + 1
		local f = FIELDS[i]
		if not f then break end
		if v ~= "" then r[f] = (f == "verdict" or f == "patchDay") and v or tonumber(v) end
	end
	r.qty = r.qty or 0
	return r
end
ns.ParseRow = parse

function ns.Get(id, house)
	house = house or ns.House()
	local h = ns.houses[house]
	if not h or not id then return end
	local c = cache[house]
	if not c then c = {} cache[house] = c end
	local r = c[id]
	if r == nil then
		local text = line(h.rows, id)
		r = text and parse(text, id) or false
		if r then
			r.house, r.cut = house, h.cut
			r.net = r.price and math.floor(r.price * (1 - h.cut))
		end
		c[id] = r
	end
	return r or nil
end

-- Courbe des 30 derniers jours : { valeurs (nil = pas en vente), n, lo, hi }
function ns.Curve(id, house)
	house = house or ns.House()
	local key = house .. ":" .. id
	if curves[key] ~= nil then return curves[key] or nil end
	local text = static and static.hist and line(static.hist[house], id)
	local lo, hi, chars = (text or ""):match("^(%d+)|(%d+)|(.+)$")
	if not lo then curves[key] = false return end
	lo, hi = tonumber(lo), tonumber(hi)
	local out = { n = #chars, lo = lo, hi = hi }
	for i = 1, #chars do
		local b = chars:byte(i)
		local v = b >= 97 and b - 61 or b >= 65 and b - 55 or b >= 48 and b - 48 or nil
		if v then out[i] = lo + (hi - lo) * v / 61 end
	end
	curves[key] = out
	return out
end

-- Date du i-ème point de la courbe (n = hier)
function ns.CurveDay(i, n)
	local y, m, d = (static and static.last or ""):match("(%d+)-(%d+)-(%d+)")
	if not y then return "" end
	local t = date("*t", time({ year = tonumber(y), month = tonumber(m), day = tonumber(d), hour = 12 }) - (n - i + 1) * 86400)
	return t.day .. " " .. MONTHS[t.month]
end

function ns.Name(id)
	local text = static and line(static.names, id)
	return text or (C_Item.GetItemInfo(id)) or ("Objet " .. id)
end

-- Objets dont le nom contient `query` : { id, … }, les noms qui commencent par la recherche d'abord
local lowered, loweredFrom
function ns.Search(query, max)
	query = strtrim(query or ""):lower()
	local out, rest = {}, {}
	if not static or #query < 2 then return out end
	if loweredFrom ~= static then lowered, loweredFrom = static.names:lower(), static end
	local pos = 1
	while #out < max do
		local s, e = lowered:find(query, pos, true)
		if not s then break end
		local eol = lowered:find("\n", e, true) or #lowered
		local bol = s
		while bol > 1 and lowered:byte(bol - 1) ~= 10 do bol = bol - 1 end
		local id, bar = lowered:sub(bol, eol - 1):match("^(%d+)()|")
		if id and s >= bol + bar then
			if s == bol + bar then out[#out + 1] = tonumber(id) elseif #rest < max then rest[#rest + 1] = tonumber(id) end
		end
		pos = eol
	end
	for _, id in ipairs(rest) do
		if #out >= max then break end
		out[#out + 1] = id
	end
	return out
end

-- ---------------------------------------------------------------- hôtels des ventes
local ALLIANCE, BLACKWATER = 111, 117
local NEUTRAL = { ["Booty Bay"] = true, ["Gadgetzan"] = true, ["Everlook"] = true,
	["Baie-du-Butin"] = true, ["Long-guet"] = true }

function ns.House()
	local h = CrieeDB and CrieeDB.house
	if h and ns.houses[h] then return h end
	if UnitFactionGroup("player") ~= "Horde" and ns.houses[ALLIANCE] then return ALLIANCE end
	return ns.houses[BLACKWATER] and BLACKWATER or next(ns.houses)
end

function ns.OtherHouse(house)
	for id in pairs(ns.houses) do
		if id ~= house then return id end
	end
end

-- HV ouvert en ce moment : le Blackwater dans les villes neutres, sinon celui de la faction
function ns.OpenHouse()
	if (NEUTRAL[GetMinimapZoneText() or ""] or NEUTRAL[GetSubZoneText() or ""]) and ns.houses[BLACKWATER] then return BLACKWATER end
	return ns.House()
end

-- L'autre HV rapporte-t-il nettement plus ? Renvoie sa ligne et l'écart en %, sinon nil
function ns.BetterElsewhere(r)
	local o = r and ns.OtherHouse(r.house)
	local b = o and ns.Get(r.id, o)
	if not b or not b.price or not r.net or r.net <= 0 or b.qty < 5 then return end
	-- on se méfie d'un prix isolé : pas plus que la médiane de la semaine là-bas
	local net = math.floor(math.min(b.price, b.med7 or b.price) * (1 - b.cut))
	local gain = math.floor((net / r.net - 1) * 100 + 0.5)
	if gain >= 20 then return b, gain, net end
end

-- ---------------------------------------------------------------- mise à jour sans /reload
-- WoW relit un addon « à la demande » sur le disque quand il le charge, mais une seule fois par session.
-- Le programme de mise à jour écrit les mêmes prix dans 20 emplacements ; on en consomme un quand les
-- prix en mémoire ont plus d'une heure.
local slot, lastTry, wait = 0, 0, 0
local MIN_AGE = 62 * 60
ns.autoUpdate = nil     -- nil : pas encore essayé, true : marche, false : emplacements absents

function ns.TryUpdate(force)
	if InCombatLockdown() or slot >= ns.SLOTS or ns.autoUpdate == false then return false end
	local now = GetServerTime()
	if not force and (now - ns.ts < MIN_AGE or now - lastTry < wait) then return false end
	slot, lastTry = slot + 1, now
	local name, before = ("Criee_MAJ%02d"):format(slot), ns.ts
	pcall(C_AddOns.EnableAddOn, name)
	local ok, loaded, reason = pcall(C_AddOns.LoadAddOn, name)
	if not ok or not loaded then
		ns.autoUpdate, ns.updateError = false, tostring(ok and reason or loaded)
		return false
	end
	ns.autoUpdate = true
	local fresh = ns.ts > before
	-- rien de neuf : on espace les essais pour ne pas gaspiller d'emplacements
	wait = fresh and 0 or math.min(45 * 60, wait + 12 * 60)
	return fresh
end

function ns.Slot() return slot end

-- État des prix en une phrase, et true s'il faut s'en inquiéter
function ns.Status()
	if not ns.loaded then
		return ns.badFormat and "Données d'une autre version : réinstalle Criée." or "Aucune donnée : lance l'installeur de Criée.", true
	end
	local age = GetServerTime() - ns.ts
	local text = "Prix relevés " .. ns.Age(ns.ts)
	if age > 6 * 3600 then return text .. ", mise à jour en panne ?", true end
	if age > MIN_AGE and slot >= ns.SLOTS then return text .. ", /reload pour la suite", true end
	return text, false
end

-- ---------------------------------------------------------------- réglages et événements
local DEFAULTS = { tooltip = true, chart = "shift", login = true, alerts = true, other = true, allChars = false }

function ns.CharKey()
	return UnitName("player") .. "-" .. (GetRealmName() or "")
end

local f = CreateFrame("Frame")
f:RegisterEvent("ADDON_LOADED")
f:RegisterEvent("PLAYER_ENTERING_WORLD")
f:SetScript("OnEvent", function(self, event, arg)
	if event == "ADDON_LOADED" and arg == ADDON then
		CrieeDB = CrieeDB or {}
		for k, v in pairs(DEFAULTS) do
			if CrieeDB[k] == nil then CrieeDB[k] = v end
		end
		CrieeDB.list = CrieeDB.list or {}
		CrieeDB.chars = CrieeDB.chars or {}
		self:UnregisterEvent("ADDON_LOADED")
		ns.ready = true
	elseif event == "PLAYER_ENTERING_WORLD" then
		self:UnregisterEvent("PLAYER_ENTERING_WORLD")
		C_Timer.NewTicker(60, function() ns.TryUpdate() end)
		C_Timer.After(8, function()
			if ns.LoginReport then ns.LoginReport() end
		end)
	end
end)

function Criee_Compartment() ns.Toggle() end
function Criee_CompartmentEnter(_, button)
	GameTooltip:SetOwner(button, "ANCHOR_LEFT")
	GameTooltip:AddLine("Criée", 0.83, 0.66, 0.29)
	GameTooltip:AddLine((ns.Status()), 1, 1, 1)
	GameTooltip:AddLine("Clic : ouvrir la fenêtre", 0.6, 0.6, 0.6)
	GameTooltip:Show()
end
function Criee_CompartmentLeave() GameTooltip:Hide() end

SLASH_CRIEE1, SLASH_CRIEE2 = "/criee", "/criée"
SlashCmdList.CRIEE = function(msg)
	msg = strtrim(msg or "")
	local id = tonumber(msg:match("item:(%d+)") or msg:match("^%d+$"))
	if msg == "etat" or msg == "état" then
		ns.Print((ns.Status()) .. (". Emplacements utilisés : %d/%d%s"):format(slot, ns.SLOTS,
			ns.autoUpdate == false and " (absents : " .. (ns.updateError or "?") .. ")" or ""))
	elseif msg == "maj" then
		local fresh = ns.TryUpdate(true)
		ns.Print(fresh and ("nouveaux prix chargés, relevés " .. ns.Age(ns.ts))
			or ns.autoUpdate == false and "mises à jour en jeu indisponibles : lance l'installeur, puis relance le jeu."
			or InCombatLockdown() and "impossible en combat." or "rien de plus récent pour l'instant.")
	elseif id then
		ns.Open(id)
	elseif msg ~= "" then
		ns.Open(nil, msg)
	else
		ns.Toggle()
	end
end
