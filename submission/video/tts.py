"""The narration: one mp3 per scene from narration.json, plus durations.json and words.json (when each
word is spoken, for the captions and for timing the animations).

    uv run --with edge-tts --with imageio-ffmpeg python tts.py [voice] [rate]
    (default en-IN-NeerjaExpressiveNeural, +10%)
"""
import asyncio, json, re, subprocess, sys
from pathlib import Path

import edge_tts, imageio_ffmpeg

HERE = Path(__file__).resolve().parent
VOICE = sys.argv[1] if len(sys.argv) > 1 else "en-IN-NeerjaExpressiveNeural"
RATE = sys.argv[2] if len(sys.argv) > 2 else "+10%"
scenes = json.loads((HERE / "narration.json").read_text(encoding="utf-8"))
(HERE / "audio").mkdir(exist_ok=True)
words = {}


async def one(name, text):
    c = edge_tts.Communicate(text, VOICE, rate=RATE, boundary="WordBoundary")
    w = []
    with open(HERE / "audio" / f"{name}.mp3", "wb") as f:
        async for chunk in c.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                w.append([round(chunk["offset"] / 1e7, 3), round(chunk["duration"] / 1e7, 3), chunk["text"]])
    words[name] = w


async def main():
    for name, text in scenes:
        await one(name, text)

asyncio.run(main())
ff, durs = imageio_ffmpeg.get_ffmpeg_exe(), {}
for name, _ in scenes:
    err = subprocess.run([ff, "-i", str(HERE / "audio" / f"{name}.mp3")], capture_output=True, text=True).stderr
    h, m, s = re.search(r"Duration: (\d+):(\d+):([\d.]+)", err).groups()
    durs[name] = round(int(h) * 3600 + int(m) * 60 + float(s), 2)
(HERE / "durations.json").write_text(json.dumps(durs, indent=1))
(HERE / "words.json").write_text(json.dumps(words))
print(durs, round(sum(durs.values()), 1))
