#!/usr/bin/env python3
"""Rip every sound code of the original Y-Unit Strike Force to its own WAV.

    uv run --with numpy --with scipy python tools/sound/rip.py

Needs MAME (tested 0.264).  Assembles a "strkforc" set from your ROMs (found by
CRC), plays codes 00h-FFh on the emulated CVSD sound board (rip.lua),
records them with -wavwrite, then writes 31250 Hz mono 16-bit WAVs (the format
gen.py feeds to HENRY) to build/sound/rip/wav/<code>h.wav plus manifest.csv.
Looping sounds also get an intro (<code>ha.wav) and one loop period
(<code>hb.wav); their <code>h.wav is intro + one loop.  Loop points come from the
sound CPU's YM2151 writes.  Derived from smashwolf DCS/rip/rip.py.
"""
import argparse, csv, hashlib, os, subprocess, sys, wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from scipy.signal import lfilter, resample_poly

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
sys.path.insert(0, str(REPO / "tools"))
import romsets
WORK = romsets.sound_dir()          # GAME=saurnfrnt for the prototype
REC_RATE, OUT_RATE = 62500, 31250
CODES = range(0x100)            # SNDSND sends the low 8 bits
SHORT_WIN, LONG_WIN = 12, 600   # seconds recorded per code (pass 1 / pass 2)
BLOCK = REC_RATE // 100         # 10 ms activity blocks
STILL_ACTIVE = 3.0              # activity this close to the window end = not finished


def record(name, codes, window, args, trace=False):
    """Run one MAME instance over `codes`; return (wav_path, [(code,t0,t1)])."""
    d = args.work / name
    d.mkdir(parents=True, exist_ok=True)
    wav, log = d / "rec.wav", d / "log.txt"
    if not (args.reuse and log.exists() and log.read_text().endswith("done\n")):
        env = dict(os.environ, SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy", RIP_LOG=str(log),
                   RIP_ITEMS=";".join(map(str, codes)), RIP_WINDOW=str(window))
        if trace:
            env["RIP_TRACE"] = str(d / "trace.txt")
        cmd = ["mame", "strkforc", "-noreadconfig", "-rompath", str(args.roms),
               "-nvram_directory", str(d / "nvram"), "-cfg_directory", str(d / "cfg"),
               "-skip_gameinfo", "-video", "none", "-sound", "none", "-nothrottle",
               "-samplerate", str(REC_RATE), "-wavwrite", str(wav),
               "-script", str(HERE / "rip.lua")]
        with open(d / "mame.log", "w") as out:
            subprocess.run(cmd, cwd=d, env=env, stdout=out, stderr=out, check=True)
    lines = log.read_text().split()
    if not lines or lines[-1] != "done":
        raise SystemExit(f"{name}: rip.lua did not finish, see {d}/mame.log")
    # the log numbers the items: give back codes
    return wav, [(codes[int(i) - 1], float(a), float(b))
                 for i, a, b in (l.split(",") for l in lines[:-1])]


def segments(wav, marks):
    """Yield (code, raw_mono, pre_roll_quiet, onset, last_end, window_len, abs_start) per mark."""
    with wave.open(str(wav)) as w:
        ch, rate = w.getnchannels(), w.getframerate()
        assert rate == REC_RATE and w.getsampwidth() == 2
        for code, t0, t1 in marks:
            a, b = int((t0 - 0.30) * rate), min(int(t1 * rate), w.getnframes())
            w.setpos(a)
            x = np.frombuffer(w.readframes(b - a), "<i2")[::ch].astype(np.int32)
            send = int(0.30 * rate)
            pre, post = x[:send - BLOCK], x[send - BLOCK:]
            n = len(post) // BLOCK
            blk = post[:n * BLOCK].reshape(n, BLOCK)
            # a step between two flat blocks is activity too, so include the previous sample
            prev = np.concatenate(([pre[-1]], blk[:-1, -1]))
            hi = np.maximum(blk.max(1), prev)
            lo = np.minimum(blk.min(1), prev)
            act = np.flatnonzero(hi - lo > 2)
            if len(act):
                first = int(act[0]) * BLOCK
                onset = first + int(np.argmax(np.abs(post[first:first + BLOCK] - prev[act[0]]) > 2))
                last = (int(act[-1]) + 1) * BLOCK
            else:
                onset = last = None
            yield code, post, int(np.ptp(pre)) <= 2, onset, last, len(post), a + send - BLOCK


def lead_in(onset):
    return max(onset - REC_RATE // 500, 0)      # keep 2 ms before the first sample


def condition(raw, onset, end):
    """DC-block (the board is AC coupled), trim and decimate to OUT_RATE."""
    r = np.exp(-2 * np.pi * 5.0 / REC_RATE)
    base = float(raw[max(onset - 1, 0)])
    y = lfilter([1, -1], [1, -r], raw.astype(float) - base)
    y = y[lead_in(onset):end]
    return resample_poly(y, 1, REC_RATE // OUT_RATE, window=("kaiser", 8.0))


def stream_loop(events):
    """Period of one channel's [(time, token)] write stream, or None.

    The sequencer repeats a channel's register writes exactly, so look for the
    lag under which the stream matches itself furthest back from the end.
    """
    n, tail = len(events), 64
    if n < 4 * tail:
        return None
    t = np.array([e[0] for e in events])
    tok = np.array([e[1] for e in events], dtype=np.int32)
    windows = np.lib.stride_tricks.sliding_window_view(tok, tail)
    hits = np.flatnonzero((windows[:-1] == tok[-tail:]).all(axis=1))
    best = None
    for h in hits[::-1]:                          # shortest lag first
        lag = n - tail - int(h)
        if t[-1] - t[-1 - lag] < 0.05:
            continue
        bad = np.flatnonzero(tok[lag:] != tok[:-lag])
        start = int(bad[-1]) + 1 if len(bad) else 0
        matched = n - lag - start
        if matched >= lag and (best is None or matched > best[0]):
            best = (matched, start, lag)
    if not best:
        return None
    matched, start, lag = best
    return float(np.median(t[start + lag:] - t[start:n - lag]))


def channel(token):
    """YM2151 channel 0-7 a write belongs to; 8 = global registers."""
    reg, val = token >> 8 & 255, token & 255
    if reg == 8:                                   # key on/off
        return val & 7
    return reg & 7 if reg >= 0x20 else 8


def find_loop(events, max_period=295.0, tol=0.05):
    """events = [(time, token)] of all writes. Return (loop, channel_periods).

    loop is (start_time, period, matched_fraction) for the shortest period under
    which every channel's writes repeat (matched_fraction is the worst channel's,
    at least 0.97) from start_time to the end of the capture, else None.
    Channels are searched separately for candidate periods because their relative
    write order shifts between passes.
    """
    streams = {}
    for e in events:
        streams.setdefault(channel(e[1]), []).append(e)
    periods = {c: p for c, s in sorted(streams.items()) if (p := stream_loop(s))}
    by_token = {}
    for t, k in events:
        by_token.setdefault(k, []).append(t)
    by_token = [(channel(k), np.array(v)) for k, v in by_token.items()]
    t0, end = (events[0][0], events[-1][0]) if events else (0, 0)

    def score(period):
        """(start, worst channel's matched fraction after start, refined period)"""
        src, near, chans = [], [], []
        for ch, times in by_token:
            a = times[times + period <= end - tol]
            if not len(a):
                continue
            want = a + period
            i = np.clip(np.searchsorted(times, want), 0, len(times) - 1)
            j = np.maximum(i - 1, 0)
            src.append(a)
            chans.append(np.full(len(a), ch))
            near.append(np.where(np.abs(times[i] - want) < np.abs(times[j] - want), times[i], times[j]))
        src, near, chans = (np.concatenate(v) for v in (src, near, chans))
        ok = np.abs(near - src - period) <= tol
        if not ok.any():
            return None
        refined = float(np.median((near - src)[ok]))
        cell = ((src - t0) // 2.0).astype(int) * 10 + chans    # miss rate per 2 s and channel
        total, missed = np.bincount(cell), np.bincount(cell, weights=~ok)
        unsettled = np.flatnonzero((total >= 10) & (missed > 0.25 * total))
        start = t0 + 2.0 * (unsettled[-1] // 10 + 1) if len(unsettled) else t0
        # need two full passes, and a short loop that only covers a late section
        # (an ostinato bar) is not the loop of the whole piece
        if end - start < max(2 * period, 0.75 * (end - t0)):
            return None
        after = src >= start
        total, good = np.bincount(chans[after]), np.bincount(chans[after], weights=ok[after])
        busy = total >= min(100, total.max())
        return start, float((good[busy] / total[busy]).min()), refined

    candidates = sorted(p * k for p in periods.values() if p > 0.5
                        for k in range(1, int(max_period / p) + 1))
    scored = []
    for period in candidates:
        first = score(period)
        again = first and score(first[2])
        if again:
            scored.append((again[0], again[2], again[1]))
    for loop in scored:
        if loop[2] >= 0.97:
            return loop, periods
    return None, periods


def similarity(y, start, period):
    """Spectral correlation of two consecutive loop passes (waveforms differ in
    phase because channel write timing jitters by a few ms)."""
    m = min(period, OUT_RATE * 30, len(y) - start - period)

    def spectrum(at):
        frames = np.lib.stride_tricks.sliding_window_view(y[at:at + m], 2048)[::625]
        return np.log1p(np.abs(np.fft.rfft(frames * np.hanning(2048), axis=1))).ravel()

    return float(np.corrcoef(spectrum(start), spectrum(start + period))[0, 1])


def romset(path):
    """A set MAME can run from the user's own ROMs.  The prototype's sound board
    is the same, and not every MAME has its driver: its chips go in under Strike
    Force's names (MAME warns about the checksums and runs)."""
    romsets.write_mame_zip("strkforc", romsets.load(romsets.GAME), path / "strkforc.zip")


def write_wav(path, y):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(OUT_RATE)
        w.writeframes(np.clip(np.round(y), -32768, 32767).astype("<i2").tobytes())


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--work", type=Path, default=WORK / "record")
    ap.add_argument("--out", type=Path, default=WORK / "rip")
    ap.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    ap.add_argument("--reuse", action="store_true", help="reuse finished recordings in --work")
    args = ap.parse_args()
    args.work, args.out = args.work.resolve(), args.out.resolve()
    args.roms = args.work / "roms"
    romset(args.roms)

    def run_pass(tag, codes, window, trace=False):
        jobs = min(args.jobs, len(codes))
        with ThreadPoolExecutor(jobs) as pool:
            return list(pool.map(lambda i: record(f"{tag}-{i:02d}", codes[i::jobs], window, args, trace),
                                 range(jobs)))

    sounds, long_codes, noisy_preroll = {}, [], []
    print(f"pass 1: {len(CODES)} codes, {SHORT_WIN}s each")
    voices, keyed = {}, {}
    for wav, marks in run_pass("short", list(CODES), SHORT_WIN, trace=True):
        count = {}
        with open(wav.parent / "trace.txt") as f:
            for line in f:
                i, t, dev, reg, val = line.split()
                code = marks[int(i) - 1][0]
                c = count.setdefault(code, [0, 0, 0])
                c[int(dev)] += 1
                if dev == "0" and int(reg) == 8 and int(val) & 0x78:   # FM key on
                    keyed.setdefault(code, set()).add(int(val) & 7)
        for code, c in count.items():
            voices[code] = " ".join(n for n, k, least in (("cvsd", c[2], 200), ("dac", c[1], 200), ("fm", c[0], 60)) if k >= least)
        for code, raw, quiet, onset, last, total, _ in segments(wav, marks):
            if not quiet:
                noisy_preroll.append(code)
            if onset is None:
                continue
            if total - last < STILL_ACTIVE * REC_RATE:
                long_codes.append(code)
            else:
                end = min(last + int(0.15 * REC_RATE), total)
                sounds[code] = dict(y=condition(raw, onset, end), status="oneshot")
    long_codes.sort()
    print(f"pass 2: {len(long_codes)} codes still playing, {LONG_WIN}s each")
    if long_codes:
        for wav, marks in run_pass("long", long_codes, LONG_WIN, trace=True):
            events = {}
            with open(wav.parent / "trace.txt") as f:
                for line in f:
                    i, t, dev, reg, val = line.split()
                    if dev == "0":              # loop points from the sequencer's FM writes
                        events.setdefault(marks[int(i) - 1][0], []).append(
                            (float(t), int(reg) << 8 | int(val)))
            for code, raw, quiet, onset, last, total, at in segments(wav, marks):
                ended = total - last >= STILL_ACTIVE * REC_RATE
                end = min(last + int(0.15 * REC_RATE), total)
                s = sounds[code] = dict(y=condition(raw, onset, end), status="oneshot" if ended else "looping")
                loop, periods = (None, {}) if ended else find_loop(events.get(code, []))
                s["channel_loops"] = " ".join(f"{'ym*' if c == 8 else f'ym{c}'}:{p:.3f}"
                                              for c, p in periods.items())
                if loop:
                    # seconds -> output samples; cut 1 s into the repeating part so the
                    # intro's last notes have died away and the seam is clean
                    first = (loop[0] * REC_RATE - at - lead_in(onset)) / (REC_RATE / OUT_RATE)
                    period = int(round(loop[1] * OUT_RATE))
                    start = max(int(first), 0) + OUT_RATE
                    if start + period + OUT_RATE // 2 < len(s["y"]):
                        s["loop"] = (start, period, similarity(s["y"], start, period), loop[2])
    assert not noisy_preroll, f"board not silent before codes {noisy_preroll}"

    # one gain for the whole set keeps the original relative mix
    peak = max(np.abs(s["y"]).max() for s in sounds.values())
    gain = 32767 * 10 ** (-1 / 20) / peak
    print(f"{len(sounds)} sounds, global gain x{gain:.3f}")

    wavdir = args.out / "wav"
    wavdir.mkdir(parents=True, exist_ok=True)
    for old in wavdir.glob("*.wav"):
        old.unlink()

    rows, seen = [], {}
    for code in CODES:
        s = sounds.get(code)
        row = dict(code_hex=f"{code:03x}", dcs_playlist=code, status="silent", voices=voices.get(code, ""),
                   fm_channels="".join(map(str, sorted(keyed.get(code, ())))))
        if s:
            y, name = s["y"] * gain, f"{code:03x}h"
            loop = s.get("loop")
            if s["status"] == "oneshot":
                fade = min(len(y), OUT_RATE // 200)
                y[-fade:] *= np.linspace(1, 0, fade)
            if s["status"] == "looping" and not loop:
                y = y[:300 * OUT_RATE]      # no common loop point: keep five minutes
            if loop:
                start, length, alike, events_ok = loop
                row.update(loop_start_s=f"{start / OUT_RATE:.4f}", loop_length_s=f"{length / OUT_RATE:.4f}",
                           loop_events_match=f"{events_ok:.4f}", loop_audio_match=f"{alike:.3f}")
                write_wav(wavdir / f"{name}a.wav", y[:start])
                write_wav(wavdir / f"{name}b.wav", y[start:start + length])
                y = y[:start + length]      # whole sound = intro + one pass of the loop
            write_wav(wavdir / f"{name}.wav", y)
            digest = hashlib.sha1(np.round(y).astype("<i2").tobytes()).hexdigest()
            row.update(channel_loops_s=s.get("channel_loops", ""), status=s["status"], file=f"wav/{name}.wav", duration_s=f"{len(y) / OUT_RATE:.3f}",
                       peak_dbfs=f"{20 * np.log10(np.abs(y).max() / 32767 + 1e-9):.1f}",
                       identical_to=seen.get(digest, ""))
            seen.setdefault(digest, f"{code:03x}")
        rows.append(row)

    fields = ["code_hex", "dcs_playlist", "status", "voices", "fm_channels", "file", "duration_s", "peak_dbfs", "loop_start_s",
              "loop_length_s", "loop_events_match", "loop_audio_match", "channel_loops_s", "identical_to"]
    with open(args.out / "manifest.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fields, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    count = lambda st: sum(r["status"] == st for r in rows)
    print(f"oneshot {count('oneshot')}, looping {count('looping')}, silent {count('silent')}")


if __name__ == "__main__":
    main()
