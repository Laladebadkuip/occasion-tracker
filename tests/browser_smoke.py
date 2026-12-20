"""Exercise the GitHub Pages UI with fake data in a real browser, without GitHub credentials."""
import base64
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
         country="NL", color="Blue", drive="LHD", gear="Manual", fuel="Petrol", bhp_estimated=True,
         image="data:image/svg+xml,%3Csvg%20xmlns='http://www.w3.org/2000/svg'%20width='16'%20height='9'%3E"
               "%3Crect%20width='16'%20height='9'%20fill='gray'/%3E%3C/svg%3E"),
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
        # The filter panel can put the last result several screens below the layout buttons.
        # Let content-visibility lay out the cards in the new view before measuring them.
        cards.last.scroll_into_view_if_needed()
        page.evaluate("() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))")
        outside = cards.evaluate_all("""cards => cards.flatMap(card => {
          const c = card.getBoundingClientRect();
          return [...card.querySelectorAll('.price, .price-kind, .visit, .title, .when, .badge')].filter(n => {
            const b = n.getBoundingClientRect();
            return b.width && (b.left < c.left - 1 || b.right > c.right + 1 || b.bottom > c.bottom + 1);
          }).map(n => [n.className, n.getBoundingClientRect().toJSON(), c.toJSON()]);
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
    expect(cards.locator(".byline :is(.paint, .paint-swatch)")).to_have_count(0)
    blue = cards.filter(has_text="Lotus Elise A")
    yellow = cards.filter(has_text="Lotus Elise B")
    unknown = cards.filter(has_text="Lotus Elise C")
    expect(blue.locator(".photo-paint")).to_have_attribute("data-label", "Blue")
    expect(yellow.locator(".photo-paint")).to_have_attribute("data-label", "Yellow (estimated)")
    expect(unknown.locator(".photo-paint .unknown")).to_have_text("?")
    for layout in ("list", "compact", "grid"):
        page.locator(f'[data-view="{layout}"]').click()
        expect(page.locator("#results")).to_have_attribute("data-layout", layout)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (layout, width)
        points = cards.locator(".byline .when").evaluate_all("""nodes => nodes.map(n => {
          const card = n.closest('article').getBoundingClientRect(), box = n.getBoundingClientRect();
          const byline = n.parentElement.getBoundingClientRect(), label = n.querySelector('.clamp1');
          return [box.x-card.x, box.y-card.y, box.width, box.height, label.scrollWidth-label.clientWidth, box.left-byline.left];
        })""")
        assert len(points) == 3
        for x, y, w, h, clipped, left in points:
            assert w > 0 and h > 0 and clipped <= 1 and abs(left) < 1, (layout, width, points)
            assert abs(x-points[0][0]) < 1 and abs(y-points[0][1]) < 1, (layout, width, points)
        for card in (blue, yellow, unknown):
            photo = card.locator(".photo").bounding_box()
            swatch = card.locator(".paint-swatch")
            expect(swatch).to_have_count(1)
            if photo is None:
                assert layout == "compact", (layout, width)
                expect(swatch).to_be_hidden()
                continue
            box = swatch.bounding_box()
            assert box and box["width"] > 0 and box["height"] > 0, (layout, width)
            assert box["x"] >= photo["x"] and box["y"] >= photo["y"], (layout, width)
            right_gap = photo["x"] + photo["width"] - box["x"] - box["width"]
            bottom_gap = photo["y"] + photo["height"] - box["y"] - box["height"]
            assert 0 <= right_gap <= 16 and 0 <= bottom_gap <= 16, (layout, width, right_gap, bottom_gap)
            loc = card.locator(".loc").bounding_box()
            assert loc, (layout, width)
            overlap_x = min(loc["x"] + loc["width"], box["x"] + box["width"]) - max(loc["x"], box["x"])
            overlap_y = min(loc["y"] + loc["height"], box["y"] + box["height"]) - max(loc["y"], box["y"])
            assert overlap_x <= 0 or overlap_y <= 0, (layout, width, "location overlaps the color circle")
    image = blue.locator(".photo img")
    image.scroll_into_view_if_needed()
    image.evaluate("img => img.decode()")
    expect(yellow.locator(".photo img")).to_have_count(0)
    expect(yellow.locator(".photo .noimg")).to_be_visible()
    tooltip = "button => getComputedStyle(button, '::after').content"
    blue.locator(".photo-paint").hover()
    assert "Blue" in blue.locator(".photo-paint").evaluate(tooltip)
    yellow.locator(".hist").focus()
    page.keyboard.press("Tab")
    expect(yellow.locator(".photo-paint")).to_be_focused()
    assert "Yellow (estimated)" in yellow.locator(".photo-paint").evaluate(tooltip)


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
        if width == 375:
            cards.first.locator(".photo-paint").click()
            expect(page.locator("#paint-options input:checked")).to_be_disabled()
            page.get_by_role("button", name="Open settings").click()
            expect(page.locator("#settings-dialog")).to_be_visible()
            page.keyboard.press("Escape")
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
        colors = page.get_by_role("group", name="Exterior color")
        colors.locator('label:has(input[value="Unknown"])').click()
        expect(cards).to_have_count(1)
        expect(cards.first.locator(".title")).to_have_text(ROWS[2]["title"])
        page.locator("#filter-reset").click()
        blue = colors.get_by_text("Blue", exact=True)
        yellow = colors.get_by_text("Yellow", exact=True)
        blue.click()
        expect(cards).to_have_count(1)
        expect(cards.first.locator(".title")).to_have_text(ROWS[0]["title"])
        yellow.click()
        expect(cards).to_have_count(2)
        expect(cards.filter(has_text="Lotus Elise A")).to_have_count(1)
        expect(cards.filter(has_text="Lotus Elise B")).to_have_count(1)
        blue.click()
        expect(cards).to_have_count(1)
        expect(cards.first.locator(".title")).to_have_text(ROWS[1]["title"])
        yellow.click()
        expect(cards).to_have_count(3)
        page.locator('label:has(input[name="country"][value="NL"])').click()
        blue.click()
        expect(cards).to_have_count(1)
        page.locator("#filter-reset").click()
        expect(cards).to_have_count(3)
        expect(colors.get_by_role("checkbox", checked=True)).to_have_count(0)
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
        if width == 320:
            card = cards.first
            card.locator(".edit-listing").click()
            editor = card.locator(".listing-editor")
            expect(editor).to_be_visible()
            for field in ("title", "year", "mileage", "bhp", "color", "country"):
                expect(editor.locator(f'[name="{field}"]')).to_be_disabled()
            editor.locator(".edit-settings").click()
            expect(page.locator("#settings-dialog")).to_be_visible()
        assert not errors, errors
        print(f"Verified {width}px with no API calls on filter changes")
    finally:
        if errors:
            print(errors)
        page.close()


def check_listing_edits(page, cards, width, writes):
    expect(cards.locator(".edit-listing")).to_have_count(3)
    long_title = cards.filter(has=page.locator(".title", has_text="Lotus Elise B"))
    button = long_title.locator(".edit-listing")
    for layout in ("grid", "list", "compact"):
        page.locator(f'[data-view="{layout}"]').click()
        expect(page.locator("#results")).to_have_attribute("data-layout", layout)
        assert long_title.evaluate("""card => {
          const bounds = card.getBoundingClientRect();
          const title = card.querySelector('.title').getBoundingClientRect();
          const edit = card.querySelector('.edit-listing').getBoundingClientRect();
          return title.left >= bounds.left - 1 && edit.right <= bounds.right + 1 &&
            title.right <= edit.left + 1 && title.top < edit.bottom && edit.top < title.bottom;
        }"""), (layout, width, "edit button should sit beside the title")
        button.click()
        editor = long_title.locator(".listing-editor")
        expect(editor).to_be_visible()
        expect(cards.locator(".listing-editor:visible")).to_have_count(1)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (layout, width)
        overflow = editor.evaluate("""editor => {
          const card = editor.closest('.card').getBoundingClientRect();
          return [editor, ...editor.querySelectorAll('input, select, button')].some(node => {
            const box = node.getBoundingClientRect();
            return box.width && (box.left < card.left - 1 || box.right > card.right + 1 || box.bottom > card.bottom + 1);
          });
        }""")
        assert not overflow, (layout, width, "listing editor overflows its card")
        button.click()
        expect(editor).to_be_hidden()

    listing = ROWS[0]
    original_title = listing["title"] + " Sport"
    changes = dict(title="Lotus Elise Club Racer", year=1998, mileage=25000, bhp=246, color="Green", country="GB")
    original = cards.filter(has=page.locator(".title", has_text=original_title))
    edit = original.locator(".edit-listing")
    editor = original.locator(".listing-editor")
    edit.click()
    expect(editor.locator('[name="title"]')).to_have_value(original_title)
    editor.locator('[name="title"]').fill("Unsaved title")
    editor.locator(".edit-cancel").click()
    expect(editor).to_be_hidden()
    expect(original.locator(".title")).to_have_text(original_title)
    assert not writes, "cancel triggered a config write"

    edit.click()
    original.locator('.facts [data-field="year"]').click()
    expect(editor.locator('[name="year"]')).to_be_focused()
    editor.locator('[name="year"]').fill(str(changes["year"]))
    editor.locator('[type="submit"]').click()
    expect(original.locator(".facts")).to_contain_text(str(changes["year"]))
    assert len(writes) == 1 and writes[0]["listing_overrides"] == {"1": {listing["id"]: {"year": changes["year"]}}}
    assert not writes[0].get("color_overrides")

    edit.click()
    for field in ("title", "mileage", "bhp"):
        editor.locator(f'input[name="{field}"]').fill(str(changes[field]))
    for field in ("color", "country"):
        editor.locator(f'select[name="{field}"]').select_option(changes[field])
    editor.locator('[type="submit"]').click()
    corrected = cards.filter(has=page.locator(".title", has_text=changes["title"]))
    expect(corrected.locator(".title")).to_have_text(changes["title"])
    expect(corrected.locator(".facts")).to_contain_text(f'{changes["mileage"]:,}')
    expect(corrected.locator(".facts")).to_contain_text(str(changes["bhp"]))
    expect(corrected.locator(".loc")).to_have_attribute("title", STATE["countries"][changes["country"]])
    fields = {field: value for field, value in changes.items() if field != "color"}
    assert len(writes) == 2 and writes[-1]["listing_overrides"] == {"1": {listing["id"]: fields}}
    assert writes[-1]["color_overrides"] == {"1": {listing["id"]: changes["color"]}}

    page.reload()
    corrected.locator(".edit-listing").click()
    editor = corrected.locator(".listing-editor")
    for field, value in changes.items():
        expect(editor.locator(f'[name="{field}"]')).to_have_value(str(value))
    editor.locator(".edit-cancel").click()
    page.locator("#filter-toggle").click()
    year_max = page.locator('[name="year-max"]')
    year_max.fill("1999")
    expect(corrected).to_be_visible()
    page.locator("#filter-reset").click()

    corrected.locator(".edit-listing").click()
    restore = editor.locator('[data-restore="year"]')
    expect(restore).to_have_attribute("type", "button")
    restore.click()
    expect(editor.locator('[name="year"]')).to_have_value(str(listing["year"]))
    assert len(writes) == 2, "restore should wait for submit"
    editor.locator('[type="submit"]').click()
    expect(corrected.locator(".facts")).to_contain_text(str(listing["year"]))
    del fields["year"]
    assert len(writes) == 3 and writes[-1]["listing_overrides"] == {"1": {listing["id"]: fields}}
    assert writes[-1]["color_overrides"] == writes[-2]["color_overrides"]
    year_max.fill("1999")
    expect(corrected).to_have_count(0)
    page.locator("#filter-reset").click()
    page.locator('[data-view="grid"]').click()
    corrected.locator(".photo-paint").click()
    dialog = page.locator("#paint-dialog")
    expect(dialog).to_be_visible()
    expect(dialog.locator("input:checked")).to_have_value(changes["color"])
    page.keyboard.press("Escape")


def check_github_edits(browser, width, *, listing_edits=False):
    """Mock the GitHub Contents API, including an edit made by another device."""
    page = browser.new_page(viewport={"width": width, "height": 800})
    page.set_default_timeout(6000)
    page.add_init_script("localStorage.setItem('ot_token', 'fake-token')")
    config = {"cars": [CAR], "interval": "hour"}
    rows = [dict(row) for row in ROWS]
    if listing_edits:
        rows[0]["version"] = "Sport"
    writes, errors = [], []
    page.on("pageerror", lambda err: errors.append(str(err)))

    def route(r):
        req = r.request
        url = urlsplit(req.url)
        name = Path(url.path).name
        if url.hostname == "demo.github.io" and req.method == "GET":
            return r.fulfill(path=ASSETS / ("index.html" if url.path.endswith("/") else name))
        if url.hostname != "api.github.com":
            return r.abort()
        headers = {"Access-Control-Allow-Origin": "*", "Access-Control-Allow-Methods": "GET, PUT",
                   "Access-Control-Allow-Headers": "authorization, content-type, x-github-api-version"}
        if req.method == "OPTIONS":
            return r.fulfill(status=204, headers=headers)
        if req.method == "GET" and name == "runs":
            return r.fulfill(json={"total_count": 0}, headers=headers)
        if req.method == "GET" and name == "config.json" and req.headers["accept"] == "application/vnd.github+json":
            content = base64.b64encode(json.dumps(config).encode()).decode()
            return r.fulfill(json={"sha": str(len(writes)), "content": content}, headers=headers)
        if req.method == "PUT" and url.path == "/repos/demo/occasion-tracker/contents/config.json":
            body = req.post_data_json
            assert body["branch"] == "data" and body["sha"] == str(len(writes))
            writes.append(json.loads(base64.b64decode(body["content"])))
            if not listing_edits and len(writes) == 1:
                config["interval"] = "day"
                config["color_overrides"] = {"2": {"one:3": "White"}}
                return r.fulfill(status=409, json={}, headers=headers)
            if not listing_edits and len(writes) == 3:
                return r.fulfill(status=403, json={"message": "Write denied"}, headers=headers)
            config.update(writes[-1])
            return r.fulfill(json={}, headers=headers)
        if req.method == "GET" and name in ("config.json", "state.json", "1.json"):
            data = {"config.json": config, "state.json": dict(STATE, listings={"1": rows}),
                    "1.json": {"prices": {}, "snapshots": []}}
            return r.fulfill(json=data[name], headers=headers)
        errors.append(f"Unexpected {req.method} {url.path}")
        return r.abort()

    page.route("**/*", route)
    try:
        page.goto(PAGE)
        cards = page.locator("article.card")
        expect(cards).to_have_count(3)
        if listing_edits:
            check_listing_edits(page, cards, width, writes)
            assert not errors, errors
            print(f"Verified listing corrections at {width}px")
            return
        button = cards.filter(has_text="Lotus Elise C").locator(".photo-paint")
        dialog = page.locator("#paint-dialog")
        button.focus()
        page.keyboard.press("Enter")
        expect(dialog).to_be_visible()
        expect(dialog.locator("input:checked")).to_have_value("Unknown")
        expect(page.locator("#paint-note")).to_contain_text("public on GitHub")
        expect(dialog.locator("input[type=radio]")).to_have_count(15)
        assert dialog.evaluate("d => d.scrollWidth <= d.clientWidth")
        dialog.get_by_text("Green", exact=True).click()
        page.locator("#paint-save").click()
        expect(button).to_have_attribute("data-label", "Green (manual)")
        assert config["interval"] == "day"
        assert config["color_overrides"] == {"1": {"one:3": "Green"}, "2": {"one:3": "White"}}
        page.locator("#filter-toggle").click()
        page.locator('label:has(input[name="color"][value="Green"])').click()
        expect(cards).to_have_count(1)
        expect(button).to_be_visible()
        button.click()
        dialog.get_by_text("Red", exact=True).click()
        page.locator("#paint-save").click()
        expect(page.locator("#paint-error")).to_contain_text("Write denied")
        expect(button).to_have_attribute("data-label", "Green (manual)")
        page.locator("#paint-save").click()
        expect(cards).to_have_count(0)
        page.locator("#filter-reset").click()
        rows[2].update(color="Silver", color_estimated=True)
        page.reload()
        expect(button).to_have_attribute("data-label", "Red (manual)")
        page.locator("#find").fill("Red")
        expect(cards).to_have_count(1)
        page.locator("#find").fill("")
        button.click()
        page.locator("#paint-restore").click()
        expect(button).to_have_attribute("data-label", "Silver (estimated)")
        assert config["color_overrides"] == {"2": {"one:3": "White"}}
        config["color_overrides"]["1"] = {"one:3": "Unknown"}
        page.evaluate("refreshState()")
        expect(button).to_have_attribute("data-label", "Unknown (manual)")
        expect(button.locator(".unknown")).to_have_text("?")
        assert not errors, errors
        print(f"Verified manual color editing at {width}px")
    finally:
        page.close()


def check_published_editor(browser):
    """Read-only smoke check of the deployed dashboard in a fresh, unauthenticated session."""
    page = browser.new_page(viewport={"width": 1280, "height": 900})
    page.set_default_timeout(20000)
    def allow_dashboard(route):
        url = urlsplit(route.request.url)
        if route.request.method == "GET" and url.hostname in ("laladebadkuip.github.io", "raw.githubusercontent.com"):
            return route.continue_()
        return route.abort()

    page.route("**/*", allow_dashboard)
    try:
        page.goto("https://laladebadkuip.github.io/occasion-tracker/", wait_until="domcontentloaded")
        print("Pages served a dashboard at HTTP load", flush=True)
        expect(page.locator('script[src="app.js?v=33480366"]')).to_have_count(1)
        expect(page.locator('link[href="style.css?v=34d81a75"]')).to_have_count(1)
        print("Verified deployed script and stylesheet versions", flush=True)
        first = page.locator("article.card").first
        first.locator(".edit-listing").click()
        form = first.locator(".listing-editor")
        expect(form).to_be_visible()
        expect(page.locator("article.card .listing-editor")).to_have_count(1)
        for key in ("title", "year", "mileage", "bhp", "color", "country"):
            field = form.locator(f'[name="{key}"]')
            expect(field).to_be_visible()
            expect(field).to_be_disabled()
        for width in (1280, 375):
            page.set_viewport_size({"width": width, "height": 900})
            assert form.evaluate("""form => {
                const box = form.getBoundingClientRect(), card = form.closest('article').getBoundingClientRect();
                return box.left >= card.left && box.right <= card.right + 1 &&
                  box.bottom <= card.bottom + 1 && form.scrollWidth <= form.clientWidth + 1;
            }"""), width
        form.locator(".edit-cancel").click()
        expect(form).to_have_count(0)
        print("Verified live Pages editor opens inside one ad, fits desktop and mobile, and cancels without writing", flush=True)
    finally:
        page.close()


if __name__ == "__main__":
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"))
        if os.environ.get("GITHUB_REF_NAME") == "codex/photo-colors":
            check_published_editor(browser)
        for width in (1280, 320):
            check_github_edits(browser, width, listing_edits=True)
        for width in (1440, 1280, 900, 768, 440, 375, 320):
            check(browser, width)
            check(browser, width, AUCTION_STATE)
        for width in (1280, 375):
            check_github_edits(browser, width)
        browser.close()
