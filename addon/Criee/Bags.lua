-- Contenu des sacs et de la banque, bilan à la connexion, alertes, bonnes affaires.
local _, ns = ...

local LAST_BAG = (NUM_TOTAL_EQUIPPED_BAG_SLOTS or NUM_BAG_SLOTS or 4)
local bankOpen, dirty = false, true

local function scan(bags)
	local out = {}
	for _, bag in ipairs(bags) do
		for slot = 1, C_Container.GetContainerNumSlots(bag) or 0 do
			local i = C_Container.GetContainerItemInfo(bag, slot)
			if i and i.itemID and not i.isBound then
				out[i.itemID] = (out[i.itemID] or 0) + (i.stackCount or 1)
			end
		end
	end
	return out
end

local function carried()
	local t = {}
	for bag = 0, LAST_BAG do t[#t + 1] = bag end
	return t
end

local function banks()
	local t = {}
	for name, index in pairs(Enum.BagIndex or {}) do
		if name == "Bank" or name:match("^BankBag_") or name:match("^CharacterBankTab_") then t[#t + 1] = index end
	end
	return t
end

local function me()
	local key = ns.CharKey()
	local c = CrieeDB.chars[key]
	if not c then c = {} CrieeDB.chars[key] = c end
	return c
end

function ns.ScanBags()
	if not dirty then return end
	dirty = false
	me().bags = scan(carried())
end

-- { [itemID] = quantité } : sacs et banque de ce personnage, ou de tous
function ns.Owned()
	ns.ScanBags()
	local out = {}
	for key, c in pairs(CrieeDB.chars) do
		if CrieeDB.allChars or key == ns.CharKey() then
			for _, part in ipairs({ c.bags or {}, c.bank or {} }) do
				for id, n in pairs(part) do out[id] = (out[id] or 0) + n end
			end
		end
	end
	return out
end

local f = CreateFrame("Frame")
for _, e in ipairs({ "BAG_UPDATE_DELAYED", "BANKFRAME_OPENED", "BANKFRAME_CLOSED", "PLAYER_LOGOUT" }) do f:RegisterEvent(e) end
f:SetScript("OnEvent", function(_, event)
	if not ns.ready then return end
	if event == "BANKFRAME_OPENED" then bankOpen = true
	elseif event == "BANKFRAME_CLOSED" then bankOpen = false end
	dirty = true
	if bankOpen then
		local b = scan(banks())
		if next(b) or event == "BAG_UPDATE_DELAYED" then me().bank = b end
	end
	if event == "PLAYER_LOGOUT" then ns.ScanBags() elseif ns.Refresh then ns.Refresh(true) end
end)

-- ---------------------------------------------------------------- lignes de la fenêtre
local function vendor(id) return (select(11, C_Item.GetItemInfo(id))) or 0 end

-- Ce que rapporte un objet en suivant le conseil
local function unitValue(r, id)
	if r.verdict == "R" then return vendor(id) end
	return r.net or 0
end

local function byAdvice(a, b)
	local oa, ob = ns.VERDICT[a.r.verdict].order, ns.VERDICT[b.r.verdict].order
	if oa > 2 then oa = 3 end       -- « vends » d'abord, puis tout le reste par valeur
	if ob > 2 then ob = 3 end
	if oa ~= ob then return oa < ob end
	if a.value ~= b.value then return a.value > b.value end
	return a.id < b.id
end

function ns.BagRows()
	local rows, total = {}, 0
	for id, count in pairs(ns.Owned()) do
		local r = ns.Get(id)
		if r then
			local value = unitValue(r, id) * count
			rows[#rows + 1] = { id = id, r = r, count = count, value = value }
			total = total + value
		end
	end
	table.sort(rows, byAdvice)
	return rows, total
end

function ns.ListRows()
	local rows, owned = {}, ns.Owned()
	for id in pairs(CrieeDB.list) do
		local r = ns.Get(id) or { id = id, verdict = "P", qty = 0, house = ns.House() }
		local count = owned[id] or 0
		rows[#rows + 1] = { id = id, r = r, count = count, value = unitValue(r, id) * math.max(1, count) }
	end
	table.sort(rows, byAdvice)
	return rows
end

function ns.SearchRows(query)
	local rows = {}
	for _, id in ipairs(ns.Search(query, 100)) do
		local r = ns.Get(id)
		if r then rows[#rows + 1] = { id = id, r = r, count = r.qty, value = r.net or 0 } end
	end
	return rows
end

-- Bonnes affaires : acheter bas pour revendre plus haut, ici dans quelques jours ou tout de suite à l'autre HV.
-- Gains comptés nets de commission. On écarte les petits prix, les stocks minuscules et les prix isolés.
local MIN_PRICE, MIN_ROI, deals, dealsFor = 500, 0.15, nil, nil
function ns.DealRows()
	local house = ns.House()
	local key = house .. ":" .. ns.ts
	if dealsFor == key then return deals end
	local h, other = ns.houses[house], ns.OtherHouse(house)
	deals, dealsFor = {}, key
	if not h then return deals end
	for id, text in h.rows:gmatch("\n(%d+)|([^\n]*)") do
		-- premier tri sans analyser toute la ligne : le prix suffit à en écarter la plupart
		if (tonumber(text:match("^%d+")) or 0) >= MIN_PRICE then
			id = tonumber(id)
			local r = ns.Get(id)
			local best
			if r.verdict == "A" and (r.up or 0) >= 60 and r.target and r.qty >= 10 then
				local gain = math.floor(r.target * (1 - h.cut)) - r.mkt
				if gain >= r.mkt * MIN_ROI then best = { kind = "wait", gain = gain, odds = r.up } end
			end
			local o = other and ns.Get(id, other)
			if o and o.price and o.qty >= 20 and (not o.sold or o.sold >= 1) and o.med7 and o.med30 and r.qty >= 10 then
				-- prix de revente prudent : le plus bas entre maintenant, la semaine et le mois
				local sell = math.min(o.price, o.med7, o.med30)
				local gain = math.floor(sell * (1 - o.cut)) - r.mkt
				if gain >= r.mkt * 0.3 and (not best or gain > best.gain) then
					best = { kind = "other", gain = gain, house = other }
				end
			end
			if best then
				best.id, best.r, best.roi = id, r, math.floor(best.gain / r.mkt * 100 + 0.5)
				-- gain total réaliste : une petite part du stock, plafonnée
				best.score = best.gain * math.min(20, math.max(1, r.qty * 0.03)) * (best.odds or 30) / 100
				deals[#deals + 1] = best
			end
		end
	end
	table.sort(deals, function(a, b) return a.score > b.score end)
	for i = #deals, 61, -1 do deals[i] = nil end
	return deals
end

-- ---------------------------------------------------------------- messages
local function sellNow()
	local out, value = {}, 0
	for _, row in ipairs(ns.BagRows()) do
		if row.r.verdict == "V" or row.r.verdict == "M" then
			out[#out + 1] = row
			value = value + row.value
		end
	end
	return out, value
end

local known = {}        -- conseil déjà vu, pour n'annoncer que les changements
local function remember()
	wipe(known)
	for id in pairs(ns.Owned()) do local r = ns.Get(id) known[id] = r and r.verdict end
	for id in pairs(CrieeDB.list) do local r = ns.Get(id) known[id] = r and r.verdict end
end

function ns.LoginReport()
	remember()
	local text, bad = ns.Status()
	if bad then ns.Print(ns.Color(text, "ff9a4d")) end
	if not CrieeDB.login or not ns.loaded then return end
	local rows, value = sellNow()
	if #rows == 0 or value < 1000 then return end
	local names = {}
	for i = 1, math.min(3, #rows) do names[i] = ns.Name(rows[i].id) end
	ns.Print(("bon moment pour vendre %s%s (%s net). %s"):format(table.concat(names, ", "),
		ns.More(#rows - 3), ns.Money(value, true), ns.Color("/criee", "d4a94a")))
end

function ns.OnData()
	if not ns.ready then return end
	if CrieeDB.alerts and next(known) then
		local names = {}
		for id, old in pairs(known) do
			local r = ns.Get(id)
			if r and (r.verdict == "V" or r.verdict == "M") and old ~= "V" and old ~= "M" and (r.net or 0) >= 500 then
				names[#names + 1] = ns.Name(id)
			end
		end
		if #names > 0 then
			table.sort(names)
			local extra = #names - 4
			for i = #names, 5, -1 do names[i] = nil end
			ns.Print("c'est le moment de vendre : " .. table.concat(names, ", ") .. ns.More(extra) .. ".")
		end
	end
	remember()
	if ns.Refresh then ns.Refresh() end
	if ns.RefreshAuction then ns.RefreshAuction() end
end
