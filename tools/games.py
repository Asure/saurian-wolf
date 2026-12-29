"""Where each program keeps what the port patches and calls.

The two builds are the same code at different addresses: the prototype's values
come from aligning the disassemblies (tools/portmap.py) and were checked by
hand.  Hardware access sites are not listed here: build.py finds them.
"""

# symbols for wolf/*.asm (written to game.inc)
SYMBOLS = {
    #             strkforc     saurnfrnt
    "G_RESET":   (0xFFE2C2D0, 0xFFE294F0),     # the game's reset routine
    "G_CLRSCR":  (0xFFE14720, 0xFFE15380),
    "G_SNDSEND": (0xFFE0C800, 0xFFE0CF60),
    "G_SNDPLAY": (0xFFE0C110, 0xFFE0C870),
    "G_SLEEP":   (0xFFE0A430, 0xFFE0A9F0),
    "G_PRINT":   (0xFFE16440, 0xFFE17100),     # centred: A8 text, A9 y:x, A11 font
    "G_FONT":    (0xFFFBC620, 0xFFFB32A0),
    "G_TUNE":    (0xFFFD09C0, 0xFFFC67A0),     # sound table played on the volume screen
    "G_WL2":     (0xFFE02C90, 0xFFE02B90),     # where each hook goes back to
    "G_WL3":     (0xFFE148E0, 0xFFE15540),
    "G_WL4":     (0xFFE28440, 0xFFE23F10),
    "G_WL5":     (0xFFE30FF0, 0xFFE2F110),
    "G_WFLIP":   (0xFFE30280, 0xFFE2E2F0),
    "G_WL6":     (0xFFE6F130, 0xFFE698F0),
    "R_FLIP":    (0x010C8870, 0x010C9510),     # game variables
    "R_PROC1":   (0x010C8FB0, 0x010C9C40),
    "R_PROC2":   (0x010C8800, 0x010C94A0),
    "R_PROT":    (0x010A4390, 0x010A4390),     # the prototype never reads it
    "VIDTAB":    (0xFFE2EDC0, 0xFFE2D170),     # video register table
}

_STRK = {
    "index": 0,
    "title_routine": 0xFFF8BE00,               # two strings, then returns
    # star loop: DMA register pointers it loads (address -> DMA2 register)
    "stars": [0xFFE6EDB0, 0xFFE6EDE0, 0xFFE6EE10, 0xFFE6EE40, 0xFFE6EE70,
              0xFFE6EEA0, 0xFFE6EFA0, 0xFFE6EFE0],
    "dmactrl_imm": 0xFFE02F60,
    "pal_addi": {0xFFE09F20: "A2", 0xFFE2FDD0: "A0", 0xFFE2FEB0: "A0"},
    "skip": [(0xFFE00000, 0xFFE00140),         # DMA ISR, replaced whole
             (0xFFE14600, 0xFFE146E0),         # palette clear, replaced whole
             (0xFFF36180, 0xFFF362B0)],        # CMOS primitives, replaced whole
    "game_ram": [(0xFFE03D00, 0xFFE03F60, 0x01218000),     # object sort
                 (0xFFE00140, 0xFFE007E0, 0x01219000)],    # blit launch
    # (address, words replaced, label, CALLA?)
    "hooks": [(0xFFE00000, 3, "wisr", False), (0xFFE00740, 3, "wl1", False),
              (0xFFE02C50, 4, "wl2", False), (0xFFE148B0, 3, "wl3", False),
              (0xFFE28400, 4, "wl4", False), (0xFFE30FC0, 3, "wl5", False),
              (0xFFE6F0E0, 5, "wl6", False), (0xFFE30240, 4, "wflip", False),
              (0xFFE14600, 3, "wclrpal", False), (0xFFF36180, 3, "wcmos_rd", False),
              (0xFFF361D0, 3, "wcmos_wr", False), (0xFFE2FFC0, 3, "wvbl", True),
              (0xFFE2CE50, 3, "wmain", True)],
    "selftest": (0xFFE2C6A0, 0xFFE2C6E0),      # cold boot: from, to
    "reset_stub": 0xFFFF4DE0,
    # operator menu: screen count compare, table address, screens; the volume
    # screen goes in before the last `tail` of them
    "menu_cmpi": 0xFFF88F10,
    "menu_addi": 0xFFF88F90,
    "menu": [0xFFF8A6C0, 0xFFF8E4E0, 0xFFF8E970, 0xFFF8EAA0, 0xFFF8EBD0,
             0xFFF8B7C0, 0xFFF8BA80, 0xFFF8BA10, 0xFFF8C030, 0xFFF8ED00],
    "menu_tail": 1,                            # the switch test
}

_PROTO = {
    "index": 1,
    "title_routine": None,                     # no sound test screens: our own
    "stars": [0xFFE69570, 0xFFE695A0, 0xFFE695D0, 0xFFE69600, 0xFFE69630,
              0xFFE69660, 0xFFE69760, 0xFFE697A0],
    "dmactrl_imm": 0xFFE02E80,
    "pal_addi": {0xFFE0A4A0: "A2", 0xFFE2DDD0: "A0", 0xFFE2DEB0: "A0"},
    "skip": [(0xFFE00000, 0xFFE00140), (0xFFE15260, 0xFFE15340),
             (0xFFF2E650, 0xFFF2E780)],
    "game_ram": [(0xFFE03FD0, 0xFFE04230, 0x01218000),
                 (0xFFE00140, 0xFFE007E0, 0x01219000)],
    "hooks": [(0xFFE00000, 3, "wisr", False), (0xFFE00740, 3, "wl1", False),
              (0xFFE02B50, 4, "wl2", False), (0xFFE15510, 3, "wl3", False),
              (0xFFE23ED0, 4, "wl4", False), (0xFFE2F0E0, 3, "wl5", False),
              (0xFFE698A0, 5, "wl6", False), (0xFFE2E2B0, 4, "wflip", False),
              (0xFFE15260, 3, "wclrpal", False), (0xFFF2E650, 3, "wcmos_rd", False),
              (0xFFF2E6A0, 3, "wcmos_wr", False), (0xFFE2DFC0, 3, "wvbl", True),
              (0xFFE2A0C0, 3, "wmain", True)],
    "selftest": (0xFFE29930, 0xFFE29980),
    "reset_stub": 0xFFFECD20,
    "menu_cmpi": 0xFFF81430,
    "menu_addi": 0xFFF814B0,
    "menu": [0xFFF82C00, 0xFFF859E0, 0xFFF85E80, 0xFFF85FB0, 0xFFF860E0,
             0xFFF83FD0, 0xFFF86210],
    "menu_tail": 1,
}

GAMES = {"strkforc": _STRK, "saurnfrnt": _PROTO}


def game_inc(name):
    g = GAMES[name]
    out = ["; addresses in %s (tools/games.py)" % name]
    for sym, vals in SYMBOLS.items():
        out.append("%s\t.equ\t0%08Xh" % (sym, vals[g["index"]]))
    return "\n".join(out) + "\n"


def title_inc(name):
    """The jump that prints the volume screen's heading."""
    a = GAMES[name]["title_routine"]
    return "\tJA\t%s\n" % ("0%08Xh" % a if a else "wtitle")
