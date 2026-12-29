# Strike Force / Saurian Front on the Midway Wolf unit

A port of Midway's **Strike Force** (1991) and of its prototype, **Saurian Front** (1990), from the
Y-unit to the **Wolf unit** board (the one *Mortal Kombat 3* runs on; MAME driver `mk3`).

No game ROMs are in this repository. You supply your own, and the builder patches them. The
port's DCS sound ROMs are included, in `sound/`.

## Status

| | Strike Force | Saurian Front |
|---|---|---|
| Boots through a power-on board test | yes | yes |
| One and two player play, operator menu, CMOS | yes | yes, headless runs only |
| DCS sound and volume setting | yes | yes, checked by measurement, not by ear |
| 30,000-frame two-player soak | clean | not run (shorter runs clean) |

Tested in MAME with a timing model of the Wolf board. **It has never run on a physical board.**
Heavy scenes can drop to about half frame rate. The Windows build kit has not been run on Windows
by its author.

## ROMs you need

| Set (MAME name) | What it is |
|---|---|
| `mk3.zip` | *Mortal Kombat 3*, the board's own set: supplies everything the port does not replace |
| `strkforc.zip` | Strike Force, rev 1, 02/25/91 |
| `saurnfrnt.zip` | Saurian Front, prototype v5.0, 8/07/90 |

You need `mk3.zip` and at least one of the other two. Put them in `roms/` (or `~/mame/roms`, or
pass `--roms`). Chips are found by CRC, so file names do not matter and merged sets work.

## Building

### Linux

Needs Python 3, `g++`, [gsp-modern](https://github.com/Asure/gsp-modern) built in
`~/Projects/gsplnk` (or `GSPDIR`), and a MAME source tree (`MAME_SRC`, for its TMS34010
disassembler).

```
tools/build.py                  # lists the sets it found and asks which to build
tools/build.py --game saurnfrnt # or name one
```

| Result | Run with |
|---|---|
| `output/mk3.zip` (Strike Force) | `mame mk3 -rompath output` |
| `output/saurnfrnt/mk3.zip` (Saurian Front) | `mame mk3 -rompath output/saurnfrnt` |

### Windows

Copy your zips into the `roms` folder and run `build.bat`. The first run downloads a stand-alone
Python from python.org (checksum pinned); nothing is installed. The sets are written to `output`.

This has not been run on real Windows yet. The programs in `bin/` (assembler, linker,
disassembler) are built from the sources by `tools/mkwin.sh` on Linux with mingw-w64; their licences
and the assembler's source are in `bin/licenses/`. `tools/mkwin.sh DEST` also makes a small copy of
just what Windows needs.

### Sound

The DCS sound ROMs are in `sound/strkforc` and `sound/saurnfrnt`, and the builder uses them; there
is nothing to do. To make them again from your own game's sound ROMs:

```
export GAME=saurnfrnt           # leave unset for Strike Force
uv run --with numpy --with scipy python tools/sound/rip.py      # about 20 minutes, needs MAME
tools/sound/build.sh                                            # DCS compression, needs dosbox-x
uv run --with numpy --with scipy python tools/sound/verify.py   # plays every sound back
tools/build.py
```

The compression step uses the DOS DCS tools (`HENRY.EXE`, `PLBUILD.EXE` and friends). They are
third-party programs and are not included; `tools/sound/build.sh` says where it expects them.
Freshly made ROMs in `build/sound/` take precedence over `sound/`, and go into the Windows kit.

## Controls

| Wolf panel | Game |
|---|---|
| High Punch | Fire (also warps past the briefing) |
| Block | Weapon |
| High Kick | Weapon select |
| Start | Start / transform |
| Test button | Operator menu: press to open, press again to leave |
| Coin door volume buttons | Volume |

The operator menu gained a **Sound Volume** screen (joystick up and down). The level is kept in CMOS.

**DIP switches** go straight through to the game, so the operator menu's DIP screen shows them.
MAME labels them with Mortal Kombat 3's names, which are wrong here; MAME's factory setting gives
the game's defaults.

## How it works, and the tricks

The program is **binary patched, not reassembled**: the original image stays at its native
addresses (the Y-unit's program window is inside the Wolf's) and only hardware accesses are
redirected. New code (`wolf/*.asm`) sits below it in ROM.

- **Blits.** The Y-unit and DMA2 registers nearly match. Each blit is translated: source stride
  into width plus end skip, a negative stride into a hardware Y flip, X-flipped source and
  destination adjusted, and command ops DMA2 draws wrongly are rewritten.
- **Graphics ROM twice.** One copy has each pixel doubled into both nibbles, because the CPU reads
  graphics directly and expects the Y-unit's layout; one is packed 4 bpp and is what DMA2 draws from.
- **Code in RAM.** Wolf program ROM is half as fast, so the blit translation, the blit interrupt
  and the game's object sort and draw loops are copied to RAM at boot.
- **Page flips.** There is no autoerase, and DMA2 draws more slowly than the game expects. A page
  flip that is due is held for up to two vblanks while blits are still running.
- **A dropped-sprite bug.** A blit-done interrupt with nothing queued made the next queued object
  count as drawn, so parts of the scenery flickered. The handler now ignores an empty queue.
- **A silent-sound bug.** The DCS board drops anything sent within about 8 ms of a stop command,
  so the send queue waits a frame after one.
- **Push button for a toggle switch.** The Wolf's test input is momentary; the port latches it.
- **Sound conversion.** Every sound code is recorded from the original sound board, music is split
  into an intro and one loop, and only codes the game sends are encoded.
- **Palette, CMOS, protection, watchdog** are emulated or redirected: the palette through a shadow
  copied at vblank, and Strike Force's protection read in software.
- **Two games from one port.** The prototype is mostly the same code at other addresses.
  `tools/portmap.py` aligns the two disassemblies with addresses masked, which gave the table in
  `tools/games.py`. Every hooked instruction turned out identical. The real differences: DIP switch
  layout, one extra input port, no protection chip and a shorter operator menu.

`CLAUDE.md` has the detailed hardware notes; `findings.md` the reverse-engineering notes on the game.

## Testing

```
tools/run.sh [frames]                       # headless, scripted two-player input, snapshots in build/run/
ROMS=$PWD/output/saurnfrnt tools/run.sh
tools/build.py && mame mk3 -rompath output -window -autoboot_delay 0 -autoboot_script tools/planet.lua
```

`tools/run.sh` expects a MAME with a Wolf board timing model; `STOCK_EMU=1` runs without it, which
hides timing problems. `tools/planet.lua` starts a game on a chosen planet (Strike Force only,
`PLANET=2` is Xymox). A forced start leaves the game at level 1, where some planets' enemy waves
never end and only the time limit clears them; that happens on the arcade original too.

## Revision history

- **2026-03-18** Disassembly, annotated boot code and reverse-engineering notes of the Y-unit game.
- **2026-12-28** Wolf port boots and plays: hardware patches, DMA2 translation, code in RAM.
  DCS sound, volume setting stored in CMOS, power-on board test (RAM, colour and video RAM, ROM
  sums, sound board).
- **2026-12-29**
  - Test button latches; dropped-sprite flicker fixed; volume control, menu sound and DIP switches fixed.
  - Builder reads your own ROM sets by CRC and bundles none.
  - Saurian Front prototype supported, with its own sound.
  - Windows build kit with stand-alone Python; results go to `output/`.

## Legal

Strike Force and Saurian Front are the property of their rights holders. This repository holds
patching tools, original code and the converted DCS sound ROMs, whose audio was recorded from the
original games. Do not commit game ROMs or built ROM sets, and do not redistribute them or the
sound ROMs.
