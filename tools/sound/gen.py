#!/usr/bin/env python3
"""Generate the PLBUILD playlist and HENRY input for Strike Force's DCS sound ROMs.

    python3 gen.py            (numpy and scipy; needs build/sound/rip, from rip.py;
                               build.sh runs it)
    python3 gen.py --stale    (rewrite SNDS/go.bat: only what needs compressing)
    python3 gen.py --msk [N]  (after HENRY: split the samples between the ROMs)

Works in build/sound/dcs: writes SF.PLS, SF.msk, SNDS/*.SND and SNDS/go.bat.
Playlist number = the game's sound code.  Derived from smashwolf DCS/gen.py.

Only the codes the game can send are encoded (used_codes): those in a sound
table that something in the program ROM points at, and those the operator
menu's sound tests play.  Sounds only the board itself knows are left out.

How the original CVSD board behaves, measured with rip.lua, and what the
playlists do for it:

* 00h stops everything, 7Dh the speech, 7Fh the FM effects.
* 20h-2Fh with 60h-6Fh set the music's volume, sent as a pair (16 steps, full
  to nearly silent; the same curve on every tune).  These have no playlist: the
  port turns 6Xh into the DCS volume command for track 0 (wolf/port.asm).
* 9Eh, 9Fh, D8h and FFh do nothing audible worth copying.
* Tracks follow the channel the game's own tables give a sound (priority word
  bits 8-9), so a sound replaces what it replaced in the game: track 0 music,
  1 speech (one CVSD voice), 2-4 the FM effects of channels 0, 1 and 3, 5 stops.
  On the original an effect borrows FM channels from the music; here the music
  plays on.
"""
import collections, contextlib, csv, hashlib, json, re, struct, sys, wave
from pathlib import Path

SRC = Path(__file__).resolve().parent
ROOT = SRC.parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import romsets
HERE = romsets.sound_dir() / "dcs"
RIP = romsets.sound_dir() / "rip"
FRAME, RATE = 240, 31250
# setvol is 0-127: anything higher MUTES the sound.  Effects and music levels as
# carn-wolf DCS2: effects 109, music 120.
VOLUME = 109
MUSIC_VOLUME = 120
HENRY = "-v4.50 -vb63 -vi63 -vr95"              # effects and speech
MUSIC_HENRY = "-v4.75 -vb79 -vi119 -vt2 -vr95"  # music
# effects with much of their energy above 8 kHz, which the settings above cut
BRIGHT_HENRY = "-v4.00 -vb126 -vi119 -vr95"
BRIGHT = (0x83, 0x8c, 0x93, 0x95, 0xc3, 0xc4, 0xc5, 0xc6, 0xd6, 0xd7)
ROM_BYTES = 0x100000
U2_SYSTEM = 26000               # system code, catalog and playlists at the start of U2
M_HEADER = 14                   # signature at the start of U3-U5
M_MARGIN = 2048                 # slack per M ROM: PLBUILD packs those its own way
MUSIC, VOICE, FMFX0, FMFX1, FMFX3, ADMIN = range(6)
FM_TRACK = {0: FMFX0, 1: FMFX1, 2: FMFX0, 3: FMFX3}
MUSIC_CODES = range(0x01, 0x10)
STOPS = {0x00: (MUSIC, VOICE, FMFX0, FMFX1, FMFX3), 0x7d: (VOICE,), 0x7f: (FMFX0, FMFX1, FMFX3)}
VOLUME_CODES = set(range(0x20, 0x30)) | set(range(0x60, 0x70))   # the port's job
# played by the operator menu (byte lists at FFFF1800h and FFFF1850h), the
# power-up diagnostics (10h) and the stop
DIRECT = {0x00, 0x10} | set(range(0x88, 0x90)) | {0x9d, 0x18, 0x19, 0x1a, 0x1b, 0x1e, 0x30, 0x57}


def used_codes():
    """-> {code: channel} from the sound tables the program points at.

    A table is a priority word (>= F000h), then codes (8xxxh or 4xxxh), each
    with or without a time word before it, then 0."""
    d = romsets.program(romsets.load(romsets.GAME))
    w = struct.unpack("<%dH" % (len(d) // 2), d)
    base = 0xFFE00000
    pointers = {w[i] | w[i + 1] << 16 for i in range(len(w) - 1)}
    code = lambda x: 0x4000 <= x < 0xC000 and not x & 0x3F00
    seen = collections.defaultdict(collections.Counter)
    i = 0
    while i < len(w):
        j, codes = i + 1, []
        if w[i] >= 0xF000:
            while j < len(w) - 1 and w[j] != 0 and len(codes) < 40:
                if w[j] >= 0xF000:
                    j += 1
                elif w[j] < 0x4000 and code(w[j + 1]):
                    codes.append(w[j + 1] & 255)
                    j += 2
                elif code(w[j]):
                    codes.append(w[j] & 255)
                    j += 1
                else:
                    codes = []
                    break
        if codes and w[j] == 0:
            if any(base + 16 * k in pointers for k in range(i, j)):
                for c in codes:
                    seen[c][w[i] >> 8 & 3] += 1
            i = j + 1
        else:
            i += 1
    used = {c: n.most_common(1)[0][0] for c, n in seen.items()}
    # the prototype has no sound test menus to send codes of their own
    for c in DIRECT if romsets.GAME == "strkforc" else {0x00}:
        used.setdefault(c, 0)
    return used


def read_wav(name):
    with wave.open(str(RIP / name)) as w:
        assert (w.getframerate(), w.getnchannels(), w.getsampwidth()) == (RATE, 1, 2), name
        return np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(float)


def pad(y):
    return np.concatenate((y, np.zeros(-len(y) % FRAME)))


def loop_parts(code, row):
    """(intro, loop), both whole frames long so the track program stays in step."""
    intro = read_wav(row["file"].replace("h.wav", "ha.wav"))
    loop = read_wav(row["file"].replace("h.wav", "hb.wav"))
    # move the loop point to a frame boundary (rotating a periodic signal) ...
    shift = -len(intro) % FRAME
    intro = np.concatenate((intro, loop[:shift]))
    loop = np.roll(loop, -shift)
    # ... and stretch the period by under half a frame (Fourier resampling wraps cleanly)
    return intro, resample(loop, max(1, round(len(loop) / FRAME)) * FRAME)


def track_of(code, row, channel):
    if code in MUSIC_CODES:
        return MUSIC
    if "cvsd" in row["voices"].split():
        return VOICE
    return FM_TRACK[channel]


def settings(region, music):
    code = int(region[:3], 16)
    if code in music:
        return MUSIC_HENRY
    return BRIGHT_HENRY if code in BRIGHT else HENRY


def cmp_files():
    return {f.stem.lower(): f for f in (HERE / "SNDS").iterdir() if f.suffix.upper() == ".CMP"}


def load(name, default):
    path = HERE / "SNDS" / name
    return json.loads(path.read_text()) if path.exists() else default


def dos(path, content):
    path.write_text(content, newline="\r\n")


def key(region, music):
    data = (HERE / "SNDS" / f"{region}.SND").read_bytes()
    return hashlib.sha1(data).hexdigest() + " " + settings(region, music)


def write_go():
    """List in go.bat only the samples whose .CMP is missing or out of date."""
    info, done, have = load("regions.json", None), load("done.json", {}), cmp_files()
    if info is None:
        raise SystemExit("run gen.py first")
    music, stale = set(info["music"]), []
    for region in info["regions"]:
        if region not in have or done.get(region) != key(region, music):
            if region in have:
                have[region].unlink()           # so a failed compression shows up
            done.pop(region, None)
            stale.append(region)
    (HERE / "SNDS" / "done.json").write_text(json.dumps(done, indent=1))
    (HERE / "SNDS" / "pending.json").write_text(json.dumps({r: key(r, music) for r in stale}, indent=1))
    dos(HERE / "SNDS" / "go.bat", "".join(f"HENRY c {settings(r, music)} {r}\n" for r in stale)
        or "rem nothing to compress\n")
    print(f"{len(stale)} of {len(info['regions'])} samples need compressing")


def rom_bytes(region):
    """What a sample takes in ROM: the .CMP minus its header and 2 bytes a frame."""
    frames = (HERE / "SNDS" / f"{region}.SND").stat().st_size // (2 * FRAME)
    return cmp_files()[region].stat().st_size - 2 * frames - 16


def write_msk(margin=M_MARGIN):
    """PLBUILD puts regions named in the mask list into the M ROMs (U3-U5) and all
    others into U2, placing them itself.  So choose the set: largest first into
    U3-U5 with some slack, everything else into U2."""
    info, have = load("regions.json", None), cmp_files()
    missing = [r for r in info["regions"] if r not in have]
    if missing:
        raise SystemExit(f"no .CMP for {' '.join(missing[:8])}: run HENRY (go.bat) first")
    done = load("done.json", {})
    done.update({r: k for r, k in load("pending.json", {}).items() if r in have})
    (HERE / "SNDS" / "done.json").write_text(json.dumps(done, indent=1))

    sizes = {r: rom_bytes(r) for r in info["regions"]}
    bins = {n: ROM_BYTES - M_HEADER - margin for n in ("U3", "U4", "U5")}
    bins["U2"] = ROM_BYTES - U2_SYSTEM
    room, packed = dict(bins), {n: [] for n in bins}
    for region, size in sorted(sizes.items(), key=lambda item: (-item[1], item[0])):
        size += size & 1
        home = next((n for n in bins if room[n] >= size), None)
        if home is None:
            raise SystemExit(f"the samples do not fit: {region} ({size} bytes) has no ROM left "
                             f"(total {sum(sizes.values())}, space {sum(bins.values())})")
        room[home] -= size
        packed[home].append(region)
    dos(HERE / "SF.msk", "; samples for U3-U5 (the rest go to U2), written by gen.py --msk\n"
        + "".join(f"{r}\n" for n in ("U3", "U4", "U5") for r in packed[n]))
    print("SF.msk: " + ", ".join(f"{n} {len(packed[n])}" for n in ("U2", "U3", "U4", "U5"))
          + f" samples, {sum(sizes.values())} of {sum(bins.values())} bytes")


def main():
    global np, resample
    import numpy as np
    from scipy.signal import resample

    with open(RIP / "manifest.csv", newline="") as f:
        manifest = {int(r["code_hex"], 16): r for r in csv.DictReader(f)}

    snds = HERE / "SNDS"
    snds.mkdir(parents=True, exist_ok=True)
    regions, music_codes, same = [], [], {}

    def region(name, y):
        """-> (region holding y, its frames): identical audio is stored once"""
        data = np.clip(np.round(y), -32768, 32767).astype("<i2").tobytes()
        digest = hashlib.sha1(data).hexdigest()
        if digest not in same:
            path = snds / f"{name}.SND"
            if not path.exists() or path.read_bytes() != data:
                path.write_bytes(data)
            regions.append(name)
            same[digest] = name
        return same[digest], len(y) // FRAME

    calls, lists, silent = [], [], []

    def playlist(code, track, title, body, info):
        calls.append(f"\t{code}\timmed\t{code}\t; {title}")
        lists.append("\n".join([f"; {info}", f"\tplaylist\t{code}, {track}, '{title}'"]
                               + [f"\t{line}" for line in body] + ["\tend", ""]))

    used = used_codes()
    for code, channel in sorted(used.items()):
        row, title = manifest[code], f"code {code:03x}"
        if code in STOPS:
            playlist(code, ADMIN, title, [f"0\tstop\t{t}" for t in STOPS[code]] + ["1\tend"], "stop")
        elif code in VOLUME_CODES:
            continue
        elif row["status"] == "silent":
            silent.append(code)
        else:
            track = track_of(code, row, channel)
            music = track == MUSIC
            info = f"voices {row['voices']}, FM channels {row['fm_channels'] or '-'}, game channel {channel}"
            body = [f"0\tsetvol\t{track}, {MUSIC_VOLUME if music else VOLUME}"]
            if music:
                music_codes.append(code)
            if row["status"] == "looping":
                intro, loop = loop_parts(code, row)
                a, na = region(f"{code:03x}ha", pad(intro))
                b, nb = region(f"{code:03x}hb", loop)
                body += [f"0\tplay\t{track}, '{a}', 1",
                         f"{na}\tloopstart\t0",
                         f"0\tplay\t{track}, '{b}', 1",
                         f"{nb}\tloopend",
                         "0\tend"]
                info += f", intro {na} + loop {nb} frames"
            else:
                a, n = region(f"{code:03x}h", pad(read_wav(row["file"])))
                body += [f"0\tplay\t{track}, '{a}', 1", f"{n + 1}\tend"]
                info += f", {n * FRAME / RATE:.2f} s"
            playlist(code, track, title, body, info)

    # DCS system calls 999-1013
    system = (SRC / "system.pls").read_text().replace("\r", "").rstrip()
    calls += [f"\t{n}\timmed\t{n}\t; system" for n in re.findall(r"playlist\t(\d+),", system)]

    unused = sorted(c for c, r in manifest.items() if r["status"] != "silent" and c not in used)
    head = ["; Strike Force DCS playlist - generated by tools/sound/gen.py, do not edit.",
            "; Soundcall = playlist = Y-Unit sound code.  Waits are 7.68 ms frames.",
            "; Tracks: 0 music, 1 speech, 2-4 FM effects, 5 stops.",
            "; Never sent by the game, left out: " + " ".join(f"{c:02x}" for c in unused)]
    text = "\n".join(head + ["", "SOUNDCALLS", ""] + calls + ["", "END", "", "TRANSITION", "END", ""]
                     + lists + [system, ""])
    dos(HERE / "SF.PLS", text)
    for old in snds.iterdir():           # samples that are no longer used
        if old.suffix.upper() in (".SND", ".CMP") and old.stem.lower() not in regions:
            old.unlink()
    (snds / "regions.json").write_text(json.dumps({"regions": regions, "music": music_codes}))
    seconds = sum((snds / f"{r}.SND").stat().st_size for r in regions) / 2 / RATE
    mus = sum((snds / f"{r}.SND").stat().st_size for r in regions if int(r[:3], 16) in music_codes) / 2 / RATE
    print(f"{len(lists)} playlists, {len(regions)} regions, {seconds:.0f} s of audio ({mus:.0f} s music)")
    print("no sound on the original: " + " ".join(f"{c:02x}" for c in silent))
    print("never sent by the game, left out: " + " ".join(f"{c:02x}" for c in unused))
    write_go()


if __name__ == "__main__":
    if "--msk" in sys.argv:
        extra = sys.argv[sys.argv.index("--msk") + 1:]
        write_msk(*map(int, extra[:1]))
    elif "--stale" in sys.argv:
        write_go()
    else:
        main()
