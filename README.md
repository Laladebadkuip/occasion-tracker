# Occasion Tracker

A dashboard for used car listings across European sites. Run it on GitHub Pages or on your own computer.

## Online version (GitHub, works on your phone)

GitHub Actions checks the sites as often as set on the page (hourly by default) and saves the results to the `data` branch. GitHub Pages serves the dashboard at `https://<username>.github.io/occasion-tracker/`. Your PC can stay off.

One-time setup:
1. Repo Settings > Pages > Source: **GitHub Actions**.
2. Open the dashboard, tap the gear icon, and paste a fine-grained token (github.com/settings/personal-access-tokens/new): only this repository, permissions **Contents: Read and write** and **Actions: Read and write**. The token stays on that device. Do this once on each device you want to edit from; viewing works without it.
3. Repo Settings > Environments > **New environment**, name it `hourly-clock`, tick **Wait timer**, enter 55 minutes and save. Without this timer the hourly clock does not run.

In hourly mode, a self-renewing clock does the timing: the **Hourly clock** workflow waits 55 minutes, starts the supplemental refresh and, around five past the hour, the main scan. When the scan ends, it books the next clock. GitHub drops most scheduled starts, so the checks at minutes 07, 22, 37 and 52 are only a backup that also restarts a broken clock. This also means the 15-minute setting often runs less often than that. The first eligible run in each hour performs a full scan and later runs skip collection. Check the last successful refresh on the dashboard and individual website statuses for coverage.

## New listing alerts on iPhone

The GitHub Pages version supports Web Push on iOS 16.4 or newer. The collector keeps its existing schedule. You can close the app and turn off your computer after setup.

1. In Safari, open your dashboard and choose **Share → Add to Home Screen**. Enable **Open as Web App** if shown, then tap **Add**.
2. Launch **Occasions** from the Home Screen, tap the bell, choose **Turn on alerts** and allow notifications.
3. Tap **Copy setup value**, then **New secret**. Sign in to GitHub as a repository administrator. Name the repository Actions secret `WEB_PUSH`, paste the value and choose **Add secret**. To replace a phone, use **Manage secrets** and update the existing secret. No GitHub token is needed in the dashboard.
4. The next successful collector check triggers a welcome notification. To test sooner, go to **Actions → New listing alerts → Run workflow** on `main`. This checks the latest export without starting another scan. Return to the bell and tap **Check status**.

The setup value is private. It contains the subscription and its signing key. Keep it out of repository files, issues, chat and Actions variables. The dashboard keeps the copyable value in memory until confirmation or reload. If you lose it before saving, reset alerts and repeat setup. One phone is supported at a time. To stop, turn off alerts using the bell and delete the corresponding GitHub Actions secret.

Alerts cover active, newly seen cars across saved searches. They use default model exclusions and group likely cross-posts. Temporary dashboard filters do not affect alerts. Existing stock, price edits and sold results are skipped. Up to three new cars get separate alerts with links. Larger batches get one summary. The public `data/push-status.json` checkpoint holds a random pairing identifier, scan time and, if needed, retry tags or an expiry flag. No subscription or private key is published. To stop alerts for one car, tap the bell and turn off its switch; this needs the GitHub token in Settings. The choice is stored as `alerts_off` in the public `config.json` and takes effect from the next check, and listings found while a car is off are not sent later.

To run the offline push tests with Node 24, use `npm ci --prefix notifications --ignore-scripts` followed by `npm test --prefix notifications`.

## Run it on your own computer instead

**Windows:** install Python from https://www.python.org/downloads/ (tick "Add python.exe to PATH"), then double-click `start.bat`.
**Mac/Linux:** run `./start.sh`.

Keep the window open while you want listings to refresh. Close it to stop. Your cars, listings and price history are saved in `tracker.db` next to these files, so they survive restarts.

## Using it

- Add a make and model. Each full scan checks every supported website and country for each saved car, including the UK. A site can still block requests or cap its search results.
- Cards and alerts show a short car name, such as **Lotus Elise S2 111R**, in place of the seller's headline. On a computer, hover over the name to read the original headline; search finds words in both. The pencil beside the name lets you set your own, and its reset arrow brings the short name back.
- Open Filters on the Listings tab to narrow the downloaded ads by mileage, build year, bhp, euro price, listing type, country, website, exterior color and fuel. Bounds are inclusive. Countries and websites start with everything ticked, except the United Kingdom, so UK ads stay out of the list until you tick it. Untick what you do not want, or untick **All countries** and pick a few. The totals, the counts on the series buttons, the price history and the alerts still include UK cars. The lists only offer what the ads contain, and a list with a single option, such as fuel when every car runs on petrol, stays hidden. Select **Unknown** to include cars without a known exterior color in a color filter. Missing values for other fields stay visible. Reloading clears these selections.
- Tap the heart on a listing to make it a favorite, and **Favorites** beside Filters to see only those. Tap the pin to keep a listing at the top, whatever the sort order. Other filters still apply to pinned cars, but the unticked United Kingdom does not hide them, nor your favorites when you ask for those. When a favorite is sold, the Favorites view offers to show it. Both marks count for the same car on every site. On GitHub Pages they use the token in Settings and are shared across devices through the public `config.json`. On the local Python server they stay in this browser.
- The circle at the bottom right of a photo shows the exterior color. A question mark means the color is unknown. Hover or focus the circle to see its name and whether it was estimated or set manually.
- In the grid view, click the pencil beside a listing title to edit the name, series, version, build year, mileage in km, bhp, price, exterior color, fuel or country. The editor lies over the card and scrolls, so the rest of the page stays in place. Press **Cancel** or Escape to close it. The list and compact views have no editor. Use the reset arrow beside any manual value and save to return that field to the latest scan. The price is in the ad’s own currency, and a corrected price lasts until the seller changes the price. The median and lowest price use it, the recorded price history does not.
- Your labels apply to the same car on every site, including ads found later. Only the name stays with the one ad. A labelled car moves to the matching series tab and filters.
- The Lotus Elise and Lotus Exige have version buttons under each series, such as **Sport 350** or **Cup / S 260**. The version comes from the ad's text, or else from its build year and power. **Other** holds cars that do not say enough, engine swaps and tuned cars without a version name.
- Elises built from 1996 to 1999 without a stated series are marked **Series 1 (estimated)**. A series taken from the build year alone shows as estimated in the editor, and you can change it there.
- In the grid view, click the photo circle for a quick color change. In the other views the circle only shows the color. Search, tabs, filters, sorting and grouping use your corrections. On GitHub Pages, edits use the token in Settings and are shared across devices through `config.json` on the public data branch. On the local Python server, edits stay in this browser.
- The collector reads advertised power and converts units to bhp. When the model and version give enough evidence, it can estimate factory power for a Lotus Elise or Exige. An ≈ marks estimated power. Figures far below any factory Exige are ignored, because some sites show kW as bhp. The collector revisits Elise and Exige detail pages weekly, including cars with a known color. Seller paint fields take priority over estimates from headlines, photos or matching ads on other sites. Cross-site matching requires the same country, year, mileage, currency and price.
- Photo checks use Pillow on the collector, with up to 96 images and a 38-second budget per car per full scan. An unclear photo leaves the color unknown. The collector saves the result, not the image.
- Cars from an auction site carry an **Auction** tag. Filters > Listing type shows only auctions or only regular sales. A lot shows its current bid, estimate or sale price with the closing or sale date. Results of the last 12 months sit behind **Show sold**. Bids, estimates and results never count in the median price.
- One car advertised on several sites appears as one card with a **+1** button. Ads match by year, mileage and price, and small differences are allowed when other facts agree, such as the same paint, town or an unrounded number. The matching also allows for build years one apart, prices in another currency, miles shown as km, a missing year or mileage, and aggregators that list one car twice. Ads in different countries match only as exact copies, though an extra ad that contradicts nothing may still join a car. The series, color and steering side must not contradict each other, except in clear cases such as identical ads with different paint. Auctions are never grouped. **Show all ads** turns grouping off.
- Price history and market statistics cover the complete search. The card button opens an individual ad’s price history.
- In the iPhone Home Screen app, swipe down from the top of the page to load the latest results. Your filters stay as they are. It does not start a new scan; the circular arrow button does that.

## Sites

AutoScout24, Marktplaats, 2dehands, Mobile.de, Gaspedaal, AutoTrack, Kleinanzeigen, AutoUncle, Classic Trader, Car & Classic, Classic Driver, PistonHeads, Collecting Cars (live auctions), SELOC classifieds, viaBOVAG, AutoWereld, LotusForSale, Allon White, Hilton & Moss, Hofmann’s, Youcar, ParuVendu, Luxauto, UK Sports Cars, Vertar and Leparking.

Added in December 2026:
- Marketplaces: L’argus and LesAnciennes (FR), Automobile.it (IT), Coches.net and Wallapop (ES), Standvirtual (PT), Otomoto (PL), Autovit (RO), Mobile.bg (BG), Használtautó (HU), Autobazar.EU (SK), Avto.net (SI), Auto24 (EE), Autoplius (LT), Bilweb (SE), Bilbasen and DBA (DK), DoneDeal (IE), eBay (UK and Europe).
- Auction houses: Iconic Auctioneers, H&H Classics, Historics, Mathewsons, Manor Park Classics, Anglia Car Auctions, Brightwells (UK) and Route 66 Auctions (BE).
- Clubs and forums: Club Lotus (UK), Club Lotus France, Lotus-Forum.de and LotusElan.net (Elan only).
- Sites that Leparking takes its adverts from: Annonces-Automobile, Autocadre, AutoEasy, Simplicicar, CarJager and Veitura (FR), PKW.de (DE), Petitesannonces.ch (CH), AA Cars, Premier GT and Redline Specialist Cars (UK).

The new sources make ordinary requests and follow each site's robots.txt. A site that refuses shows as Blocked, with a link to open the search yourself.

**eBay** is searched twice a day, however often you refresh (a failed search is retried at the next full scan). It covers GB, DE, FR, IT, ES, NL, BE, AT, CH, IE and PL on their own eBay sites, and cars located in LU (via eBay France), PT (via eBay Spain), DK, SE, HU, RO, BG, SK, SI, EE and LT (via eBay Germany). It needs a key from eBay, because its terms do not allow reading the web pages automatically. One free key covers all these countries. Create a production keyset at https://developer.ebay.com, then add it under repo Settings > Secrets and variables > Actions as `EBAY_CLIENT_ID` and `EBAY_CLIENT_SECRET`. Each search reads mileage and details for up to 80 adverts.

See `docs/lotus-sources.md` for which sites matter most for a Lotus Elise and why. The buyer's guides for the [Elise](docs/lotus-elise-guide.md) and the [Exige](docs/lotus-exige-guide.md) explain the versions.

## For developers

Each site is one file in `sources/` following the contract in `sources/base.py`. Tests: `python -m unittest discover -s tests`.
