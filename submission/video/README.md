# The demo video

`submission/Tugboat-demo.mp4`: about 4 minutes, 1920x1080, light theme, narrated in Indian English
(Microsoft's neural voice en-IN-PrabhatNeural, through edge-tts).

Every terminal on screen shows real output captured on 6 Dec 2026 from this repository (`cap/`):
`tugboat doctor`, `tugboat status --run groq-run-3`, a review decision, and Harbor 0.25.0's nop and
oracle runs on no-color-env.

Rebuild (from this folder; needs Microsoft Edge):

```sh
uv run --with edge-tts --with imageio-ffmpeg python tts.py                      # narration (or: tts.py en-IN-NeerjaNeural)
uv run --with playwright --with imageio-ffmpeg python make_video.py            # the video
uv run --with playwright --with imageio-ffmpeg python make_video.py --preview  # one still per scene
```

`narration.json` holds the script, one entry per scene.
