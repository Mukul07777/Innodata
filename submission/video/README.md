# The demo video

`submission/Tugboat-demo.mp4`: about 2.5 minutes, 1080p, 30 fps. It has 13 animated scenes. The command
output shown is real (`cap/`). The voice is natural Indian English (en-IN-NeerjaExpressiveNeural, 10%
faster than normal), with word-by-word captions and a soft music bed that dips under the voice.

Rebuild it from this folder:

```sh
uv run --with edge-tts --with imageio-ffmpeg python tts.py          # voice + word timings (words.json)
uv run --with numpy python music.py 160                             # music bed, made from scratch
uv run --with playwright --with imageio-ffmpeg python make_video.py # frames + mix -> ../Tugboat-demo.mp4
```

`--preview` writes one still per scene instead of the video. Every animation is timed to the word that
introduces it, so a change to `narration.json` keeps the picture in step with the voice. Another voice:
`python tts.py en-US-AndrewMultilingualNeural +8%`.
