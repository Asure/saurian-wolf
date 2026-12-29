-- census of hardware accesses on the original Y-unit machine
local cpu = manager.machine.devices[":maincpu"]
local mem = cpu.spaces["program"]
local out = os.getenv("CENSUS_OUT") or "census.txt"
local frames = 0
local acc = {}      -- "R/W addr pc" -> {count, vals}
local dmareg = {}
local dma = {cmd={}, neg={}, stat={n=0,xneg=0,yneg=0,yover=0,rbneg=0,short=0,minx=0,maxx=0,miny=0,maxy=0,maxw=0,maxh=0}, pals={}, sag={min=0xffffffff,max=0}}
local function pc() return cpu.state["PC"].value end
local function note(kind, addr, data)
  local k = string.format("%s %08X %08X", kind, addr, pc())
  local e = acc[k]
  if not e then e = {n=0, v={}, nv=0, first=frames}; acc[k] = e end
  e.n = e.n + 1
  if e.nv < 6 and not e.v[data] then e.v[data] = true; e.nv = e.nv + 1 end
end
local function s16(v) if v >= 0x8000 then return v - 0x10000 end return v end
local function dmawrite(off, data)
  local reg = (off >> 4) & 0xf
  dmareg[reg] = data
  if reg == 0 and (data & 0x8000) ~= 0 then
    local s = dma.stat; s.n = s.n + 1
    local c = string.format("%04X", data)
    dma.cmd[c] = (dma.cmd[c] or 0) + 1
    local rb, x, y, w, h = s16(dmareg[1] or 0), s16(dmareg[4] or 0), s16(dmareg[5] or 0), dmareg[6] or 0, dmareg[7] or 0
    local sag = (dmareg[2] or 0) | ((dmareg[3] or 0) << 16)
    if x < 0 then s.xneg = s.xneg + 1 end
    if y < 0 then s.yneg = s.yneg + 1 end
    if y + h > 512 then s.yover = s.yover + 1 end
    if rb < 0 then s.rbneg = s.rbneg + 1 end
    local stride
    if (data & 0x10) ~= 0 then stride = (rb - w + 3) & ~3 else stride = (rb + w + 3) & ~3 end
    if (data & 0x0c) ~= 0x0c then
      local cls
      local yf = (data & 0x20) ~= 0 and "Y" or "-"
      if stride < 0 then cls = "neg" elseif stride == 0 then cls = "zero" elseif stride < w then cls = "short" elseif stride > 1023 then cls = "huge" else cls = "ok" end
      if cls == "neg" and -stride < w then cls = "negshort" end
      if cls == "neg" and -stride > 1023 then cls = "neghuge" end
      local key = "st_" .. cls .. "_" .. yf
      s[key] = (s[key] or 0) + 1
      s.maxstride = math.max(s.maxstride or 0, math.abs(stride))
      if h == 0 or w == 0 then s.zero_wh = (s.zero_wh or 0) + 1 end
    end
    if stride < w and stride >= 0 and (data & 0x0c) ~= 0x0c then
      s.short = s.short + 1
      dma.neg[string.format("cmd=%04X rb=%d w=%d h=%d x=%d y=%d sag=%08X pc=%08X", data, rb, w, h, x, y, sag, pc())] = true
    end
    s.minx = math.min(s.minx, x); s.maxx = math.max(s.maxx, x)
    s.miny = math.min(s.miny, y); s.maxy = math.max(s.maxy, y)
    s.maxw = math.max(s.maxw, w); s.maxh = math.max(s.maxh, h)
    dma.pals[string.format("%04X", dmareg[8] or 0)] = true
    if (data & 0x0c) ~= 0x0c then dma.sag.min = math.min(dma.sag.min, sag); dma.sag.max = math.max(dma.sag.max, sag) end
  end
end
TAPS = {}; local taps = TAPS
local function wtap(a, b, name, fn)
  taps[#taps+1] = mem:install_write_tap(a, b, name, function(o, d, m) fn(o, d, m) end)
end
wtap(0x01400000, 0x0140ffff, "cmos", function(o,d) note("W", o & 0xfffffff0 | 0, 0); note("Wc", 0x01400000, d) end)
wtap(0x01800000, 0x0181ffff, "pal", function(o,d) note("W", 0x01800000, d) end)
wtap(0x01a00000, 0x01afffff, "dma", function(o,d) note("W", o, d); dmawrite(o, d) end)
wtap(0x01c00000, 0x01ffffff, "io", function(o,d) note("W", o, d) end)
wtap(0xc0000000, 0xc00001ff, "ioreg", function(o,d) note("W", o, d) end)
local function rtap(a, b, name, key)
  taps[#taps+1] = mem:install_read_tap(a, b, name, function(o, d, m) note("R", key or o, d) end)
end
rtap(0x01400000, 0x0140ffff, "cmosr", 0x01400000)
rtap(0x01800000, 0x0181ffff, "palr", 0x01800000)
rtap(0x01c00000, 0x01ffffff, "ior")
rtap(0x01a00000, 0x01afffff, "dmar")
rtap(0x02000000, 0x05ffffff, "gfxr", 0x02000000)
rtap(0x00000000, 0x001fffff, "vramr", 0)
taps[#taps+1] = mem:install_write_tap(0x00000000, 0x001fffff, "vramw", function(o,d,m) note("W", 0, 0) end)

-- input script
local ports = manager.machine.ioport.ports
local function press(port, field, v) ports[port].fields[field]:set_value(v) end
local rnd = 12345
local function r(n) rnd = (rnd * 1103515245 + 12345) & 0x7fffffff; return (rnd >> 8) % n end
local moves = {"P1 Up","P1 Down","P1 Left","P1 Right"}
local total = tonumber(os.getenv("CENSUS_FRAMES") or "9000")
emu.register_frame_done(function()
  frames = frames + 1
  local f = frames
  local play = f > 1800
  if f % 1500 == 1850 % 1500 and play then press(":IN1", "Coin 1", 1) end
  if f % 1500 == 1860 % 1500 and play then press(":IN1", "Coin 1", 0) end
  if f % 1500 == 1900 % 1500 and play then press(":IN1", "P1 Start / Transform", 1) end
  if f % 1500 == 1910 % 1500 and play then press(":IN1", "P1 Start / Transform", 0) end
  if play and f % 20 == 0 then
    for _, m in ipairs(moves) do press(":IN0", m, 0) end
    press(":IN0", moves[r(4)+1], 1)
    press(":IN0", "P1 Fire", r(3) > 0 and 1 or 0)
    press(":IN0", "P1 Weapon", r(8) == 0 and 1 or 0)
  end
  if f % 600 == 0 then manager.machine.video:snapshot() end
  if f == total then
    local fh = io.open(out, "w")
    local keys = {}
    for k in pairs(acc) do keys[#keys+1] = k end
    table.sort(keys)
    for _, k in ipairs(keys) do
      local e = acc[k]; local v = {}
      for x in pairs(e.v) do v[#v+1] = string.format("%X", x) end
      fh:write(k, " n=", e.n, " f=", e.first, " v=", table.concat(v, ","), "\n")
    end
    fh:write("DMA")
    for k, v in pairs(dma.stat) do fh:write(" ", k, "=", v) end
    fh:write(string.format("\nSAG %08X %08X\nCMDS", dma.sag.min, dma.sag.max))
    for k, v in pairs(dma.cmd) do fh:write(" ", k, ":", v) end
    fh:write("\nPALS")
    for k in pairs(dma.pals) do fh:write(" ", k) end
    fh:write("\n")
    local i = 0
    for k in pairs(dma.neg) do i = i + 1; if i < 30 then fh:write("SHORT ", k, "\n") end end
    fh:close()
    manager.machine:exit()
  end
end)
