# Submission

- `Tugboat-deck.pptx`: the deck, on the hackathon's template (11 slides).
- `build_deck.py`: rebuilds the deck from the template and the evidence.
- `shots/`: the web app pages shown on the wireframes slide.
- `demo/`: the demo video's script, and the video once it is recorded.

## Rebuild the deck

```sh
uv run --with python-pptx python submission/build_deck.py
```

The script downloads the template once from tugboat.toml `[submission] deck_template` into `.cache/deck/`. To use a copy you already have, pass its path as the first argument. Every number on the slides comes from:

- `evidence/`: the census, and each task's `gates.json`;
- `seeds/`: the triage;
- `runs/*/ledger.sqlite`: tokens and dollars;
- `jobs/`: agent trajectories, for jobs that stopped on a rate limit;
- `tugboat.toml`: models and versions.

Rerun the script after a pipeline run and the deck is up to date.

Before you submit, fill in `team_name` and `team_leader` under `[submission]` in tugboat.toml, then rebuild. You can also type them on slide 1. Once the video is uploaded, set `demo_video` to its link; the deliverables slide then shows it as done.

## Retake the screenshots

```sh
cd tugboat-ui && npm run build && npx vite preview --port 4319 --strictPort --host 127.0.0.1
```

Then take the screenshots at 1440x900 with any browser, for example headless Edge:

```sh
msedge --headless=new --hide-scrollbars --window-size=1440,900 --screenshot=submission/shots/dashboard.png http://127.0.0.1:4319/dashboard
```

## Preview the slides

The template uses League Spartan. Google Slides and PowerPoint, with the font installed, show the deck as designed. A LibreOffice preview needs League Spartan installed as static weights: Regular, Medium and Bold.
