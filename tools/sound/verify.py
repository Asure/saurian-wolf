#!/usr/bin/env python3
"""Play every playlist of the built ROMs on MAME's mk3 DCS board and compare.

    uv run --with numpy --with scipy python tools/sound/verify.py [--work DIR]
                                                   (after build.sh)

For each sound playlist: the board's output against the sample fed to HENRY
(correlation, worst half second - catches cut-off or wrong loops) and the level.
Then the stop calls, the music volume steps the port sends against the original's
levels, and that a tune started after a fade plays as quiet.  Runs hwmame (MAME,
default ~/Projects/mame-0287/mk2hw) and needs the stock mk3 set (STOCK).
Derived from smashwolf DCS/verify.py.
"""
import argparse, os, re, subprocess, sys, tempfile, wave, zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from scipy.signal import fftconvolve

SRC = Path(__file__).resolve().parent
ROOT = SRC.parent.parent
sys.path.insert(0, str(SRC))
from gen import HERE, MUSIC          # HERE follows GAME
MAME = os.environ.get("MAME", str(Path.home() / "Projects/mame-0287/mk2hw"))
F = 31250
# level of the original board's music with 20h+n and 60h+n (rip.lua, four tunes)
FADE = (1.0, .871, .746, .609, .482, .405, .320, .281, .262, .237, .215, .185, .146, .092, .051, .021)


def volume_words():
    """What the port sends for 60h+n: wolf/port.asm musvol."""
    s = (ROOT / "wolf/port.asm").read_text()
    body = s[s.index("\nmusvol:"):].split("\n")[2:4]
    words = [int(w[:-1], 16) for line in body for w in re.findall(r"[0-9A-F]+h", line)]
    assert len(words) == 16 and all((w >> 8) ^ (w & 0xff) == 0xff for w in words), words
    return words


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--work", type=Path)
    work = (ap.parse_args().work or Path(tempfile.mkdtemp(prefix="dcsverify."))).resolve()
    (work / "roms").mkdir(parents=True, exist_ok=True)
    stock = Path(os.environ.get("STOCK", Path.home() / "mame/roms/mk3.zip"))
    with zipfile.ZipFile(stock) as a, zipfile.ZipFile(work / "roms/mk3.zip", "w") as b:
        for i in a.infolist():
            if i.filename not in {f"mk3-u{n}.bin" for n in range(2, 6)} and "music_spch" not in i.filename:
                b.writestr(i, a.read(i))
        for n in range(2, 6):
            b.write(HERE / f"U{n}.ROM", f"l1_mortal_kombat_3_u{n}_music_spch.u{n}")

    pls = (HERE / "SF.PLS").read_text().replace("\r", "")
    lists = {}
    for m in re.finditer(r"\tplaylist\t(\d+), (\d), '[^']*'\n(.*?)\n\tend\n", pls, re.S):
        regs = re.findall(r"play\t\d, '(\w+)', 1", m[3])
        if int(m[1]) < 999 and regs:
            lists[int(m[1])] = (regs, int(m[2]))

    def snd(region):
        return np.fromfile(HERE / "SNDS" / f"{region}.SND", "<i2").astype(float)

    expected, jobs = {}, []
    for n, (regs, track) in lists.items():
        if len(regs) == 1:
            ref, secs = snd(regs[0]), len(snd(regs[0])) / F + 0.7
        else:                                   # opening, loop, and the start of the next pass
            a, b = map(snd, regs)
            ref = np.concatenate([a, b, np.resize(b, 6 * F)])
            secs = len(ref) / F + 0.5
        jobs.append(f"{n}:{secs:.3f}")
        expected[jobs[-1]] = (n, ref)
    # (job, from second, to second, "silent" or "sounding")
    # D5h is the looping FM effect, 16h a long speech line
    stops = [("1:7:0@3", 4, 7, "silent"), ("1:7:127@3", 4, 7, "sounding"), ("1:7:125@3", 4, 7, "sounding"),
             ("213:7:127@3", 4, 7, "silent"), ("213:7:0@3", 4, 7, "silent"), ("213:7:125@3", 4, 7, "sounding"),
             ("22:4:125@1", 1.6, 3.5, "silent"), ("22:4:127@1", 1.6, 3.5, "sounding")]
    words = volume_words()
    fades = {n: f"1:8:{0x55ab}@1.5+{words[n]}@1.51" for n in range(16)}
    quietest = f"{0x55ab}@1.5+{words[15]}@1.51"
    carried = f"1:12:{quietest}+1@4"            # a new tune keeps the volume ...
    plain, restored = "1:8", f"1:12:{quietest}+0@4+{0x55ab}@4.01+{0xff00}@4.02+1@4.5"
    extra = [s[0] for s in stops] + list(fades.values()) + [plain, carried, restored]

    todo = sorted(jobs + extra, key=lambda j: -float(j.split(":")[1]))
    workers = min(10, os.cpu_count() or 4)
    parts, load = [[] for _ in range(workers)], [0.0] * workers
    for j in todo:
        i = load.index(min(load))
        parts[i].append(j)
        load[i] += float(j.split(":")[1]) + 0.5

    def run(i):
        d = work / f"run{i}"
        d.mkdir(exist_ok=True)
        env = dict(os.environ, SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy", LOG=str(d / "t.log"), JOBS=",".join(parts[i]))
        subprocess.run([MAME, "mk3", "-noreadconfig", "-rompath", str(work / "roms"), "-nvram_directory",
                        str(d / "nv"), "-cfg_directory", str(d / "cfg"), "-skip_gameinfo", "-video", "none",
                        "-sound", "none", "-nothrottle", "-samplerate", str(F), "-wavwrite", str(d / "t.wav"),
                        "-script", str(SRC / "dcsplay.lua")], cwd=d, env=env, check=True, timeout=1800,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        log = (d / "t.log").read_text().split("\n")
        assert "done" in log, f"run {i} did not finish"
        with wave.open(str(d / "t.wav")) as w:
            x = np.frombuffer(w.readframes(w.getnframes()), "<i2")[::w.getnchannels()].astype(float)
        return {j: -x[int(float(t) * F):][:int(float(j.split(":")[1]) * F)]      # the mix is inverted
                for j, t in (l.split() for l in log if " " in l)}

    seg = {}
    with ThreadPoolExecutor(workers) as pool:
        for part in pool.map(run, range(workers)):
            seg.update(part)

    def corr(a, b):
        return float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-9))

    def spectrogram(v):             # for noise, where the waveform is not preserved
        w = np.lib.stride_tricks.sliding_window_view(v, 1024)[::512]
        return np.log1p(np.abs(np.fft.rfft(w * np.hanning(1024), axis=1)))[:, 2:].ravel()

    rows, alike = [], {}
    for job, (n, ref) in expected.items():
        out, head = seg[job], ref[:2 * F]
        c = fftconvolve(out[:len(head) + F // 2], head[::-1], mode="valid")
        p = np.cumsum(np.r_[0, out[:len(head) + F // 2] ** 2])
        norm = np.sqrt(np.maximum(p[len(head):] - p[:-len(head)], 0))
        lag = int(np.argmax(np.where(norm > 0.02 * np.linalg.norm(head), c / (norm * np.linalg.norm(head) + 1e-9), 0)))
        o = out[lag:lag + len(ref)]
        r = ref[:len(o)]
        blocks = [corr(o[i:i + F // 2], r[i:i + F // 2]) for i in range(0, len(r) - F // 2 + 1, F // 2)
                  if r[i:i + F // 2].std() > 150]
        alike[n] = float(np.corrcoef(spectrogram(o), spectrogram(r))[0, 1])
        rows.append((corr(o, r), min(blocks, default=1.0), np.linalg.norm(o) / (np.linalg.norm(r) + 1e-9), n))

    music = [r for r in rows if lists[r[3]][1] == MUSIC]
    fx = [r for r in rows if lists[r[3]][1] != MUSIC]
    print(f"{len(rows)} playlists; correlation min {min(r[0] for r in rows):.3f}, "
          f"median {np.median([r[0] for r in rows]):.3f}")
    print("tunes (code corr/worst-half-second):",
          " ".join(f"{r[3]:03x} {r[0]:.3f}/{r[1]:.2f}" for r in sorted(music, key=lambda r: r[3])))
    print(f"level out/in: tunes median {np.median([r[2] for r in music]):.3f}, "
          f"effects median {np.median([r[2] for r in fx]):.3f}")
    fails = []
    noisy = [r for r in rows if r[0] < 0.7 or r[1] < 0.5]
    for r in noisy:
        print(f"{r[3]:03x}: waveform correlation {r[0]:.2f}, spectrum correlation {alike[r[3]]:.2f}")
    bad = [f"{r[3]:03x}" for r in noisy if alike[r[3]] < 0.8]
    if bad:
        fails.append("poor match: " + " ".join(bad))
    quiet = [f"{r[3]:03x}" for r in rows if r[2] < 0.05]
    if quiet:
        fails.append("silent: " + " ".join(quiet))

    def rms(job, a, b):
        return float(seg[job][int(a * F):int(b * F)].std())

    for job, a, b, want in stops:
        v = rms(job, a, b)
        ok = v < 5 if want == "silent" else v > 50
        print(f"stop test {job:16s} rms {v:7.1f} want {want:8s} {'ok' if ok else 'FAIL'}")
        if not ok:
            fails.append(f"stop test {job}")
    full = rms(plain, 3, 7.5)
    levels = [rms(fades[n], 3, 7.5) / full for n in range(16)]
    print("music volume steps, built / original:", " ".join(f"{n:X}:{v:.3f}/{FADE[n]:.3f}" for n, v in enumerate(levels)))
    off = [f"{n:X}" for n, v in enumerate(levels) if FADE[n] > 0.02 and abs(20 * np.log10(v / FADE[n])) > 1]
    if off:
        fails.append("volume steps more than 1 dB off: " + " ".join(off))
    kept = rms(carried, 7, 11.5) / rms(plain, 3, 7.5)
    full_again = rms(restored, 7.5, 11.5) / rms(plain, 3, 7.5)
    print(f"after step F: the next tune plays at {kept:.3f}; after code 0 and the restore at {full_again:.2f}")
    if kept > 0.05:
        fails.append("the volume does not carry over to the next tune")
    if not 0.8 < full_again < 1.25:
        fails.append("code 0 does not restore the volume")
    for f in fails:
        print("FAIL", f)
    print("PASS" if not fails else f"FAIL ({len(fails)})")
    sys.exit(bool(fails))


if __name__ == "__main__":
    main()
