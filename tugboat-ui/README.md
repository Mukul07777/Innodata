# Tugboat web app

A light, multi-page React app that explains Tugboat in plain words: what it is, how a run is going, every task and its proof, the eight checks, agent results and costs. It runs on sample data until the pipeline's run log is connected.

Built with React 19 and JavaScript, Vite 8 and React Router 7.

## Run it

You need Node.js 20 or later.

On Windows, double-click `run.bat` in the top folder of the repository. It installs the packages when they are missing or out of date, starts the app and opens it in your browser.

From a terminal, in this folder:

```
npm install
npm run dev
```

The browser opens the app at http://localhost:5173. `npm run build` writes a static site to `dist/`, and `npm run preview` serves that build.

## Pages

| Address | Page |
| --- | --- |
| `/` | Home: what Tugboat is, the harbor picture, the problem, four steps, the eight checks, the five hero tasks |
| `/dashboard` | The run now: headline numbers, the channel board, activity, budget and rejections. **Play the next 10 minutes** replays recorded events; **Use your own run data** loads a JSON export |
| `/review` | Your review: the stops where a person approves, rejects, edits or redoes (needs `tugboat ui`; read-only from a static export) |
| `/tasks` | Every task as a card, with filters, search and the variety map |
| `/tasks/:id` | One task and all of its proof, for example `/tasks/no-color-env` |
| `/checks` | The eight checks as plain questions, and every task by every check |
| `/agent-tests` | How real AI agents did on each ready task, and what they miss |
| `/costs` | Cost per ready task, the funnel from ideas to ready tasks, tokens by stage, the declared models |
| `/how-it-works` | The eight stations and a glossary |

Every page ends with a link to the next one, so a first-time visitor can walk the app in order.

## Code

```
src/main.jsx        entry: router and styles
src/App.jsx         header, footer, routes, focus and scroll on page change
src/run.jsx         run state shared by all pages: sample data, the replay, loaded data
src/data.js         sample data, in the run log's shape
src/lib.js          helpers for status, checks and numbers
src/ui.jsx          shared pieces: status pill, check dots, bars, figures, icons, pixel tug logo, next-page link
src/pixel.js        draws the pixel-art harbor: the sunset hero, the dusk band and the night footer
src/PixelScene.jsx  puts a picture on a canvas, animates it and keeps it sharp at any size
src/pages/*.jsx     one file per page
src/styles.css      all styles: cream pages, serif headlines and the harbor colours
```

## Real data

The app reads one object shaped like `src/data.js`. To try a real run, paste its JSON export into **Use your own run data** on the dashboard; it stays in the page until you reload. To make it permanent, replace `src/data.js`, or fetch the export in `src/run.jsx`.
