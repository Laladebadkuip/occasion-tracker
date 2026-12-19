"""Exercise the GitHub Pages UI with fake data in a real browser, without GitHub credentials."""
import json
import os
from pathlib import Path
import shutil
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright, expect

SHOTS = os.environ.get("SMOKE_SHOTS")  # optional folder for screenshots
ASSETS = Path(__file__).resolve().parents[1] / "static"
PAGE = "https://demo.github.io/occasion-tracker/"
CAR = dict(id=1, make="Lotus", model="Elise", label="Elise", countries=["NL"], sources=["one"])
COMMON = dict(active=1, source="one", source_name="One", first_seen=1000, last_seen=1300,
              currency="EUR", url="https://example.org/", price=35000)
ROWS = [
    dict(COMMON, id="one:1", title="Lotus Elise A", listed_at=1500, year=2004, mileage=40000, bhp=189,
         country="NL", color="Blue", drive="LHD", gear="Manual", fuel="Petrol", bhp_estimated=True),
    dict(COMMON, id="two:2", source="two", title="Lotus Elise B " + "Sport Touring " * 8,
         source_name="A dealer with a very long site name", first_seen=1695408300, year=2017, mileage=99000,
         price=105000, previous_price=107000, country="GB", color="Yellow", color_estimated=True,
         drive="RHD", gear="Automatic", fuel="Diesel", bhp=217),
    dict(COMMON, id="one:3", title="Lotus Elise C", country="NL", mileage=None, bhp=None),
]
STATE = dict(cars=[dict(CAR, active=3, source_status=[])], generated=1500, last_refresh=1450,
             listings={"1": ROWS}, countries={"NL": "Netherlands", "GB": "United Kingdom"},
             sources=[{"key": "one", "name": "One"}, {"key": "two", "name": "Two"}])


DAY = 86400
AUCTIONS = [
    dict(COMMON, id="house:1", source="house", source_name="Auction House", title="Lotus Elise D", active=1, auction=1,
         sale_state="upcoming", sale_at=1500 + 9 * DAY, price=14000, price_eur=16380, currency="GBP", country="GB",
         price_type="estimate", estimate="£14,000 - £16,000", year=1999, mileage=61000, color="Green"),
    dict(COMMON, id="house:2", source="house", source_name="Auction House", title="Lotus Elise E", active=1, auction=1,
         sale_state="live", sale_at=1500 + DAY, price=None, price_eur=None, price_type="", country="IE", year=2002),
    dict(COMMON, id="house:3", source="house", source_name="Auction House", title="Lotus Elise F", active=0, auction=1,
         sale_state="sold", sale_at=1500 - 30 * DAY, price=500000, price_eur=112000, currency="PLN", country="PL",
         price_type="sold", year=2001),
    dict(COMMON, id="house:4", source="house", source_name="Auction House", title="Lotus Elise G", active=0, auction=1,
         sale_state="sold", sale_at=1500 - 60 * DAY, price=None, price_eur=None, price_type="", country="GB", year=2003),
]
AUCTION_STATE = dict(STATE, listings={"1": ROWS + AUCTIONS},
                     countries=dict(STATE["countries"], IE="Ireland", PL="Poland"),
                     sources=STATE["sources"] + [{"key": "house", "name": "Auction House", "domain": "house.example"}])


def check_auctions(page, cards, width):
    """The tag, the filter and the past results of auction lots, in every layout."""
    expect(cards).to_have_count(5)
    expect(cards.locator(".badge.auction")).to_have_count(2)
    page.locator("#filter-toggle").click()
    page.locator('label:has(input[name="sale"][value="regular"])').click()
    expect(cards).to_have_count(3)
    expect(cards.locator(".badge.auction")).to_have_count(0)
    page.locator("#filter-reset").click()
    page.locator('label:has(input[name="sale"][value="auction"])').click()
    expect(cards).to_have_count(2)
    expect(cards.filter(has_text="Lotus Elise D").locator(".price-kind")).to_have_text("Estimate £14,000 - £16,000")
    expect(cards.filter(has_text="Lotus Elise E").locator(".price-kind")).to_have_text("No bids yet")
    page.locator("#past-results").click()
    expect(cards).to_have_count(4)
    expect(cards.filter(has_text="Lotus Elise F").locator(".price-kind")).to_have_text("Sale price")
    expect(cards.filter(has_text="Lotus Elise F").locator(".when")).to_contain_text("Sold")
    expect(cards.filter(has_text="Lotus Elise G").locator(".price-kind")).to_have_text("Price not published")
    expect(page.locator("#past-results")).to_have_count(0)
    for layout in ("list", "compact", "grid"):
        page.locator(f'[data-view="{layout}"]').click()
        expect(page.locator("#results")).to_have_attribute("data-layout", layout)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (layout, width)
        outside = cards.evaluate_all("""cards => cards.flatMap(card => {
          const c = card.getBoundingClientRect();
          return [...card.querySelectorAll('.price, .price-kind, .visit, .title, .when, .badge')].filter(n => {
            const b = n.getBoundingClientRect();
            return b.width && (b.left < c.left - 1 || b.right > c.right + 1 || b.bottom > c.bottom + 1);
          }).map(n => n.className);
        })""")
        assert not outside, (layout, width, outside)
        overlap = cards.evaluate_all("""cards => cards.filter(card => {
          const p = card.querySelector('.price-row').getBoundingClientRect(), v = card.querySelector('.visit').getBoundingClientRect();
          return p.right > v.left + 1 && p.left < v.right - 1 && p.bottom > v.top + 1 && p.top < v.bottom - 1;
        }).length""")
        assert not overlap, (layout, width, "price overlaps the link")
        if SHOTS:
            page.wait_for_timeout(250)
            page.locator("#results").screenshot(path=f"{SHOTS}/{width}-{layout}.png")


def check_columns(page, cards, width):
    expect(cards.locator(".when", has_text="Listed")).to_have_count(1)
    expect(cards.locator(".when", has_text="Found 22 Sept 2023, 18:45")).to_have_count(1)
    for layout in ("list", "compact", "grid"):
        page.locator(f'[data-view="{layout}"]').click()
        expect(page.locator("#results")).to_have_attribute("data-layout", layout)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (layout, width)
        for row in cards.locator(".byline").evaluate_all("""rows => rows.map(row => {
          const box = row.getBoundingClientRect(), time = row.querySelector('.when').getBoundingClientRect();
          const paint = row.querySelector('.paint')?.getBoundingClientRect();
          return [time.left - box.left, paint ? box.right - paint.right : 0,
                  paint ? paint.left - time.right : 0, paint ? paint.top - time.top : 0];
        })"""):
            left, right, gap, offset = row
            assert abs(left) < 1 and abs(right) < 1 and gap >= 0 and abs(offset) < 1, (layout, width, row)
        for selector, count in ((".paint", 2), (".when", 3)):
            points = cards.locator(selector).evaluate_all("""nodes => nodes.map(n => {
              const card = n.closest('article').getBoundingClientRect(), box = n.getBoundingClientRect();
              const label = n.querySelector('.clamp1');
              return [box.x-card.x, box.y-card.y, box.width, box.height, label.scrollWidth-label.clientWidth];
            })""")
            assert len(points) == count
            for x, y, w, h, clipped in points:
                assert w > 0 and h > 0 and clipped <= 1, (layout, width, selector, points)
                assert abs(x-points[0][0]) < 1 and abs(y-points[0][1]) < 1, (layout, width, selector, points)


def check(browser, width, state=STATE):
    page = browser.new_page(viewport={"width": width, "height": 850}, timezone_id="UTC")
    page.set_default_timeout(6000)
    requests, errors = [], []
    page.on("pageerror", lambda error: errors.append(str(error)))

    def route(request):
        url = urlsplit(request.request.url)
        if request.request.method != "GET":
            errors.append("unexpected write " + url.path)
            return request.abort()
        if url.hostname == "demo.github.io":
            asset = ASSETS / (Path(url.path).name if not url.path.endswith("/") else "index.html")
            return request.fulfill(path=asset)
        if url.hostname == "raw.githubusercontent.com":
            requests.append(url.path)
            payload = {"config.json": {"cars": [CAR], "interval": "hour"}, "state.json": state,
                       "1.json": {"prices": {}, "snapshots": []}}[Path(url.path).name]
            return request.fulfill(json=payload, headers={"Access-Control-Allow-Origin": "*"})
        return request.abort()

    page.route("**/*", route)
    try:
        page.goto(PAGE)
        cards = page.locator("article.card")
        if state is AUCTION_STATE:
            check_auctions(page, cards, width)
            assert not errors, errors
            print(f"Verified auctions at {width}px")
            return
        expect(cards).to_have_count(3)
        baseline = requests.copy()
        check_columns(page, cards, width)
        page.locator("#filter-toggle").click()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), "horizontal overflow"
        page.locator('[data-select-all="country"]').click()
        page.locator('label:has(input[name="country"][value="GB"])').click()
        expect(cards).to_have_count(2)
        page.locator("#filter-reset").click()
        page.locator('[name="price-max"]').fill("32000")
        expect(cards).to_have_count(0)
        page.locator("#filter-reset").click()
        page.locator('[name="mileage-max"]').fill("50000")
        expect(cards).to_have_count(2)
        expect(cards.first.locator(".facts")).to_contain_text("≈189")
        page.locator('[name="bhp-min"]').fill("200")
        expect(cards).to_have_count(1)
        expect(cards.first).to_contain_text("Lotus Elise C")
        page.locator("#filter-reset").click()
        expect(cards).to_have_count(3)
        blue = page.locator('label:has(input[name="color"][value="Blue"])')
        yellow = page.locator('label:has(input[name="color"][value="Yellow"])')
        blue.click()
        expect(cards).to_have_count(1)
        expect(cards.first.locator(".paint")).to_have_text("Blue")
        yellow.click()
        expect(cards).to_have_count(2)
        expect(cards.locator(".paint")).to_have_count(2)
        blue.click()
        expect(cards).to_have_count(1)
        expect(cards.first.locator(".paint")).to_have_text("≈ Yellow")
        yellow.click()
        expect(cards).to_have_count(3)
        page.locator('label:has(input[name="country"][value="NL"])').click()
        blue.click()
        expect(cards).to_have_count(1)
        page.locator("#filter-reset").click()
        expect(cards).to_have_count(3)
        for field, value in (("country", "NL"), ("drive", "LHD"),
                             ("source", "one"), ("gear", "manual"), ("fuel", "petrol")):
            page.locator(f'label:has(input[name="{field}"][value="{value}"])').click()
            expect(cards).to_have_count(2)
            page.locator("#filter-reset").click()
            expect(cards).to_have_count(3)
        page.locator('[name="year-max"]').fill("2003")
        expect(cards).to_have_count(1)
        assert baseline == requests, "a filter triggered a network read"
        page.reload()
        expect(cards).to_have_count(3)
        assert not errors, errors
        print(f"Verified {width}px with no API calls on filter changes")
    finally:
        if errors:
            print(errors)
        page.close()


if __name__ == "__main__":
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"))
        for width in (1440, 1280, 900, 768, 440, 375, 320):
            check(browser, width)
            check(browser, width, AUCTION_STATE)
        browser.close()
