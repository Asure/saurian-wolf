"""The arcade ROM sets the builder knows, found by CRC in the user's own files.

Nothing is bundled: chips are read from zips or loose files under the search
paths, whatever they are called.
"""
import os, zipfile, zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SEARCH = [ROOT / "roms", ROOT / "ROM", ROOT / "GFX", Path.home() / "mame/roms"]
SIZES = {0x10000, 0x20000}
SOUND = ("u4", "u19", "u20")
PROGRAM = ("u105", "u89")                                     # even, odd bytes
GFX = (("u111", 0), ("u112", 0x20000), ("u113", 0x40000), ("u114", 0x60000),
       ("u106", 0x80000), ("u107", 0xA0000), ("u95", 0x200000), ("u96", 0x220000),
       ("u97", 0x240000), ("u98", 0x260000), ("u90", 0x280000), ("u91", 0x2A0000))
CHIPS = SOUND + PROGRAM + tuple(n for n, _ in GFX)


def _set(title, mame, crcs, buildable):
    return {"title": title, "names": mame, "crc": dict(zip(CHIPS, crcs)), "buildable": buildable}


SETS = {
    "strkforc": _set(
        "Strike Force (rev 1, 02/25/91)",
        ("sl1_strike_force_sound_rom_%s.%s", "la1_strike_force_game_rom_%s.%s"),
        (0x8f747312, 0xafb29926, 0x1bc9b746, 0x7895e0e3, 0x26114d9e,
         0x878efc80, 0x93394399, 0x9565a79b, 0xb71152da, 0xa394d4cf, 0xedef1419,
         0x519cb2b4, 0x61214796, 0xeb5dee5f, 0xc5c079e7, 0x607bcdc0, 0xda02547e),
        True),
    "saurnfrnt": _set(
        "Saurian Front (prototype v5.0, 8/07/90)",
        ("pa1_saurian_front_sound_rom_%s.%s", "pa1_saurian_front_game_rom_%s.%s"),
        (0xf22a09b8, 0xa2dfce0f, 0xb0e8f6fd, 0x6cd469f3, 0xbf5188df,
         0xee7a733d, 0x3a1a0656, 0x0cba3a22, 0x1cce75a8, 0x5d6a6c39, 0x5d178b62,
         0x8918d0c3, 0x6de6e648, 0x6fba9290, 0x298939f9, 0xff87ab13, 0x67bd128a),
        True),
}


# which set the sound tools work on
GAME = os.environ.get("GAME", "strkforc")


def sound_dir(game=GAME):
    return ROOT / "build/sound" if game == "strkforc" else ROOT / "build/sound" / game


def _files(paths):
    for p in map(Path, paths):
        if p.is_file():
            yield p
        elif p.is_dir():
            yield from sorted(f for f in p.iterdir() if f.is_file())


def find(paths=None):
    """-> {set: ({chip: bytes}, [missing chips])} for every set with a chip present"""
    wanted = {c for s in SETS.values() for c in s["crc"].values()}
    data = {}
    for f in _files(paths or SEARCH):
        if f.suffix.lower() == ".zip":
            try:
                with zipfile.ZipFile(f) as z:
                    for i in z.infolist():
                        if i.CRC in wanted and i.file_size in SIZES:
                            data[i.CRC] = z.read(i)     # read() verifies the CRC
            except (zipfile.BadZipFile, OSError) as e:
                print("skipping %s: %s" % (f, e))
        elif f.stat().st_size in SIZES:
            d = f.read_bytes()
            if zlib.crc32(d) in wanted:
                data[zlib.crc32(d)] = d
    out = {}
    for name, s in SETS.items():
        have = {c: data[crc] for c, crc in s["crc"].items() if crc in data}
        if have:
            out[name] = (have, [c for c in CHIPS if c not in have])
    return out


def load(name, paths=None):
    """-> {chip: bytes} of a complete set, or exit saying what is missing"""
    chips, missing = find(paths).get(name, ({}, list(CHIPS)))
    if missing:
        raise SystemExit("%s: missing %s in %s" % (
            SETS[name]["title"], " ".join(missing), ", ".join(map(str, paths or SEARCH))))
    return chips


def program(chips):
    lo, hi = (chips[n] for n in PROGRAM)
    p = bytearray(2 * len(lo))
    p[0::2], p[1::2] = lo, hi
    return bytes(p)


def write_mame_zip(name, chips, path):
    """A zip MAME accepts for this set, from whatever the chips were found in."""
    sound, game = SETS[name]["names"]
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for c in CHIPS:
            z.writestr((sound if c in SOUND else game) % (c, c), chips[c])
