-- MAME mk3: park the game CPU and play DCS sound calls on their own (verify.py).
-- JOBS="call:seconds[:call2@t[+call3@t...]],..."  (times from the first call)
-- LOG=<file> receives "job time" (emulated = -wavwrite time).
local cpu = manager.machine.devices[":maincpu"]
local mem = cpu.spaces["program"]
local log = assert(io.open(os.getenv("LOG"), "w"))
local function w(v) mem:write_u16(0x01680000, v) end
local function cmd(c) w(c >> 8); emu.wait(0.002); w(c & 0xff); emu.wait(0.002) end
SCRIPT = coroutine.create(function()
	local ok, err = pcall(function()
		emu.wait(0.02)
		mem:write_u16(0x01000000, 0xc0ff)		-- JRUC $
		cpu.state["ST"].value = 0x10
		cpu.state["PC"].value = 0x01000000
		emu.wait(4)					-- sound board boot
		for _, b in ipairs{0x55, 0xaa, 0xc0, 0x3f} do w(b); emu.wait(0.002) end	-- volume
		emu.wait(0.5)
		for job in os.getenv("JOBS"):gmatch("[^,]+") do
			local code, secs, extras = job:match("^(%d+):([%d.]+):?(.*)$")
			cmd(0)					-- stop all, and restore the
			cmd(0x55ab); cmd(0xff00); emu.wait(0.4)	-- music volume (as the game)
			log:write(string.format("%s %.6f\n", job, manager.machine.time:as_double())); log:flush()
			cmd(tonumber(code))
			local done = 0
			for c, at in extras:gmatch("(%d+)@([%d.]+)") do
				emu.wait(tonumber(at) - done); done = tonumber(at)
				cmd(tonumber(c))
			end
			emu.wait(tonumber(secs) - done)
		end
		log:write("done\n")
	end)
	if not ok then print("dcsplay.lua: " .. tostring(err)) end
	manager.machine:exit()
end)
assert(coroutine.resume(SCRIPT))
