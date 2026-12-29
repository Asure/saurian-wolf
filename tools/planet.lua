-- Start every game on one planet (PLANET=record number, default 2 = XYMOX):
--   -autoboot_delay 0 -autoboot_script tools/planet.lua
-- Answers the game's read of its starting planet (FFE75FC0).  Only the planet
-- code is answered: the board test sums the same ROM and must see it as is.
local cpu = manager.machine.devices[":maincpu"]
local want = tonumber(os.getenv("PLANET") or "2")
PLANET_TAP = cpu.spaces["program"]:install_read_tap(0xFFE75FC0, 0xFFE75FCF, "planet", function()
	local pc = cpu.state["PC"].value
	if pc >= 0xFFF76000 and pc < 0xFFF78000 then
		return want
	end
end)
