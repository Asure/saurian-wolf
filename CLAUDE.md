# Saurian Front -> Midway Wolf unit port

Goal: run the game on a Wolf unit PCB (MAME `mk3` driver), obeying real hardware limits.

## Rules

- Target the Wolf board, not the emulator. Obey DMA2 limits; never rely on MAME leniency.
- Test with **hwmame** (`~/Projects/hwmame`, binary `~/Projects/mame-0287/mk2hw`), set `mk3`.
  Stock MAME (`/usr/games/mame`, 0.264) `strkforc` is the reference for the original game.
- Check claude-mem first for Wolf porting questions (carn-wolf, narcwolf, smashwolf solved most of them).
- No autoerase on Wolf: the game must clear/flip pages itself.
- Inputs, watchdog and sound must work. Only encode sound codes the game really sends.
- Never commit MK3 ROMs or built ROM images (`build/` and `output/` are ignored). The one exception
  is our DCS sound ROMs in `sound/<game>/`.

## Approach: binary patch, not reassembly

A linear-sweep disassembly of the program (`build/dasm/`, made by the builder) is not reassemblable. The port keeps the original
program image at its native addresses and patches only hardware accesses. New code is in `wolf/*.asm`,
assembled with `~/Projects/gsplnk/gspa`, placed below the game in Wolf program ROM.

## Findings (verified 2026-12-28)

### The ROMs
- The dumps this work started from are byte-identical to MAME **`strkforc`** (Strike Force rev 1, 02/25/91),
  not `saurnfrnt` (the v5.0 prototype). `ROM_ORIG.bin` = u105 (even) + u89 (odd), 256 KB,
  maps to `FFE00000-FFFFFFFF`. Wolf program ROM is `FF800000-FFFFFFFF`, so the game stays in place
  and `FF800000-FFDFFFFF` is free.
- Same CPU (TMS34010; 48 MHz Y, 50 MHz Wolf), same 506x289 @ 8 MHz frame.
- Y RAM ends at `010FFFFF`; Wolf RAM runs to `013FFFFF`. Port variables live at `01200000`.

### Video
- The game page-flips itself: DPYSTRT `E00C`/`F00C` (routine `FFE2F570`).
- It never enables autoerase (every SYSCTRL write has bit 4 set). It clears with shift-register
  transfers (`FFE2EF80`, DPYCTL bit 11) and DMA constant fills (rows 510/511). All work on Wolf.
- Split display interrupt already present: DPYINT alternates `114h` (vblank) and `DCh`.
- Wolf needs only new horizontal timing in the init table at `FFE2EDC0`
  (HESYNC 2Bh, HEBLNK 65h, HSBLNK 1F5h, HTOTAL 1F9h). Vertical and DPYCTL are unchanged.

### DMA (Y `01A80000` -> Wolf DMA2 `01A00000`, mirrored at `01A80000`)
- Registers at +20h..+90h are identical. Y +00 = command, +10 = row skip.
  Wolf +00 = LRSKIP, +10 = command, +A0/+B0 = X/Y scale (100h), +C0/+D0 clip, +F0 config.
- Command: keep bits 0-4; bits 8-15 written by the game are junk on Y and must be masked.
- Y source stride `S = (rowskip + w + 3) & ~3`, X flip `(rowskip - w + 3) & ~3` (pixels).
  Census of 760k blits: either `S >= w`, or `S <= -w` with command bit 5 set (vertical flip by
  negative stride). DMA2: WIDTH = |S|, LRSKIP (end skip) = |S| - w, bit 5 = hardware Y flip.
- Y X-flip: source starts at `SAG - (w-1)*8`, destination at `x+w-1`.
- The game clips itself: x, y never negative, y+h <= 512 bar rare cases (20 of 3.5M blits on Skarro, max 553).
- Command op `0Ah/0Bh` (non-zero constant + write) draws wrong on real DMA2; emit `08h/09h`.
- DMA-done is X1 on both (ISR `FFE00000`, queue B13..B12, 10 words per record in Y order).

### Graphics ROM
- 4 bpp on Y; DMA addresses it as 1 byte per pixel from `02000000`.
- Wolf ROM byte `0`: each pixel `p` stored as `p*11h` (3 MB). The CPU reads gfx ROM directly and
  expects this nibble replication, so addresses and data match Y exactly.
- Wolf ROM byte `400000h`: the same pixels packed 4 bpp (1.5 MB), used as the DMA source
  (bpp = 4), so VRAM holds `p` exactly as on Y.

### Palette
- Y: 256 pens at `01800000 + pen*10h`, pen = `(palreg & F0h) | pixel`. xRGB555.
- Wolf: index = `bank<<8 | pix`. Palette register = `bank<<8 | bank`, `bank = (palreg & F0h)>>4`
  (CPU VRAM writes use the low byte for even pixels, high byte for odd).
- The game writes a 256-word shadow in RAM; changed pens are copied to Wolf colour RAM at vblank.

### I/O
| Y | Wolf |
|---|---|
| `01C00000` players | `0187FF80` IN0, same bits |
| `01C00010` coins/start | `0187FFB0` IN2, same bits except coin4 (Y bit 9, Wolf bit 8) |
| `01C00030` DIPs (`01C00038` = bank 2) | `0187FFA0`, passed bit for bit: bits 0 and 15 swap (test switch), bits 1, 7, 9 invert (so MK3's factory setting reads as all off). MAME shows MK3's names for them |
| `01C00060` protection / CMOS enable | emulated in software (write `500h` -> result = `[10A4390h]<<4`) |
| `01F00000` control (bit 5 video bank, bits 6-7 CMOS page, bits 0-1 watchdog) | `01B00000` bit 11 video bank |
| `01E00000` CVSD sound | DCS calls: data `01680000`, handshake `0187FFC0` (see Sound) |
| `01400000` CMOS, 4 pages | linear `01400000 + page*10000h`; write `01480000` before each write |
| watchdog | write `0187FFB0` |
| sound reset | `0187FF90` bit 4 (pulse 30h then 20h) |

## Boot and board test (`wolf/test.asm`)

- Every power-on and reset: INTENB/DMACTRL off, SYSCTRL, then VMUX (MK3's order), sound reset, DMA2,
  then the test, then the game. About 14 s to the game, mostly ROM checksums.
- Tests DRAM (then clears all of it), colour RAM, VRAM (both banks), U54/U63 and U126-U133 sums
  (written to `FFDFFF00` by build.py), one spare CMOS word `01450010h`, and the DCS report.
  A failure waits for 1 Player Start; bad DRAM stops on a red screen.
- The DCS board sends `79h` and its status without waiting: a late reader only finds the status.
- With VMUX written before SYSCTRL, a soft reset under mk2hw's board match stopped the CPU for good
  (watchdog loop; in a window the emulator died with a divide error). Keep this order.
- The original's own power-up test (`FFF7F380`) is Y-unit hardware code and stays skipped.

## Sound (DCS)

- Original: Williams CVSD board, ROMs `GFX/sfu4,u19,u20`. A call is latch `FDcc` then `FFcc`; bit 8 low resets.
- DCS playlist number = the game's code. `wsnd` queues calls; the vblank handler waits for the board's
  boot report (`79h`, status), then about 1.5 s, sends the volume and drains the queue.
- Codes: `00` stop all, `7D` stop speech, `7F` stop FM effects; `20-2F`+`60-6F` are one 16-step music
  fade (port sends `55ABh, [v,~v]`, table `musvol`); `9E 9F D8 FF` do nothing audible.
- Used codes are computed from the ROM by `tools/sound/gen.py` (`used_codes`): tables that are pointed
  at, plus the menu's test lists. 16 audible codes are never sent (incl. tune `0E`, 300 s loop `E5`).
- The board drops a call that follows a stop (`00`, `7D`, `7F`) within 8 ms: the queue holds until
  the second vblank after one (`V_SHOLD`). Without it the volume screen and new tunes were silent.
- Tracks: 0 music, 1 speech, 2-4 FM effects (the game tables' channel 0, 1, 3), 5 stops.
- Music is stored as intro + one loop (loop points from the YM2151 writes). Splicing repeats inside
  the tunes would save under 4% more: not done.
- Effects with a lot of energy above 8 kHz need `-vb126` (`BRIGHT` in gen.py) or HENRY drops the top.
- ROM use 3.46 of 3.97 MB.
- Volume: CMOS word `01450000h` = `[~v,v]`, default `C0h`, 32 levels. Set on the operator menu's
  SOUND VOLUME screen (added before the switch test) or with the coin-door buttons.

## Two games, no bundled ROMs

- `tools/romsets.py` finds `strkforc` / `saurnfrnt` chips by CRC in `ROM/`, `GFX/`, `~/mame/roms`
  (or `--roms`). Never read game data from anywhere else, and never ship ROMs.
- The builder disassembles the user's program (`tools/dasm34010`, needs g++ and `MAME_SRC`).
- Per-game addresses are all in `tools/games.py` (-> `game.inc`); `tools/portmap.py` maps
  Strike Force addresses to the prototype. The hooked instructions are identical in both.
- Prototype differences: DIP layout (test = bit 14, 1 = on; bit 15 = free play), reads unused port
  `01C00020`, no protection read, 7 menu screens with no sound tests (own heading, `wtitle`).
- Sound tools take `GAME=saurnfrnt` (-> `build/sound/saurnfrnt/`). `rip.py` records the prototype's
  sound ROMs on the `strkforc` driver (same CVSD board). PLBUILD leaves `U5` unused there: build.sh
  pads it.
- Windows: `build.bat` (root, CRLF) uses the committed `bin/*.exe`; after changing gsplnk or the
  disassembler, rebuild them with `tools/mkwin.sh` and copy `bin/` back.
- Windows kit: `tools/mkwin.sh /mnt/d/saurwin` (embeddable Python fetched by `build.bat`; includes
  our DCS ROMs from `build/sound/`, no game ROMs). Windows interop is off in WSL: run it by hand.
- Output: `output/mk3.zip` (Strike Force), `output/saurnfrnt/mk3.zip` (work files stay in `build/`);
  run the latter with `ROMS=$PWD/output/saurnfrnt tools/run.sh`.

## Build and test

```
tools/build.py            # asks which found set to build (--yes, --game); needs ~/Projects/gsplnk and a stock mk3.zip
tools/sound/rip.py        # (uv run --with numpy --with scipy python ...) original board -> build/sound/rip, ~20 min
tools/sound/build.sh      # DCS U2-U5 -> build/sound/dcs (dosbox-x, HENRY/PLBUILD from carn-wolf); then build.py
tools/sound/verify.py     # every playlist, stop and fade step on the DCS board (uv run --with numpy --with scipy python ...)
tools/run.sh [frames]     # headless mk2hw with the Wolf board match; snapshots + logs in build/run/
STOCK_EMU=1 tools/run.sh  # without the board match (hides timing problems)
PCPROF=file tools/run.sh  # board-timed PC histogram
```

Env for run.sh: `SCRIPT=` another Lua driver, `SNAP_EVERY=`, `EMUOPTS=`. Never open MAME windows from scripts
(`SDL_VIDEODRIVER=dummy`). `tools/census.lua` lists the original's hardware accesses (stock MAME, `strkforc`).

## Port layout

- `wolf/port.asm`, `wolf/equ.inc`: support code. `tools/build.py`: patches + per-site stubs + gfx ROMs + zip.
- Section `fast` (blit translation, DMA ISR, launch hooks) is stored at `FF900000` and runs at `01210000`;
  copies of the game's object sort (`FFE03D00`) and object draw loop (`FFE00140`) run at `01218000`/`01219000`.
  RAM code is what brings the game near full speed: ROM fetches are twice as slow.
- Port variables `01200000+` (register shadow, palette shadow).

## Test button and blit queue

- The Y-unit test switch is a toggle; Wolf's (IN2 bit 4) is a push button. `stest` latches it into
  `V_TEST`, which the switch stub shows the game: press to open the menu, press again to leave.
- The blit-done handler must not pop an empty queue (`wisr` checks `B13 > B12`). The original does not
  check; here a stray interrupt made `B13` pass `B12`, and the next queued object was never drawn
  (seen as tiles of Xymox's bottom strip flickering; gone without wait states, so timing dependent).
- A forced start runs at level 1 (`010A9050`), so a spawner's wave base (`level >> 2`) can be 0 and
  its `DSJ` loop never ends: the planet only clears at the time limit (`01071DC0` = `2A30h`). Seen on
  Skarro in both the port and `strkforc` with `tools/planet.lua`; not a port bug.
- To force a planet for testing, answer the game's read of `FFE75FC0` (2 = Xymox) from a Lua read
  tap, only for PC `FFF76xxx-FFF77xxx`: changing ROM bytes fails the board test.

## Board behaviour that bit us (all reproduced by the mk2hw board match, none by stock MAME)

- One `0` written to a running blit leaves DMACTRL busy until a second `0`: always write two.
- The blitter is held in vertical blank (lines 274-20) and draws more slowly than the game expects. The
  display interrupt aborts unfinished drawing at a page flip, so `wflip` holds a due flip up to 2 vblanks.
- `FFE0A260` waits for vblank by sorting objects in a loop: PC samples in `FFE03Dxx` are partly idle time.
- Input ports on the mk3 driver: `0187FFA0` = DIPs, `0187FFB0` = coins/start (read).
- Palette RAM repeats every 256 pens and the game computes addresses in the mirrors.

## Status (2026-12-28)

Boots through the board test, survives reset, attract, 1/2 player play, operator menu, CMOS persistence, DCS sound and volume: OK;
30,000-frame soak clean.
Open: heavy scenes drop to about half frame rate; never run on a physical board; sound checked by
measurement, not listened to; P1/P2 buttons only exercised by random input, not checked one by one.

See `findings.md` for the original game's address map (the annotated `ASM/MAIN.ASM` it mentions is
not published: it is derived from the ROMs).

Button map (Wolf panel -> game): High Punch = Fire, Block = Weapon, High Kick = Weapon Select.
