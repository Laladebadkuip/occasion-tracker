"""Exercise the GitHub Pages UI with fake data in a real browser, without GitHub credentials."""
import json
from pathlib import Path
import shutil
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright, expect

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


def check(browser, width):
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
            payload = {"config.json": {"cars": [CAR], "interval": "hour"}, "state.json": STATE,
                       "1.json": {"prices": {}, "snapshots": []}}[Path(url.path).name]
            return request.fulfill(json=payload, headers={"Access-Control-Allow-Origin": "*"})
        return request.abort()

    page.route("**/*", route)
    try:
        page.goto(PAGE)
        cards = page.locator("article.card")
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
        browser.close()
