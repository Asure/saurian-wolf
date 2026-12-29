-- drive the Wolf port: coin, start, play; snapshot; report stray Y-unit accesses and crashes
local cpu = manager.machine.devices[":maincpu"]
local mem = cpu.spaces["program"]
local ports = manager.machine.ioport.ports
local total = tonumber(os.getenv("RUN_FRAMES") or "6000")
local every = tonumber(os.getenv("SNAP_EVERY") or "600")
local out = io.open(os.getenv("RUN_LOG") or "run.log", "w")
local frames = 0
local stray, badpc = {}, 0

local function field(port, name)
  for n, f in pairs(ports[port].fields) do if n == name then return f end end
  out:write("no field ", port, " ", name, "\n")
  for n in pairs(ports[port].fields) do out:write("  has ", n, "\n") end
end
local coin, start = field(":IN2", "Coin 1"), field(":IN2", "1 Player Start")
local up, down = field(":IN0", "P1 Up"), field(":IN0", "P1 Down")
local left, right = field(":IN0", "P1 Left"), field(":IN0", "P1 Right")
local fire, weapon = field(":IN0", "P1 High Punch"), field(":IN0", "P1 Block")
local function set(f, v) if f then f:set_value(v) end end

TAPS = {}
local function stray_tap(a, b, name)
  TAPS[#TAPS+1] = mem:install_write_tap(a, b, name, function(o, d, m)
    if not ingame then return end
    local k = string.format("%s %08X pc=%08X", name, o, cpu.state["PC"].value)
    stray[k] = (stray[k] or 0) + 1
  end)
end
-- the power-on board test writes all of RAM on purpose: count from the game on
TAPS[#TAPS+1] = emu.add_machine_frame_notifier(function()
  if cpu.state["PC"].value >= 0xffe00000 then ingame = true end
end)
stray_tap(0x01100000, 0x011fffff, "ram-gap")
stray_tap(0x01900000, 0x019fffff, "unmapped19")
stray_tap(0x01c00000, 0x01ffffff, "y-io")
-- nothing but the port's own code (ROM below the game, or RAM) touches video RAM's neighbours
TAPS[#TAPS+1] = mem:install_write_tap(0x01800000, 0x0187ffff, "y-pal", function(o, d, m)
  local pc = cpu.state["PC"].value
  if pc >= 0xffe00000 then local k = string.format("game->palette %08X pc=%08X", o, pc); stray[k] = (stray[k] or 0) + 1 end
end)

local rnd = 12345
local function r(n) rnd = (rnd * 1103515245 + 12345) & 0x7fffffff; return (rnd >> 8) % n end
local moves = { up, down, left, right }
local start2 = field(":IN2", "2 Players Start")
local p2 = { field(":IN0", "P2 Up"), field(":IN0", "P2 Down"), field(":IN0", "P2 Left"), field(":IN0", "P2 Right"),
  field(":IN0", "P2 Block"), field(":IN0", "P2 High Kick"), field(":IN0", "P2 High Punch") }

emu.register_frame_done(function()
  frames = frames + 1
  local f = frames
  local pc = cpu.state["PC"].value
  if pc < 0xff800000 and not (pc >= 0x01210000 and pc < 0x01220000) then
    badpc = badpc + 1
    if badpc < 5 then out:write(string.format("frame %d: PC outside ROM %08X\n", f, pc)) end
  end
  local play = f > 1800
  if play then
    local t = (f - 1800) % 2400
    if t == 1 then set(coin, 1) elseif t == 10 then set(coin, 0)
    elseif t == 60 then set(start, 1) elseif t == 70 then set(start, 0)
    elseif t == 120 then set(coin, 1) elseif t == 130 then set(coin, 0)
    elseif t == 180 then set(start2, 1) elseif t == 190 then set(start2, 0) end
    if f % 23 == 0 then
      for _, fl in ipairs(p2) do set(fl, 0) end
      set(p2[r(4) + 1], 1)
      set(p2[5 + r(3)], 1)
    end
    if f % 20 == 0 then
      for _, m in ipairs(moves) do set(m, 0) end
      set(moves[r(4) + 1], 1)
      set(fire, r(3) > 0 and 1 or 0)
      set(weapon, r(8) == 0 and 1 or 0)
    end
  end
  if f % every == 0 then
    manager.machine.video:snapshot()
    out:write(string.format("frame %d pc=%08X\n", f, pc))
    out:flush()
  end
  if f == total then
    local n = 0
    for k, v in pairs(stray) do n = n + 1; if n <= 40 then out:write("stray ", k, " n=", v, "\n") end end
    out:write("stray kinds ", n, " badpc ", badpc, "\n")
    out:close()
    manager.machine:exit()
  end
end)
