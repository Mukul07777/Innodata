"""A soft, upbeat music bed for the demo video, made from scratch (no samples, no licence questions).

    uv run --with numpy python music.py SECONDS      -> audio/music.wav

Four chords (Cmaj9, Am9, Fmaj9, G6) at 100 bpm: a warm pad, a plucked arpeggio, a soft kick and a
light shaker. make_video.py mixes it far below the voice and ducks it further while she speaks.
"""
import sys, wave
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
SR, BPM = 48000, 100
SECONDS = float(sys.argv[1]) if len(sys.argv) > 1 else 160
beat = 60 / BPM
n = int(SR * SECONDS)
t = np.arange(n) / SR
out = np.zeros((n, 2))
rng = np.random.default_rng(7)


def hz(m):
    return 440 * 2 ** ((m - 69) / 12)


# MIDI notes per chord: pad voicing and arpeggio pattern
CHORDS = [([48, 55, 59, 62, 64], [60, 64, 67, 71, 74, 71, 67, 64]),   # Cmaj9
          ([45, 52, 55, 59, 60], [57, 60, 64, 67, 71, 67, 64, 60]),   # Am9
          ([41, 48, 52, 55, 57], [53, 57, 60, 64, 67, 64, 60, 57]),   # Fmaj9
          ([43, 50, 55, 59, 64], [55, 59, 62, 64, 67, 64, 62, 59])]   # G6
bar = 4 * beat


def add(sig, start, pan=0.0, gain=1.0):
    i = int(start * SR)
    if i >= n:
        return
    sig = sig[: n - i] * gain
    out[i:i + len(sig), 0] += sig * (1 - pan) / 2 ** 0.5
    out[i:i + len(sig), 1] += sig * (1 + pan) / 2 ** 0.5


k = 0
while k * bar < SECONDS:
    pad, arp = CHORDS[k % 4]
    s = k * bar
    # pad: soft detuned sines with slow swell
    L = int(bar * SR * 1.15)
    tt = np.arange(L) / SR
    env = np.minimum(tt / 0.6, 1) * np.exp(-tt / 6) * np.minimum(1, (bar * 1.15 - tt) / 0.5).clip(0)
    sig = sum(np.sin(2 * np.pi * hz(m) * tt) + 0.5 * np.sin(2 * np.pi * hz(m) * 1.003 * tt) for m in pad)
    add(sig * env * 0.05, s, pan=-0.2)
    # arpeggio: eighth-note plucks
    for j, m in enumerate(arp):
        L = int(0.9 * SR)
        tt = np.arange(L) / SR
        pl = (np.sin(2 * np.pi * hz(m + 12) * tt) + 0.3 * np.sin(4 * np.pi * hz(m + 12) * tt)) * np.exp(-tt / 0.22)
        add(pl * 0.11, s + j * beat / 2, pan=0.35 if j % 2 else -0.1)
    # soft kick on 1 and 3, shaker on off-beats
    for b in range(4):
        if b % 2 == 0 and k >= 1:
            L = int(0.35 * SR)
            tt = np.arange(L) / SR
            f = 50 + 70 * np.exp(-tt / 0.04)
            add(np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-tt / 0.12) * 0.55, s + b * beat)
        if k >= 2:
            L = int(0.08 * SR)
            tt = np.arange(L) / SR
            nz = rng.standard_normal(L)
            nz = nz - np.convolve(nz, np.ones(4) / 4, "same")  # crude high-pass
            add(nz * np.exp(-tt / 0.02) * 0.05, s + b * beat + beat / 2, pan=0.4)
    k += 1

# gentle fade in and out, normalise
fade = np.minimum(1, t / 2.5) * np.minimum(1, (SECONDS - t) / 4).clip(0)
out *= fade[:, None]
out /= np.abs(out).max() * 1.12
(HERE / "audio").mkdir(exist_ok=True)
with wave.open(str(HERE / "audio" / "music.wav"), "wb") as w:
    w.setnchannels(2)
    w.setsampwidth(2)
    w.setframerate(SR)
    w.writeframes((out * 32767).astype("<i2").tobytes())
print("music", SECONDS, "s")
