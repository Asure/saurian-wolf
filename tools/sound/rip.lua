-- MAME script: play Y-Unit Strike Force sound codes one at a time.  Run through
-- rip.py.  The game CPU is parked in a self-loop so only this script talks to
-- the CVSD sound board; every item starts from a freshly reset board.
--   RIP_ITEMS   ";" separated; an item is "code" or "code:code2@seconds" (code2,
--               or several as "a+b", sent that long after code, to see what
--               they do to it)
--   RIP_WINDOW  seconds recorded after each item's first code
--   RIP_LOG     output: "item,t_send,t_end" (emulated seconds = WAV time)
--   RIP_TRACE   optional output: "index time dev reg val" for the sound CPU's
--               writes: dev 0 YM2151, 1 PIA port A (the DAC), 2 CVSD
local cpu = manager.machine.devices[":maincpu"]
local mem = cpu.spaces["program"]
local SOUND = 0x01e00000			-- Y-Unit sound latch (SYS.INC)
local PARK = 0x01000000

local items = {}
for it in os.getenv("RIP_ITEMS"):gmatch("[^;]+") do items[#items + 1] = it end
local window = tonumber(os.getenv("RIP_WINDOW"))
local log = assert(io.open(os.getenv("RIP_LOG"), "w"))

local function now() return manager.machine.time:as_double() end
local function w(v) mem:write_u16(SOUND, v) end
-- the game's strobe (SNDSND): bit 9 low raises the sound IRQ, release shortly after
local function send(b) w(0xfd00 | b); emu.wait(0.00003); w(0xff00 | b) end

local tracing				-- item index being traced, or nil
local tracefile = os.getenv("RIP_TRACE")
if tracefile then
	local trace = assert(io.open(tracefile, "w"))
	local snd = manager.machine.devices[":cvsd:cpu"].spaces["program"]
	local ymreg = 0
	local function out(dev, reg, val) trace:write(string.format("%d %.6f %d %d %d\n", tracing, now(), dev, reg, val)) end
	-- tap handles must stay referenced or the Lua GC silently removes them
	YMTAP = snd:install_write_tap(0x2000, 0x3fff, "ym", function(a, d)
		if (a & 1) == 0 then
			ymreg = d
		elseif tracing and (ymreg < 0x10 or ymreg > 0x14) then	-- skip timer upkeep
			out(0, ymreg, d)
		end
	end)
	DACTAP = snd:install_write_tap(0x4000, 0x5fff, "pia", function(a, d)
		if tracing and (a & 3) == 0 then out(1, 0, d) end
	end)
	CVTAP = snd:install_write_tap(0x6000, 0x6fff, "cvsd", function(a, d)
		if tracing then out(2, (a >> 11) & 1, d) end
	end)
end

SCRIPT = coroutine.create(function()
	local ok, err = pcall(function()
		emu.wait(0.05)
		mem:write_u16(PARK, 0xc0ff)		-- JRUC $
		cpu.state["ST"].value = 0x10		-- interrupts off
		cpu.state["PC"].value = PARK
		emu.wait(0.5)
		for i, item in ipairs(items) do
			local code, second, at = item:match("^(%d+):?([%d+]*)@?([%d.]*)$")
			code = assert(tonumber(code), item)
			w(0xfe00); emu.wait(0.05)	-- SNDRES
			w(0xffff); emu.wait(0.10)
			send(0); emu.wait(1.2)		-- QSNDRST, and let the reset's bong pass
			local t = now()
			tracing = i
			send(code)
			if second ~= "" then
				emu.wait(tonumber(at))
				for c in second:gmatch("%d+") do send(tonumber(c)); emu.wait(0.0005) end
				emu.wait(window - tonumber(at))
			else
				emu.wait(window)
			end
			tracing = nil
			log:write(string.format("%d,%.6f,%.6f\n", i, t, now()))
			log:flush()
		end
		assert(cpu.state["PC"].value == PARK, "game CPU escaped the park loop")
		log:write("done\n"); log:close()
	end)
	if not ok then print("rip.lua: " .. tostring(err)) end
	manager.machine:exit()
end)
assert(coroutine.resume(SCRIPT))
