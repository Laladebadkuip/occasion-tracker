# Occasion Tracker

A private dashboard for used car listings across European sites. It runs on your own computer and opens in your browser at http://localhost:8642. Nothing is online.

## Online version (GitHub, works on your phone)

GitHub Actions checks the sites every 15 minutes (or hourly/daily, as set on the page) and saves the results to the `data` branch. GitHub Pages serves the dashboard at `https://<username>.github.io/occasion-tracker/`. Your PC can stay off.

One-time setup:
1. Repo Settings > Pages > Source: **GitHub Actions**.
2. Open the dashboard, tap the gear icon, and paste a fine-grained token (github.com/settings/personal-access-tokens/new): only this repository, permissions **Contents: Read and write** and **Actions: Read and write**. The token stays on that device. Do this once on each device you want to edit from; viewing works without it.

Notes: GitHub can start scheduled runs a few minutes late. Some sites block GitHub's servers; their status line on the page then shows "blocked".

## Run it on your own computer instead

**Windows:** install Python from https://www.python.org/downloads/ (tick "Add python.exe to PATH"), then double-click `start.bat`.
**Mac/Linux:** run `./start.sh`.

Keep the window open while you want listings to refresh. Close it to stop. Your cars, listings and price history are saved in `tracker.db` next to these files, so they survive restarts.

## Using it

- **+ Add car**: make and model (for example Lotus / Elise), the countries and sites to search, and optional filters. Empty filters mean "show everything".
- **Country chips** on a car's page switch countries on or off right away.
- **Refresh** (top bar): every minute, hour, day, or only manually. Frequent refreshes only check the newest page of each site; a full scan runs at most once an hour. Sites may block you if you refresh every minute for long.
- **Price history**: per listing (button on each card) and the model's median, average and price range over time (tab). History builds up with each full scan.
- Each site's status shows under the country chips. A red message means that site blocked a request or changed its layout; other sites keep working.

## Sites

AutoScout24, Marktplaats, 2dehands, Mobile.de, Gaspedaal, AutoTrack, Kleinanzeigen, AutoUncle, Classic Trader, Car & Classic, Classic Driver, PistonHeads, Collecting Cars (live auctions), SELOC classifieds. See `docs/lotus-sources.md` for which sites matter most for a Lotus Elise and why.

## For developers

Each site is one file in `sources/` following the contract in `sources/base.py`. Tests: `python -m unittest discover -s tests`.
