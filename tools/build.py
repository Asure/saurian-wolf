#!/usr/bin/env python3
"""Build the Wolf-unit port of Strike Force / Saurian Front as a MAME mk3 set.

usage: tools/build.py [--roms DIR|zip ...] [--game SET] [--yes] [--stock mk3.zip] [--out output]

No game ROMs are bundled: your own sets are found by CRC (tools/romsets.py) in
--roms (default roms/ and ~/mame/roms), and you are asked what to build.

Needs gspa/gsplnk (GSPDIR, default ~/Projects/gsplnk) and a stock mk3.zip.  The
DCS sound ROMs come from tools/sound/build.sh if it has run, else from mk3.zip.
"""
import argparse, collections, os, re, struct, subprocess, sys, zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import romsets
from games import GAMES, SYMBOLS, game_inc, title_inc

ROOT = Path(__file__).resolve().parent.parent
# the Windows kit carries its tools in bin/
BIN = ROOT / "bin"
EXE = ".exe" if os.name == "nt" else ""
GSPDIR = Path(os.environ.get("GSPDIR", BIN if (BIN / ("gspa" + EXE)).exists() else "~/Projects/gsplnk")).expanduser()

PRG_BASE = 0xFF800000          # Wolf program ROM, bit address
GAME_BASE = 0xFFE00000         # the original program image
YD = 0x01200000
V_YCTL, V_SND, V_PROTW, V_TMP, V_PAL = 0x01200100, 0x01200140, 0x01200180, 0x01200200, 0x01201000
DMACTRL = 0x01A00010
FASTROM, FASTRAM, FASTBYTES = 0xFF900000, 0x01210000, 0x1000   # equ.inc

ROMSUMS = 0xFFDFFF00           # expected chip sums for wolf/test.asm
LINE = re.compile(r"^([0-9A-F]{8}): ((?:[0-9A-F]{4} )+)\s+(\S+)\s*(.*)$")
ABS = re.compile(r"@([0-9A-F]{6,8})h")


def dasm_tool():
    """The TMS34010 disassembler, built from MAME's on first use."""
    if (BIN / ("dasm34010" + EXE)).exists():
        return BIN / ("dasm34010" + EXE)
    exe = ROOT / ("build/dasm/dasm34010" + EXE)
    if not exe.exists():
        mame = Path(os.environ.get("MAME_SRC", "~/Projects/mame-0287/src")).expanduser()
        here = ROOT / "tools/dasm34010"
        exe.parent.mkdir(parents=True, exist_ok=True)
        srcs = [here / "main.cpp", mame / "devices/cpu/tms34010/34010dsm.cpp",
                mame / "lib/util/disasmintf.cpp", mame / "lib/util/strformat.cpp"]
        r = subprocess.run(["g++", "-std=c++20", "-O1", "-I", here, "-I", mame / "lib/util", "-I", mame / "osd",
                            "-I", mame / "devices/cpu/tms34010", *srcs, "-o", exe], capture_output=True, text=True)
        if r.returncode:
            sys.exit("cannot build the disassembler (set MAME_SRC):\n" + r.stderr)
    return exe


def disassembly(program):
    """Disassemble the user's program -> [(address, words, mnemonic, operands)]"""
    d = ROOT / "build/dasm"
    exe = dasm_tool()
    d.mkdir(parents=True, exist_ok=True)
    (d / "program.bin").write_bytes(program)
    text = subprocess.run([exe, d / "program.bin"], capture_output=True, text=True, check=True).stdout
    ins = []
    for line in text.split("\n"):
        m = LINE.match(line.rstrip())
        if m:
            a, w, mn, ops = m.groups()
            ins.append((int(a, 16), [int(x, 16) for x in w.split()], mn, ops.strip()))
    return ins


class Image:
    def __init__(self, program):
        self.data = bytearray(program)
        self.done = {}

    def off(self, addr):
        o = (addr - GAME_BASE) // 8
        assert 0 <= o < len(self.data), hex(addr)
        return o

    def word(self, addr):
        return struct.unpack_from("<H", self.data, self.off(addr))[0]

    def put(self, addr, words):
        for i, w in enumerate(words):
            a = addr + 16 * i
            assert a not in self.done, "patched twice: %08X" % a
            self.done[a] = w
            struct.pack_into("<H", self.data, self.off(a), w)


def long_words(v):
    return [v & 0xFFFF, v >> 16]


# ---------------------------------------------------------------- site scan
def scan(ins, game):
    """-> operand patches [(addr, instr words, new 32-bit)], stub calls [(addr, stub asm)]"""
    opnds, stubs = [], []

    def opnd(a, w, v):
        opnds.append((a, w, v))

    def stub(a, w, body):
        assert len(w) == 3, "%08X: call needs a 3-word instruction" % a
        stubs.append((a, w, body))

    def write_stub(a, w, reg, field, target, handler):
        stub(a, w, ["\tMOVE\t%s,@0%08Xh,%s" % (reg, target, field),
                    "\tCALLA\t%s" % handler, "\tRETS"])

    slot = [0]

    def read_stub(a, w, reg, field, compute):
        t = V_TMP + 32 * slot[0]
        slot[0] += 1
        assert t < V_PAL
        stub(a, w, ["\tPUSHST", "\tMMTM\tSP,A0,A1", "\tSETF\t16,0,0", "\tSETF\t32,0,1"]
             + compute +
             ["\tMOVE\tA0,@0%08Xh,1" % t, "\tMMFM\tSP,A0,A1", "\tPOPST",
              "\tMOVE\t@0%08Xh,%s,%s" % (t, reg, field), "\tRETS"])

    in1 = ["\tMOVE\t@INPUTS2,A1,0", "\tMOVE\tA1,A0", "\tANDI\t100h,A0", "\tSLL\t1,A0",
           "\tANDI\t0FFh,A1", "\tORI\t0FD10h,A1", "\tOR\tA0,A1"]
    # The Wolf's DIP switches go to the game bit for bit, except that bits 0 and
    # 15 swap (test switch).  MK3's factory setting (bits 1, 7, 9 on) is read
    # as Strike Force's (all off).  V_TEST is the latched test button.
    dips = ["\tMOVE\t@DIPSW,A0,0", "\tXORI\t0282h,A0",
            "\tMOVE\tA0,A1", "\tSRL\t15,A1", "\tXOR\tA0,A1", "\tANDI\t1,A1",
            "\tXOR\tA1,A0", "\tSLL\t15,A1", "\tXOR\tA1,A0",
            "\tMOVE\t@V_TEST,A1,0", "\tSLL\t15,A1", "\tANDN\tA1,A0", "\tANDI\t0FFFFh,A0"]
    ports = {
        0x01C00000: in1 + ["\tSLL\t16,A1", "\tMOVE\t@SWITCH,A0,0", "\tOR\tA1,A0"],
        0x01C00010: in1 + ["\tMOVE\tA1,A0"],
        0x01C00020: ["\tMOVI\t0FFFFh,A0"],       # unused inputs (prototype reads them)
        0x01C00030: dips,
        0x01C00038: dips + ["\tSRL\t8,A0"],         # bank 2, read on its own
    }
    if game["index"]:
        # The prototype's switches: bits 1-13 as Strike Force's but coinage
        # reads 36h by default; bit 14 = test switch, 1 = on; bit 15 = free
        # play, 1 = on.  Wolf bit 15 -> coin meter, bit 14 off -> free play.
        dips = ["\tMMTM\tSP,A2", "\tMOVE\t@DIPSW,A1,0", "\tXORI\t0282h,A1",
                "\tMOVE\tA1,A0", "\tANDI\t3FFEh,A0", "\tXORI\t0900h,A0",
                "\tMOVE\tA1,A2", "\tSRL\t15,A2", "\tANDI\t1,A2", "\tOR\tA2,A0",     # coin meter
                "\tMOVE\tA1,A2", "\tNOT\tA2", "\tANDI\t4000h,A2", "\tSLL\t1,A2",
                "\tOR\tA2,A0",                                                  # free play
                "\tNOT\tA1", "\tANDI\t1,A1", "\tMOVE\t@V_TEST,A2,0", "\tOR\tA2,A1",
                "\tSLL\t14,A1", "\tOR\tA1,A0",                                     # test
                "\tMMFM\tSP,A2"]
        ports[0x01C00030] = dips
        ports[0x01C00038] = dips + ["\tSRL\t8,A0"]
    busy = ["\tMOVE\t@DMACTRL,A0,0", "\tMOVE\tA0,A1", "\tSLL\t16,A1", "\tOR\tA1,A0"]

    # The star loop drives its blits through register pointers: aim them at DMA2.
    stars = dict(zip(game["stars"], [0x01A00040, 0x01A00060, 0x01A00050, 0x01A00090,
                                     0x0000C00C, DMACTRL, 0x01A00000, 0x01A00070]))
    for a, w, mn, ops in ins:
        if a in stars:
            opnds.append((a, w, stars[a]))

    skip, pal_addi = game["skip"], game["pal_addi"]

    for a, w, mn, ops in ins:
        if a < GAME_BASE or any(lo <= a < hi for lo, hi in skip):
            continue
        if a in stars:
            continue
        args = [x.strip() for x in ops.split(",")]
        m = ABS.search(ops)
        if mn in ("MOVE", "MOVB") and m:
            v = int(m.group(1), 16)
            write = args[1].startswith("@") if len(args) > 1 else False
            field = args[2] if len(args) > 2 else "0"
            reg = args[0] if write else args[1]
            if 0x01A80000 <= v < 0x01A80100:
                assert mn == "MOVE"
                off = v & 0xFF
                if write and off == 0:
                    write_stub(a, w, reg, field, YD, "wdma_go")
                elif write and off == 0x80:
                    write_stub(a, w, reg, field, YD + 0x80, "wpalreg")
                elif write:
                    opnd(a, w, YD + off)
                elif off == 0 and field == "1":
                    read_stub(a, w, reg, field, busy)
                else:
                    assert off == 0, "%08X %s" % (a, ops)
                    opnd(a, w, DMACTRL)
            elif 0x01810000 <= v < 0x01820000:
                opnd(a, w, V_PAL + (v & 0xFFF))
            elif v == 0x01C00060:
                if write:
                    opnd(a, w, V_PROTW)
                else:
                    assert reg == "A0" and field == "0"
                    stubs.append((a, w, None))          # CALLA wprot_rd
            elif v in ports:
                assert not write
                read_stub(a, w, reg, field, ports[v])
            elif v == 0x01E00000:
                assert write
                write_stub(a, w, reg, field, V_SND, "wsnd")
            elif v == 0x01F00000:
                assert write
                write_stub(a, w, reg, field, V_YCTL, "wctl_apply")
            elif 0x01400000 <= v < 0x02000000:
                raise SystemExit("unhandled %08X: %s %s" % (a, mn, ops))
        elif a in pal_addi:
            # "ADDI 181F000h,Ax" on a computed offset.  Palette RAM repeats
            # every 256 pens and offsets can be negative: fold into the shadow.
            stub(a, w, ["\tANDI\t0FF0h,%s" % pal_addi[a], "\tADDI\t0%08Xh,%s" % (V_PAL, pal_addi[a]), "\tRETS"])
        elif mn in ("MOVI", "ADDI"):
            h = re.match(r"([0-9A-F]+)h$", args[0])
            if not h:
                continue
            v = int(h.group(1), 16)
            if 0x01A80000 <= v < 0x01A80100:
                opnd(a, w, DMACTRL if a == game["dmactrl_imm"] else YD + (v & 0xFF))
            elif v == 0x0181F000:
                opnd(a, w, V_PAL)
    return opnds, stubs


# ---------------------------------------------------------------- assemble
def assemble(out, stubs, name, game):
    gen = ['\t.title\t"generated site stubs"', '\t.include "equ.inc"',
           "\t.ref\twdma_go,wpalreg,wctl_apply,wsnd"]
    gen += ["\t.def\tg%d" % i for i, s in enumerate(stubs) if s[2]]
    gen.append("\t.text")
    for i, (a, _, body) in enumerate(stubs):
        if body:
            gen += ["g%d:\t\t\t\t; %08X" % (i, a)] + body
    gen.append("\t.end")
    (out / "game.inc").write_text(game_inc(name))
    (out / "title.inc").write_text(title_inc(name))
    menu = game["menu"]
    screens = ["0%08Xh" % a for a in menu]
    screens.insert(len(menu) - game["menu_tail"], "wvolscr")
    (out / "menu.inc").write_text("wmenutab:\n" + "".join("\t.long\t%s\n" % a for a in screens))
    (out / "gen.asm").write_text("\n".join(gen) + "\n")
    for f in ("port.asm", "test.asm", "font.inc", "equ.inc"):
        (out / f).write_bytes((ROOT / "wolf" / f).read_bytes())
    (out / "wolf.cmd").write_text(
        "-e wolf_boot\n-o wolf.out\n-m wolf.map\nport.obj\ntest.obj\ngen.obj\n"
        "MEMORY\n{\n\tFRAM : org = 0x01210000, len = 0x8000\n\tROM : org = 0xFF800000, len = 0x100000\n}\n"
        "SECTIONS\n{\n\tfast: {} > FRAM\n\t.text: {} > ROM\n}\n")
    for name in ("port", "test", "gen"):
        r = subprocess.run([GSPDIR / ("gspa" + EXE), "-v10", name + ".asm", name + ".obj"],
                           cwd=out, capture_output=True, text=True)
        if r.returncode or "0 Errors" not in r.stdout + r.stderr and re.search(r"[1-9]\d* Error", r.stdout + r.stderr):
            sys.exit(r.stdout + r.stderr)
        print(name, (r.stdout + r.stderr).strip().splitlines()[-1])
    r = subprocess.run([GSPDIR / ("gsplnk" + EXE), "wolf.cmd"], cwd=out, capture_output=True, text=True)
    if r.returncode:
        sys.exit(r.stdout + r.stderr)


def read_coff(path):
    """-> {symbol: address}, [(bit address, bytes)] for the initialised sections"""
    d = path.read_bytes()
    nsec = struct.unpack_from("<H", d, 2)[0]
    symptr, nsym = struct.unpack_from("<II", d, 8)
    opt = struct.unpack_from("<H", d, 16)[0]
    secs = []
    for i in range(nsec):
        o = 20 + opt + i * 40
        vaddr, size, ptr = struct.unpack_from("<III", d, o + 12)
        if size and ptr:
            secs.append((vaddr, d[ptr:ptr + size // 8]))
    strtab = symptr + nsym * 18
    syms, i = {}, 0
    while i < nsym:
        e = d[symptr + i * 18:symptr + i * 18 + 18]
        if e[:4] == b"\0\0\0\0":
            o = strtab + struct.unpack_from("<I", e, 4)[0]
            name = d[o:d.index(b"\0", o)]
        else:
            name = e[:8].rstrip(b"\0")
        syms[name.decode()] = struct.unpack_from("<I", e, 8)[0]
        i += 1 + e[17]
    return syms, secs


# ---------------------------------------------------------------- patch
def patch(img, ins, opnds, stubs, sym, game):
    """-> [(RAM address, bytes)] of game code to be copied there at boot"""
    by_addr = {a: w for a, w, _, _ in ins}

    def check(a, words):
        for i, w in enumerate(words):
            assert img.word(a + 16 * i) == w, "ROM differs from game.asm at %08X" % (a + 16 * i)

    def jump(a, label, nwords, opcode=0xC080):
        target = sym[label] if isinstance(label, str) else label
        img.put(a, [opcode] + long_words(target) + [0x0300] * (nwords - 3))

    for a, w, v in opnds:
        check(a, w)
        assert len(w) >= 3
        img.put(a + 16 * (len(w) - 2), long_words(v))
    for i, (a, w, body) in enumerate(stubs):
        check(a, w)
        jump(a, "g%d" % i if body else "wprot_rd", 3, 0x0D5F)

    hooks, game_ram = game["hooks"], game["game_ram"]
    # nothing may jump into the middle of a replaced run
    targets = set()
    for a, w, mn, ops in ins:
        if mn.startswith(("J", "CALL", "DSJ")):
            for h in re.findall(r"\b(FF[0-9A-F]{6})h", ops):
                targets.add(int(h, 16))
    for a, n, label, call in hooks:
        inside = [t for t in targets if a < t < a + 16 * n]
        assert not inside, "%08X: branch into patched run %s" % (a, [hex(t) for t in inside])
        jump(a, label, n, 0x0D5F if call else 0xC080)

    # Hot game code runs from RAM as well (Wolf program ROM is twice as slow,
    # and the per-blit interrupt keeps pushing it out of the cache).  These
    # blocks only branch relatively within themselves, so a copy needs only its
    # entry points redirected.  Copied after the patches above.
    ram = []
    for lo, hi, dest in game_ram:
        ram.append((dest, bytes(img.data[img.off(lo):img.off(lo) + (hi - lo) // 8])))
    assert game_ram[1][2] + 0xFFE007B0 - game_ram[1][0] == 0x01219670   # equ.inc G_NEXTOBJ
    sort_lo, _, sort_ram = game_ram[0]
    launch_lo, launch_hi, launch_ram = game_ram[1]
    jump(sort_lo, sort_ram, 3)
    jump(0xFFE007B0, launch_ram + 0xFFE007B0 - launch_lo, len(by_addr[0xFFE007B0]))
    for a, w, mn, ops in ins:           # "MOVI label,B5 ... JUMP B5" into the block
        m = re.match(r"(FFE[0-9A-F]{5})h,B5$", ops)
        if mn == "MOVI" and m and launch_lo <= int(m.group(1), 16) < launch_hi:
            check(a, w)
            img.put(a + 16 * (len(w) - 2), long_words(launch_ram + int(m.group(1), 16) - launch_lo))

    # cold boot: skip the Y-unit ROM/RAM self test
    test_from, test_to = game["selftest"]
    check(test_from, by_addr[test_from])
    jump(test_from, test_to, 3)
    # reset vector -> board init first
    check(game["reset_stub"], by_addr[game["reset_stub"]])
    jump(game["reset_stub"], "wolf_boot", 3)
    # operator menu: one more screen, from our copy of the game's table
    n, a = len(game["menu"]), game["menu_cmpi"]
    check(a, [0x0B40, ~n & 0xFFFF])          # CMPI n,A0
    img.put(a + 16, [~(n + 1) & 0xFFFF])
    a = game["menu_addi"]
    check(a, by_addr[a])
    assert by_addr[a][0] == 0x0B20          # ADDI table,A0
    img.put(a + 16, long_words(sym["wmenutab"]))
    # horizontal video timing (8 MHz pixel clock, Wolf counts pixels)
    vidtab = SYMBOLS["VIDTAB"][game["index"]]
    for i, (old, new) in enumerate([(0x15, 0x2B), (0x2D, 0x65), (0xF5, 0x1F5), (0xFC, 0x1F9)]):
        check(vidtab + 16 * i, [old])
        img.put(vidtab + 16 * i, [new])
    return ram


# ---------------------------------------------------------------- graphics
def graphics(chips):
    """-> 8 MB graphics image: nibble-replicated copy at 0, packed 4bpp at 400000h"""
    region = bytearray(0x400000)
    for name, off in romsets.GFX:
        region[off:off + len(chips[name])] = chips[name]
    npix = 0xC0000 * 4
    pix = bytearray(npix)
    for k in range(4):                      # as MAME init_gfxrom(4)
        lo = bytes((b >> (2 * k)) & 3 for b in region[0:0xC0000])
        hi = bytes(((b >> (2 * k)) & 3) << 2 for b in region[0x200000:0x2C0000])
        pix[k::4] = bytes(x | y for x, y in zip(lo, hi))
    rep = bytes(p * 0x11 for p in range(16)) + bytes(240)
    gfx = bytearray(0x800000)
    gfx[0:npix] = bytes(pix).translate(rep)
    gfx[0x400000:0x400000 + npix // 2] = bytes(a | (b << 4) for a, b in zip(pix[0::2], pix[1::2]))
    return bytes(gfx)


def choose(args):
    """Report the sets found and return the one to build."""
    paths = args.roms or romsets.SEARCH
    found = romsets.find(paths)
    ready = []
    for name, (chips, missing) in found.items():
        info = romsets.SETS[name]
        if missing:
            state = "incomplete, missing " + " ".join(missing)
        elif not info["buildable"]:
            state = "found (all CRCs match), but the port does not support it yet"
        else:
            state = "found (all CRCs match)"
            ready.append(name)
        print("%s [%s]: %s" % (info["title"], name, state))
    if not found:
        sys.exit("no Strike Force or Saurian Front ROMs in %s" % ", ".join(map(str, paths)))
    if args.game:
        if args.game not in ready:
            sys.exit("%s cannot be built" % args.game)
        return args.game, found[args.game][0]
    for name in ready:
        if args.yes or (sys.stdin.isatty()
                        and input("Build %s? [Y/n] " % romsets.SETS[name]["title"]).strip().lower() in ("", "y", "yes")):
            return name, found[name][0]
    sys.exit("nothing built" + ("" if sys.stdin.isatty() or not ready else ": use --yes or --game"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--roms", nargs="+", help="folders or zips holding your ROM sets")
    ap.add_argument("--game", choices=sorted(romsets.SETS))
    ap.add_argument("--yes", action="store_true", help="build without asking")
    ap.add_argument("--stock", help="your mk3.zip (default: found beside your other ROMs)")
    ap.add_argument("--out", default=str(ROOT / "output"), help="where mk3.zip goes")
    args = ap.parse_args()
    if not args.stock:
        places = [Path(p) for p in (args.roms or romsets.SEARCH)]
        args.stock = next((p / "mk3.zip" for p in places if (p / "mk3.zip").is_file()), None)
        if not args.stock:
            sys.exit("mk3.zip (Mortal Kombat 3, the board's set) not found in %s" % ", ".join(map(str, places)))
    game, rom_chips = choose(args)
    out, dest = ROOT / "build", Path(args.out).resolve()     # work files, result
    if game != "strkforc":
        out, dest = out / game, dest / game
    spec = GAMES[game]
    out.mkdir(parents=True, exist_ok=True)
    dest.mkdir(parents=True, exist_ok=True)

    program = romsets.program(rom_chips)
    ins = disassembly(program)
    img = Image(program)
    opnds, stubs = scan(ins, spec)
    print("%d operand patches, %d call sites" % (len(opnds), len(stubs)))
    assemble(out, stubs, game, spec)
    sym, secs = read_coff(out / "wolf.out")
    ram = patch(img, ins, opnds, stubs, sym, spec)

    prg = bytearray(b"\xff" * 0x100000)
    top = 0
    for vaddr, data in secs + ram:
        if vaddr in [d for _, _, d in spec["game_ram"]]:
            vaddr += FASTROM - FASTRAM
        if vaddr == FASTRAM:        # stored in ROM, copied to RAM at boot
            assert len(data) <= FASTBYTES
            vaddr = FASTROM
            print("RAM code %d bytes" % len(data))
        o = (vaddr - PRG_BASE) // 8
        assert 0 <= o and o + len(data) <= (GAME_BASE - PRG_BASE) // 8, hex(vaddr)
        prg[o:o + len(data)] = data
        top = max(top, o + len(data))
    prg[(GAME_BASE - PRG_BASE) // 8:] = img.data
    print("support code %d bytes" % top)

    gfx = graphics(rom_chips)
    # sums the board test expects: bytes of each chip, mod 10000h
    o = (ROMSUMS - PRG_BASE) // 8
    assert top <= o and prg[o:o + 32] == b"\xff" * 32
    body = prg[:o] + prg[o + 32:]
    sums = [sum(body[0::2]), sum(body[1::2])]
    sums += [sum(gfx[bank + lane:bank + 0x400000:4]) for bank in (0, 0x400000) for lane in range(4)]
    struct.pack_into("<10H", prg, o, *[s & 0xFFFF for s in sums])
    chips = {"mk321u54.bin": bytes(prg[0::2]), "mk321u63.bin": bytes(prg[1::2])}
    for bank, nums in enumerate([(133, 132, 131, 130), (129, 128, 127, 126)]):
        for lane, n in enumerate(nums):
            chips["l1_mortal_kombat_3_u%d_game_rom.u%d" % (n, n)] = gfx[bank * 0x400000 + lane:(bank + 1) * 0x400000:4]
    drop = r"mk321u(54|63)|[-_]u1(2[6-9]|3[0-3])(\.bin|_game)"
    sound = ROOT / "build/sound" / ("dcs" if game == "strkforc" else game + "/dcs")
    if not (sound / "U2.ROM").exists():
        sound = ROOT / "sound" / game           # made elsewhere and copied in
    if (sound / "U2.ROM").exists():
        drop += r"|[-_]u[2-5](\.bin|_music_spch)"
        for n in range(2, 6):
            chips["l1_mortal_kombat_3_u%d_music_spch.u%d" % (n, n)] = (sound / ("U%d.ROM" % n)).read_bytes()
    else:
        print("WARNING: no sound ROMs for this game (sound\\%s\\U2.ROM-U5.ROM): it will play Mortal Kombat 3 sounds" % game)
    drop = re.compile(drop)
    with zipfile.ZipFile(args.stock) as src, zipfile.ZipFile(dest / "mk3.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for i in src.infolist():
            if not drop.search(i.filename):
                z.writestr(i.filename, src.read(i))
        for name, data in chips.items():
            z.writestr(name, data)
    (out / "symbols.txt").write_text("".join("%08X %s\n" % (v, k) for k, v in sorted(sym.items(), key=lambda s: s[1])))
    print(dest / "mk3.zip")


if __name__ == "__main__":
    main()
