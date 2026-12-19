# Occasion Tracker

A dashboard for used car listings across European sites. Run it on GitHub Pages or on your own computer.

## Online version (GitHub, works on your phone)

GitHub Actions checks the sites every 15 minutes (or hourly/daily, as set on the page) and saves the results to the `data` branch. GitHub Pages serves the dashboard at `https://<username>.github.io/occasion-tracker/`. Your PC can stay off.

One-time setup:
1. Repo Settings > Pages > Source: **GitHub Actions**.
2. Open the dashboard, tap the gear icon, and paste a fine-grained token (github.com/settings/personal-access-tokens/new): only this repository, permissions **Contents: Read and write** and **Actions: Read and write**. The token stays on that device. Do this once on each device you want to edit from; viewing works without it.

In hourly mode, GitHub Actions checks at minutes 07, 22, 37 and 52 and after the supplemental job finishes. The first eligible run in each hour performs a full scan. Later runs skip collection if the hour is covered. GitHub can delay or drop scheduled jobs. Check the last successful refresh on the dashboard and individual website statuses for coverage.

## Run it on your own computer instead

**Windows:** install Python from https://www.python.org/downloads/ (tick "Add python.exe to PATH"), then double-click `start.bat`.
**Mac/Linux:** run `./start.sh`.

Keep the window open while you want listings to refresh. Close it to stop. Your cars, listings and price history are saved in `tracker.db` next to these files, so they survive restarts.

## Using it

- Add a make and model. Each full scan checks every supported website and country for each saved car, including the UK. A site can still block requests or cap its search results.
- Open Filters on the Listings tab to narrow the downloaded ads by country, website, exterior color, fuel, transmission, steering side, mileage, build year, bhp and euro price. Bounds are inclusive. Selecting a color requires a matching color tag. Missing values for other fields stay visible. Reloading clears these selections.
- The collector reads advertised power and converts units to bhp. When the model and version give enough evidence, it can estimate factory power for a Lotus Elise. The collector revisits Elise detail pages weekly, including cars with a color tag. Seller paint fields take priority over search results and photo estimates. An ≈ marks an estimate, including values inferred from headlines, photos or matching ads on other sites. Cross-site matching requires the same country, year, mileage, currency and price.
- Photo checks use Pillow on the collector, with up to 96 images and a 38-second budget per car per full scan. An unclear photo leaves the color unknown. The collector saves the result, not the image.
- Price history and market statistics cover the complete search. The card button opens an individual ad’s price history.

## Sites

AutoScout24, Marktplaats, 2dehands, Mobile.de, Gaspedaal, AutoTrack, Kleinanzeigen, AutoUncle, Classic Trader, Car & Classic, Classic Driver, PistonHeads, Collecting Cars (live auctions), SELOC classifieds, viaBOVAG, AutoWereld, LotusForSale, Allon White, Hilton & Moss, Hofmann’s, Youcar, ParuVendu, Luxauto and UK Sports Cars. See `docs/lotus-sources.md` for which sites matter most for a Lotus Elise and why.

## For developers

Each site is one file in `sources/` following the contract in `sources/base.py`. Tests: `python -m unittest discover -s tests`.
