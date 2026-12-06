"""The narration: one mp3 per scene from narration.json, and durations.json for make_video.py.

    uv run --with edge-tts --with imageio-ffmpeg python tts.py [voice]   (default en-IN-PrabhatNeural)
"""
import asyncio, json, re, subprocess, sys
from pathlib import Path

import edge_tts, imageio_ffmpeg

HERE = Path(__file__).resolve().parent
VOICE = sys.argv[1] if len(sys.argv) > 1 else "en-IN-PrabhatNeural"
scenes = json.loads((HERE / "narration.json").read_text(encoding="utf-8"))
(HERE / "audio").mkdir(exist_ok=True)


async def main():
    for name, text in scenes:
        await edge_tts.Communicate(text, VOICE).save(str(HERE / "audio" / f"{name}.mp3"))

asyncio.run(main())
ff, durs = imageio_ffmpeg.get_ffmpeg_exe(), {}
for name, _ in scenes:
    err = subprocess.run([ff, "-i", str(HERE / "audio" / f"{name}.mp3")], capture_output=True, text=True).stderr
    h, m, s = re.search(r"Duration: (\d+):(\d+):([\d.]+)", err).groups()
    durs[name] = round(int(h) * 3600 + int(m) * 60 + float(s), 2)
(HERE / "durations.json").write_text(json.dumps(durs, indent=1))
print(durs)
