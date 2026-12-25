"""Exercise the GitHub Pages UI with fake data in a real browser, without GitHub credentials."""
import base64
import copy
import json
import os
from pathlib import Path
import re
import shutil
import time
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright, expect

SHOTS = os.environ.get("SMOKE_SHOTS")  # optional folder for screenshots
ASSETS = Path(__file__).resolve().parents[1] / "static"
PAGE = "https://demo.github.io/occasion-tracker/"
# The app does not ship Inter, so bundle it: text measurements must not depend on the machine's fonts.
FONT = base64.b64encode((Path(__file__).parent / "fonts" / "inter-latin-wght-normal.woff2").read_bytes()).decode()
STYLE = (ASSETS / "style.css").read_text(encoding="utf-8") + (
    '\n@font-face { font-family: "Inter"; font-weight: 100 900; font-display: block; '
    f'src: url(data:font/woff2;base64,{FONT}) format("woff2"); }}\n')
CAR = dict(id=1, make="Lotus", model="Elise", label="Elise", countries=["NL"], sources=["one"])
COMMON = dict(active=1, source="one", source_name="One", first_seen=1000, last_seen=1300,
              currency="EUR", url="https://example.org/", price=35000)
ROWS = [
    dict(COMMON, id="one:1", title="Lotus Elise A", listed_at=1500, year=2004, mileage=40000, bhp=189,
         country="NL", color="Blue", drive="LHD", gear="Manual", fuel="Petrol", bhp_estimated=True,
         image="data:image/svg+xml,%3Csvg%20xmlns='http://www.w3.org/2000/svg'%20width='16'%20height='9'%3E"
               "%3Crect%20width='16'%20height='9'%20fill='gray'/%3E%3C/svg%3E"),
    dict(COMMON, id="two:2", source="two", title="Lotus Elise B Type 49 Millennium Race Tech California Edition "
         "Honda K20 track only damaged",
         source_name="A dealer with a very long site name", first_seen=1695408300, year=2017, mileage=99000,
         price=105000, previous_price=107000, country="DE", color="Yellow", color_estimated=True,
         drive="RHD", gear="Automatic", fuel="Diesel", bhp=217),
    dict(COMMON, id="one:3", title="Lotus Elise C", first_seen=1400, country="NL", mileage=None, bhp=None),
]
# Working sites: one with a known Elise search, one with only a domain.
SITES = [dict(key="lotusforsale", name="LotusForSale", state="ok", count=2, last_run=1450),
         dict(key="house", name="Auction House", state="ok", count=1, last_run=1450)]
STATE = dict(cars=[dict(CAR, active=3, source_status=SITES)], generated=1500, last_refresh=1450,
             listings={"1": ROWS}, countries={"NL": "Netherlands", "DE": "Germany", "FR": "France", "GB": "United Kingdom"},
             sources=[{"key": "one", "name": "One"}, {"key": "two", "name": "Two"},
                      {"key": "house", "name": "Auction House", "domain": "house.example"}])
SITE_LINKS = {"LotusForSale": "https://www.lotusforsale.com/ad-category/cars/elise/",
              "Auction House": "https://house.example/"}


DAY = 86400
AUCTIONS = [
    dict(COMMON, id="house:1", source="house", source_name="Auction House", title="Lotus Elise D", active=1, auction=1,
         sale_state="upcoming", sale_at=1500 + 9 * DAY, price=14000, price_eur=16380, currency="GBP", country="DE",
         price_type="estimate", estimate="£14,000 - £16,000", year=1999, mileage=61000, color="Green"),
    dict(COMMON, id="house:2", source="house", source_name="Auction House", title="Lotus Elise E", active=1, auction=1,
         sale_state="live", sale_at=1500 + DAY, price=None, price_eur=None, price_type="", country="IE", year=2002),
    dict(COMMON, id="house:3", source="house", source_name="Auction House", title="Lotus Elise F", active=0, auction=1,
         sale_state="sold", sale_at=1500 - 30 * DAY, price=500000, price_eur=112000, currency="PLN", country="PL",
         price_type="sold", year=2001),
    dict(COMMON, id="house:4", source="house", source_name="Auction House", title="Lotus Elise G", active=0, auction=1,
         sale_state="sold", sale_at=1500 - 60 * DAY, price=None, price_eur=None, price_type="", country="DE", year=2003),
]
AUCTION_STATE = dict(STATE, listings={"1": ROWS + AUCTIONS},
                     countries=dict(STATE["countries"], IE="Ireland", PL="Poland"))


def serve(route, path, headers=None):
    """Answer a request for a page asset, adding the bundled font to the stylesheet."""
    name = "index.html" if path.endswith("/") else Path(path).name
    if name == "style.css":
        return route.fulfill(body=STYLE, content_type="text/css; charset=utf-8", headers=headers)
    return route.fulfill(path=ASSETS / name, headers=headers)


def load_font(page):
    """Wait for the bundled face after every page load, and fail rather than measure a fallback."""
    assert page.evaluate("""async () => {
      await document.fonts.load('14px Inter').catch(() => {});  // the status check below reports it
      await document.fonts.ready;
      return [...document.fonts].some(f => f.family.replace(/"/g, '') === 'Inter' && f.status === 'loaded');
    }"""), "the bundled Inter font did not load"


def card_of(cards, headline):
    """Cards show short names that repeat, so tell them apart by the seller's headline in the tooltip."""
    return cards.filter(has=cards.page.locator(f'.title[title^="{headline}"]'))


def tick(page, field, *values):
    """Open one list of the filter panel and click options in it. "all" is the box above the countries and websites."""
    button = page.locator(f'[data-list="{field}"]')
    if button.get_attribute("aria-expanded") == "false":
        button.click()
        expect(button).to_have_attribute("aria-expanded", "true")
    for value in values:
        box = f'[data-select-all="{field}"]' if value == "all" else f'[name="{field}"][value="{value}"]'
        page.locator(f".filter-choice:has({box})").click()


def check_filter_panel(page, cards, width):
    """What the open panel shows before anything is picked, its lists, and its size."""
    panel = page.locator("#filter-panel")
    expect(panel).to_be_visible()
    expect(panel).not_to_contain_text(re.compile("transmission|steering", re.I))
    expect(panel.locator(".filter-options:visible")).to_have_count(0)
    height = panel.evaluate("node => node.offsetHeight")
    assert height < (390 if width < 600 else 180), (width, height, "the filter panel is no longer compact")
    iconless = panel.locator(".filter-field:visible").evaluate_all("""fields => fields.filter(field =>
      !field.querySelector(':scope > :is(legend, label, span) :is(svg, .color-wheel)')).map(field => field.dataset.field)""")
    assert not iconless, (width, iconless, "a filter has no icon")
    # Only what the ads contain, plus the UK: it starts unticked and every other box starts ticked.
    for field, label, start, names, ticked in (
            ("country", "Countries", "All except United Kingdom", ["Germany", "Netherlands", "United Kingdom"], 2),
            ("source", "Websites", "All 2", ["One", "Two"], 3)):
        button = page.locator(f'[data-list="{field}"]')
        expect(button).to_have_accessible_name(f"{label}: {start}")
        tick(page, field)
        group = page.get_by_role("group", name=label, exact=True)
        expect(group.locator("label")).to_have_text([f"All {label.lower()}", *names])
        expect(group.get_by_role("checkbox", checked=True)).to_have_count(ticked)
        expect(panel.locator(".filter-options:visible")).to_have_count(1)
    expect(page.locator("#filter-count")).to_be_hidden()
    everything = page.locator('[data-select-all="country"]')
    tick(page, "country", "DE")
    expect(cards).to_have_count(2)
    expect(page.locator('[data-list="country"]')).to_have_accessible_name("Countries: All except Germany, United Kingdom")
    expect(page.locator("#filter-count")).to_have_text("1")
    assert everything.evaluate("box => box.indeterminate")
    tick(page, "country", "all")
    expect(cards).to_have_count(3)
    expect(page.locator("#filter-count")).to_be_hidden()
    tick(page, "country", "all")
    expect(cards).to_have_count(0)
    expect(page.locator('[data-list="country"]')).to_have_text("None")
    tick(page, "country", "NL", "DE")
    expect(cards).to_have_count(3)
    expect(everything).to_be_checked()
    expect(page.locator("#filter-count")).to_be_hidden()
    page.locator('[data-list="country"]').click()
    expect(panel.locator(".filter-options:visible")).to_have_count(0)
    # Six digits stay readable on a phone.
    limit = page.locator('[name="price-max"]')
    limit.fill("100000")
    if width >= 375:
        assert limit.evaluate("node => node.scrollWidth <= node.clientWidth"), (width, "a price limit is cut off")
    expect(panel.locator(".filter-note")).to_be_visible()
    page.locator("#filter-reset").click()
    expect(panel.locator(".filter-note")).to_be_hidden()


def check_hidden_country(browser, width):
    """UK ads stay out until you tick the country, and that start state is not a filter."""
    # reduced_motion: this measures resting layouts.
    page = browser.new_page(viewport={"width": width, "height": 800}, reduced_motion="reduce")
    page.set_default_timeout(6000)
    british = dict(ROWS[1], country="GB")
    state = dict(STATE, listings={"1": [ROWS[0], british]})
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))

    def route(r):
        url = urlsplit(r.request.url)
        if url.hostname == "demo.github.io":
            return serve(r, url.path)
        if url.hostname != "raw.githubusercontent.com":
            return r.abort()
        data = {"config.json": {"cars": [CAR], "interval": "hour"}, "state.json": state,
                "1.json": {"prices": {}, "snapshots": []}}
        return r.fulfill(json=data[Path(url.path).name], headers={"Access-Control-Allow-Origin": "*"})

    page.route("**/*", route)
    try:
        page.goto(PAGE)
        load_font(page)
        cards = page.locator("article.card")
        count, reset = page.locator("#filter-count"), page.locator("#filter-reset")
        uk = page.locator('input[name="country"][value="GB"]')
        expect(cards).to_have_count(1)
        expect(cards.first.locator(".title")).to_have_attribute("title", ROWS[0]["title"])
        expect(count).to_be_hidden()
        expect(reset).to_be_hidden()
        expect(page.locator(".result-note")).to_contain_text("1 of 2 ads")
        page.locator("#filter-toggle").click()
        expect(page.locator('[data-list="country"]')).to_have_accessible_name("Countries: All except United Kingdom")
        tick(page, "country")
        expect(uk).not_to_be_checked()
        expect(page.locator('input[name="country"][value="NL"]')).to_be_checked()
        tick(page, "country", "GB")
        expect(cards).to_have_count(2)
        expect(count).to_be_hidden()
        page.locator('[name="mileage-max"]').fill("100000")
        expect(count).to_have_text("1")
        reset.click()
        expect(cards).to_have_count(1)
        expect(uk).not_to_be_checked()
        state["listings"] = {"1": [british]}
        page.reload()
        load_font(page)
        show = page.locator("#show-country")
        expect(show).to_have_text("Show United Kingdom")
        expect(cards).to_have_count(0)
        show.click()
        expect(cards).to_have_count(1)
        assert not errors, errors
        print(f"Verified the hidden country at {width}px")
    finally:
        page.close()


def check_auctions(page, cards, width):
    """The tag, the filter and the past results of auction lots, in every layout."""
    expect(cards).to_have_count(5)
    expect(cards.locator(".badge.auction")).to_have_count(2)
    page.locator("#filter-toggle").click()
    page.get_by_label("Listing type").select_option("regular")
    expect(cards).to_have_count(3)
    expect(cards.locator(".badge.auction")).to_have_count(0)
    page.locator("#filter-reset").click()
    expect(page.get_by_label("Listing type")).to_have_value("")
    page.get_by_label("Listing type").select_option("auction")
    expect(cards).to_have_count(2)
    expect(card_of(cards, "Lotus Elise D").locator(".price-kind")).to_have_text("Estimate £14,000 - £16,000")
    expect(card_of(cards, "Lotus Elise E").locator(".price-kind")).to_have_text("No bids yet")
    page.locator("#past-results").click()
    expect(cards).to_have_count(4)
    expect(card_of(cards, "Lotus Elise F").locator(".price-kind")).to_have_text("Sale price")
    expect(card_of(cards, "Lotus Elise F").locator(".when")).to_contain_text("Sold")
    expect(card_of(cards, "Lotus Elise G").locator(".price-kind")).to_have_text("Price not published")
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
    expect(page.get_by_text("Listed")).to_have_count(0)
    expect(cards.locator(".when", has_text="Found")).to_have_count(3)
    # Newest first follows the found date: B (2023), C (1400), A (1000, although the seller dated it 1500).
    headlines = cards.locator(".listing-heading .title").evaluate_all("titles => titles.map(t => t.title)")
    assert [t.split()[2] for t in headlines] == ["B", "C", "A"], headlines
    expect(cards.locator(".when", has_text=re.compile("^Found 22 Sept 2023$"))).to_have_count(1)
    expect(cards.locator(".byline :is(.paint, .paint-swatch)")).to_have_count(0)
    blue = card_of(cards, "Lotus Elise A")
    yellow = card_of(cards, "Lotus Elise B")
    unknown = card_of(cards, "Lotus Elise C")
    expect(blue.locator(".photo-paint")).to_have_attribute("data-label", "Blue")
    expect(yellow.locator(".photo-paint")).to_have_attribute("data-label", "Yellow (estimated)")
    expect(unknown.locator(".photo-paint .unknown")).to_have_text("?")
    for layout in ("list", "compact", "grid"):
        page.locator(f'[data-view="{layout}"]').click()
        expect(page.locator("#results")).to_have_attribute("data-layout", layout)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (layout, width)
        points = cards.evaluate_all("""cards => cards.map(card => {
          const c = card.getBoundingClientRect(), by = card.querySelector('.byline'), when = by.querySelector('.when');
          const w = when.getBoundingClientRect(), label = when.querySelector('.clamp1');
          const src = by.querySelector('.source'), s = src.getBoundingClientRect(), shown = !!s.width;
          const text = el => { const r = document.createRange(); r.selectNodeContents(el); return r.getBoundingClientRect(); };
          // Compare the gaps between the letters themselves, as the eye does, instead of the line boxes.
          const pen = document.createElement('canvas').getContext('2d');
          const letters = el => {
            const css = getComputedStyle(el), top = text(el).top;
            pen.font = `${css.fontWeight} ${css.fontSize} ${css.fontFamily}`;
            const m = pen.measureText('E');
            return {top: top + m.fontBoundingBoxAscent - m.actualBoundingBoxAscent, bottom: top + m.fontBoundingBoxAscent};
          };
          const t = letters(card.querySelector('.title')), name = letters(src.querySelector('.clamp1')), f = card.querySelector('.facts span').getBoundingClientRect();
          const pencil = card.querySelector('.edit-listing')?.getBoundingClientRect();
          const bhp = card.querySelector('.facts span:last-child').getBoundingClientRect();
          return {y: w.y-c.y, mid: w.y+w.height/2, srcMid: s.y+s.height/2, shown, clipped: label.scrollWidth-label.clientWidth,
                  overlap: shown && s.right > w.left + .5, left: w.left, right: w.right, byRight: by.getBoundingClientRect().right,
                  cardRight: c.right, cardLeft: c.left, pencil: pencil && pencil.right, bhp: bhp.right,
                  gapAbove: shown ? name.top - t.bottom : 0,
                  gapBelow: shown ? f.top - name.bottom : 0};
        })""")
        assert len(points) == 3
        for p in points:
            assert p["right"] - p["left"] > 0 and p["clipped"] <= 1, (layout, width, p)
            assert p["left"] >= p["cardLeft"] and p["right"] <= p["cardRight"] + .5, (layout, width, "date leaves the card", p)
            assert not p["overlap"], (layout, width, "website name overlaps the date", p)
            if p["shown"]:
                assert abs(p["mid"] - p["srcMid"]) <= 1, (layout, width, "name and date are not on one line", p)
        assert max(p["y"] for p in points) - min(p["y"] for p in points) < 1, (layout, width, points)
        if layout == "grid":
            for p in points:
                assert abs(p["right"] - p["pencil"]) <= 1, (layout, width, "date is not aligned with the pencil", p)
                assert abs(p["gapAbove"] - p["gapBelow"]) <= 1.2, (layout, width, "uneven gaps", p)
        if layout == "list":
            for p in points:
                assert abs(p["right"] - p["bhp"]) <= 1 or p["right"] < p["bhp"], (layout, width, p)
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
    expect(yellow.locator(".photo-paint button")).to_be_focused()
    assert "Yellow (estimated)" in yellow.locator(".photo-paint").evaluate(tooltip)


BOXES = """cards => [scrollX, scrollY, document.documentElement.scrollHeight, ...cards.flatMap(card => {
  const box = card.getBoundingClientRect();
  return [box.x, box.y, box.width, box.height];
})]"""


def check_editor_layer(page, cards, width):
    """The editor lies over its card in the grid and moves nothing. The other views have no editing."""
    card = card_of(cards, "Lotus Elise B")
    pencil, editor = card.locator(".edit-listing"), card.locator(".listing-editor")
    title, swatch = editor.locator('[name="title"]'), card.locator(".paint-swatch")
    view = {name: page.locator(f'[data-view="{name}"]') for name in ("grid", "list", "compact")}

    def boxes():
        page.evaluate("() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))")
        return cards.evaluate_all(BOXES)

    def scroll_card_to(y):
        for _ in range(2):  # content-visibility can change the page height after the first scroll
            card.evaluate("(card, y) => scrollTo(0, card.getBoundingClientRect().top + scrollY - y)", y)
            boxes()

    closed = {}
    for layout in ("list", "compact", "grid"):
        view[layout].click()
        expect(cards.locator(".edit-listing:visible")).to_have_count(3 if layout == "grid" else 0)
        page.evaluate("scrollTo(0, 0)")
        closed[layout] = boxes()
    scroll_card_to(130)
    before = boxes()
    pencil.click()
    expect(editor).to_be_visible()
    expect(cards.locator(".listing-editor:visible")).to_have_count(1)
    assert boxes() == before, (width, "opening the editor moved the page")
    layer = editor.evaluate("""form => {
      const card = form.parentElement.getBoundingClientRect(), own = form.getBoundingClientRect();
      const fields = form.querySelector('.edit-fields');
      return {
        gap: [own.left - card.left, own.top - card.top, card.right - own.right, card.bottom - own.bottom],
        // The fields scroll up and down inside the form; only the buttons must be in view at once.
        outside: [...form.querySelectorAll('label, input, select, button, p')].filter(node => {
          const box = node.getBoundingClientRect();
          return box.width && (box.left < own.left || box.right > own.right ||
            !fields.contains(node) && (box.top < own.top || box.bottom > own.bottom));
        }).map(node => node.outerHTML),
        sideways: fields.scrollWidth > fields.clientWidth,
        background: getComputedStyle(form).backgroundColor,
        reachable: [...form.parentElement.children].filter(node => node !== form && !node.inert).map(node => node.className),
        // Safari can leave content hidden after the editor closes, so the covered content must never be hidden.
        hidden: [...form.parentElement.children].filter(node =>
          node.matches('.photo, .listing-heading, .byline, .facts, .price-row') && !node.checkVisibility({visibilityProperty: true, opacityProperty: true})).map(node => node.className),
        through: [.04, .2, .4, .6, .8, .96].flatMap(x => [.04, .2, .4, .6, .8, .96].map(y =>
          document.elementFromPoint(own.left + own.width * x, own.top + own.height * y))).filter(node => !form.contains(node)).length,
      };
    }""")
    assert all(0 <= gap <= 1.01 for gap in layer["gap"]), (width, layer["gap"], "the editor should cover the card")
    assert not layer["outside"] and not layer["sideways"], (width, layer)
    assert layer["background"].startswith("rgb("), (width, layer["background"], "the editor should be opaque")
    assert not layer["reachable"] and not layer["hidden"] and not layer["through"], (width, layer)
    page.keyboard.press("Escape")
    expect(editor).to_have_count(0)
    expect(pencil).to_be_focused()
    expect(cards.locator("[inert]")).to_have_count(0)
    expect(page.locator(".card.editing")).to_have_count(0)
    assert boxes() == before, (width, "closing the editor moved the page")

    if width <= 440:
        scroll_card_to(-40)
        pencil.click()
        top, bottom, bars = card.evaluate("""card => {
          const box = card.getBoundingClientRect();
          return [box.top, box.bottom, Math.max(...['.topbar', '.sidebar'].map(s => document.querySelector(s).getBoundingClientRect().bottom))];
        }""")
        assert abs(top - bars - 12) < 2 and bottom <= page.viewport_size["height"], (width, top, bottom, bars)
        editor.locator(".edit-cancel").click()
        expect(pencil).to_be_focused()

    pencil.click()
    typed = title.is_enabled()
    if typed:
        expect(title).to_be_focused()
        title.fill("Draft name")
    for layout in ("list", "compact"):
        view[layout].click()
        page.locator("#sort").select_option("price_desc")  # a full render while the form is hidden
        expect(cards.locator("[inert]")).to_have_count(0)
        page.locator("#sort").select_option("newest")
        expect(editor).to_have_count(1)
        expect(cards.locator("[inert]")).to_have_count(0)
        expect(editor).to_be_hidden()
        expect(cards.locator(".edit-listing:visible, .photo-paint button:visible")).to_have_count(0)
        page.evaluate("scrollTo(0, 0)")
        assert boxes() == closed[layout], (layout, width, "the hidden editor changed the layout")
        if swatch.is_visible():
            swatch.hover()
            assert "Yellow (estimated)" in card.locator(".photo-paint").evaluate("node => getComputedStyle(node, '::after').content")
            expect(swatch).to_have_attribute("aria-label", "Exterior color: Yellow (estimated)")
            swatch.click()
            expect(page.locator("#paint-dialog")).to_be_hidden()
    view["grid"].click()
    expect(editor).to_be_visible()
    if typed:
        expect(title).to_have_value("Draft name")
    editor.locator(".edit-cancel").click()
    page.evaluate("scrollTo(0, 0)")
    assert boxes() == closed["grid"], width


def check_motion(page):
    """Check transitions at the point of interaction, without sleeps or frame timing assumptions."""
    for preference in ("no-preference", "reduce"):
        page.emulate_media(reduced_motion=preference)
        moving = preference == "no-preference"
        result = page.evaluate("""() => {
          const toggle = document.querySelector('#filter-toggle');
          const panel = document.querySelector('#filter-panel');
          const drawer = panel.parentElement.parentElement;
          const closed = drawer.offsetHeight;
          toggle.click();
          const opening = drawer.getAnimations().some(a => a.transitionProperty === 'grid-template-rows');
          panel.querySelector('[data-list]').scrollIntoView();
          const shifted = panel.parentElement.scrollTop;
          toggle.click();
          toggle.click();
          const expanded = !panel.inert && toggle.getAttribute('aria-expanded') === 'true';
          toggle.click();
          const sold = document.querySelector('#show-sold');
          sold.focus();
          sold.click();
          const focused = document.activeElement === sold && sold.checked;
          const fading = () => document.querySelector('.card').getAnimations().some(a => a.id === 'reveal');
          const changing = fading();
          sold.click();
          const search = document.querySelector('#find');
          search.value = 'Lotus';
          search.dispatchEvent(new Event('input'));
          const typing = fading();
          search.value = '';
          search.dispatchEvent(new Event('input'));
          return {closed, opening, shifted, expanded, collapsed: panel.inert, focused, changing, typing};
        }""")
        assert result == dict(closed=0, opening=moving, shifted=0, expanded=True, collapsed=True,
                              focused=True, changing=moving, typing=False), (preference, result)
        expect(page.locator("#filter-panel")).to_be_hidden()
        page.locator('[data-tab="history"]').click()
        expect(page.locator('[data-tab="history"]')).to_be_focused()
        page.locator('[data-tab="listings"]').click()
        expect(page.locator("#show-sold")).not_to_be_checked()
        expect(page.locator("article.card")).to_have_count(3)
    for preference in ("no-preference", "reduce"):
        check_interactions(page, preference)
    page.emulate_media(reduced_motion="reduce")


# Runs one action and reports, before any frame, which effects it started and what is still fading out.
ACT = """([action, target]) => {
  const node = target && document.querySelector(target);
  if (action === 'click') node.click();
  else { node.value = action; node.dispatchEvent(new Event(node.tagName === 'SELECT' ? 'change' : 'input')); }
  const effects = document.getAnimations();
  return {
    all: effects.length,
    moves: effects.filter(a => a.id === 'reveal').some(a => !['none', 'translate(0px)', 'translate(0px, 0px)', undefined]
      .includes(a.effect.getKeyframes()[0].transform)),
    highlight: effects.filter(a => a.id === 'highlight' && a.effect.target === document.querySelector(target)).map(a => a.effect.pseudoElement),
    leaving: document.querySelectorAll('.leaving').length,
  };
}"""


def check_interactions(page, preference):
    """Motion decorates a change that has already happened, and there is none of it under "reduce"."""
    page.emulate_media(reduced_motion=preference)
    moving = preference == "no-preference"

    def act(target, action="click"):
        result = page.evaluate(ACT, [action, target])
        assert moving or not result["all"], (preference, target, action, result)
        return result

    def settled():
        expect(page.locator(".leaving")).to_have_count(0)

    assert act("#sort", "price_asc")["moves"] == moving, (preference, "sort")
    assert not act("#find", "Lotus")["moves"], (preference, "typing")
    act("#find", "")
    act("#sort", "newest")
    for view in ("list", "grid"):
        assert act(f'[data-view="{view}"]')["highlight"] == ["::before"] * moving, (preference, view)
        expect(page.locator("#results")).to_have_attribute("data-layout", view)
    for tab in ("history", "listings"):
        assert act(f'[data-tab="{tab}"]')["highlight"] == ["::after"] * moving, (preference, tab)

    dialog, pop, pill = page.locator("#settings-dialog"), page.locator("#src-wrap .popover"), "#src-wrap .pill"
    act("#settings")
    assert act("#settings-dialog [data-close]")["leaving"] == moving
    assert dialog.evaluate("d => !d.open && d.inert === d.classList.contains('leaving')")
    act("#settings")  # again, while it is still fading
    assert dialog.evaluate("d => d.open && !d.inert && !d.classList.contains('leaving')")
    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()
    settled()

    act(pill)
    assert act(pill)["leaving"] == moving
    assert pop.evaluate("p => p.hidden")
    act(pill)
    assert pop.evaluate("p => !p.hidden && !p.inert && !p.classList.contains('leaving')")
    act(pill)
    settled()
    expect(pop).to_be_hidden()

    pencil, cancel = "article.card .edit-listing", "article.card .listing-editor:not(.leaving) .edit-cancel"
    forms = page.locator(".listing-editor")
    act(pencil)
    assert act(cancel)["leaving"] == moving
    assert page.evaluate("!document.querySelector('.card.editing, .card > [inert]:not(.listing-editor)')")
    act(pencil)
    expect(forms).to_have_count(1)
    assert forms.evaluate("form => !form.inert && !form.classList.contains('leaving')")
    act(cancel)
    expect(forms).to_have_count(0)


def check(browser, width, state=STATE):
    # The geometry checks measure resting layouts, so no motion; check_motion switches it on itself.
    page = browser.new_page(viewport={"width": width, "height": 850}, timezone_id="UTC", reduced_motion="reduce")
    page.set_default_timeout(6000)
    requests, errors = [], []
    page.on("pageerror", lambda error: errors.append(str(error)))

    def route(request):
        url = urlsplit(request.request.url)
        if request.request.method != "GET":
            errors.append("unexpected write " + url.path)
            return request.abort()
        if url.hostname == "demo.github.io":
            return serve(request, url.path)
        if url.hostname == "raw.githubusercontent.com":
            requests.append(url.path)
            payload = {"config.json": {"cars": [CAR], "interval": "hour"}, "state.json": state,
                       "1.json": {"prices": {}, "snapshots": []}}[Path(url.path).name]
            return request.fulfill(json=payload, headers={"Access-Control-Allow-Origin": "*"})
        return request.abort()

    page.route("**/*", route)
    try:
        page.goto(PAGE)
        load_font(page)
        cards = page.locator("article.card")
        if state is AUCTION_STATE:
            check_auctions(page, cards, width)
            assert not errors, errors
            print(f"Verified auctions at {width}px")
            return
        expect(cards).to_have_count(3)
        baseline = requests.copy()
        for card in cards.all():
            expect(card.locator(".source a")).to_have_attribute("href", card.locator(".visit").get_attribute("href"))
        for name, href in SITE_LINKS.items():
            expect(page.locator("#src-wrap .pop-row .nm a", has_text=name)).to_have_attribute("href", href)
        if width in (1280, 375):
            check_motion(page)
        if width == 375:
            cards.first.locator(".photo-paint").click()
            expect(page.locator("#paint-options input:checked")).to_be_disabled()
            page.get_by_role("button", name="Open settings").click()
            expect(page.locator("#settings-dialog")).to_be_visible()
            page.keyboard.press("Escape")
        check_columns(page, cards, width)
        check_editor_layer(page, cards, width)
        page.locator("#filter-toggle").click()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), "horizontal overflow"
        check_filter_panel(page, cards, width)
        page.locator('[name="price-max"]').fill("32000")
        expect(cards).to_have_count(0)
        page.locator("#filter-reset").click()
        page.locator('[name="mileage-max"]').fill("50000")
        expect(cards).to_have_count(2)
        expect(card_of(cards, "Lotus Elise A").locator(".facts")).to_contain_text("≈189")
        page.locator('[name="bhp-min"]').fill("200")
        expect(cards).to_have_count(1)
        expect(cards.first.locator(".title")).to_have_attribute("title", ROWS[2]["title"])
        page.locator("#filter-reset").click()
        expect(cards).to_have_count(3)
        tick(page, "color")
        colors = page.get_by_role("group", name="Color", exact=True)
        colors.locator('label:has(input[value="Unknown"])').click()
        expect(cards).to_have_count(1)
        expect(cards.first.locator(".title")).to_have_attribute("title", ROWS[2]["title"])
        page.locator("#filter-reset").click()
        blue = colors.get_by_text("Blue", exact=True)
        yellow = colors.get_by_text("Yellow", exact=True)
        blue.click()
        expect(cards).to_have_count(1)
        expect(cards.first.locator(".title")).to_have_attribute("title", ROWS[0]["title"])
        yellow.click()
        expect(cards).to_have_count(2)
        expect(card_of(cards, "Lotus Elise A")).to_have_count(1)
        expect(card_of(cards, "Lotus Elise B")).to_have_count(1)
        blue.click()
        expect(cards).to_have_count(1)
        expect(cards.first.locator(".title")).to_have_attribute("title", ROWS[1]["title"])
        yellow.click()
        expect(cards).to_have_count(3)
        tick(page, "country", "DE")
        tick(page, "color", "Blue")
        expect(cards).to_have_count(1)
        page.locator("#filter-reset").click()
        expect(cards).to_have_count(3)
        expect(colors.get_by_role("checkbox", checked=True)).to_have_count(0)
        for field, value in (("country", "DE"), ("source", "two"), ("fuel", "petrol")):
            tick(page, field, value)
            expect(cards).to_have_count(2)
            page.locator("#filter-reset").click()
            expect(cards).to_have_count(3)
        page.locator('[name="year-max"]').fill("2003")
        expect(cards).to_have_count(1)
        assert baseline == requests, "a filter triggered a network read"
        page.reload()
        load_font(page)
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


PULL_STANDALONE = "Object.defineProperty(navigator, 'standalone', {value: true});"
# Every badge change is logged, so a brief flash of "pulling" cannot slip past a negative check.
PULL_LOG = """window.__badge = [];
new MutationObserver(records => records.forEach(r => {
  if (r.target.id === 'pull-refresh') __badge.push(r.target.dataset.state || '');
})).observe(document, {subtree: true, attributes: true, attributeFilter: ['data-state']});"""
PULL_OLD = "Wed, 23 Dec 2026 10:00:00 GMT"
PULL_NEW = "Wed, 23 Dec 2026 11:00:00 GMT"
PULL_X, PULL_Y = 195, 300
TOP = "() => { scrollTo(0, 0); }"


def pull_route(net):
    """Serve the dashboard from ASSETS and a mutable copy of STATE, and record every request the page makes."""
    cors = {"Access-Control-Allow-Origin": "*"}

    def route(request):
        url = urlsplit(request.request.url)
        method = request.request.method
        is_page = url.path.endswith("/")
        if url.hostname in ("fonts.googleapis.com", "fonts.gstatic.com"):  # the page's own font links, as in check()
            return request.abort()
        if url.hostname == "demo.github.io":
            if method == "HEAD" and is_page:
                net["heads"].append(url.path)
                return request.fulfill(status=200, headers={"Last-Modified": net["modified"]})
            if method != "GET" or not (is_page or (ASSETS / Path(url.path).name).is_file()):
                net["errors"].append(f"unexpected {method} {url.path}")
                return request.abort()
            return serve(request, url.path, {"Last-Modified": net["modified"]} if is_page else None)
        if url.hostname == "raw.githubusercontent.com" and method == "GET":
            name = Path(url.path).name
            if name == "state.json":
                net["reads"] += 1
                if net["fail"]:
                    return request.fulfill(status=500, body="unavailable", headers=cors)
                return request.fulfill(json=net["live"], headers=cors)
            if name in ("config.json", "1.json"):
                payload = {"config.json": {"cars": [CAR], "interval": "hour"}, "1.json": {"prices": {}, "snapshots": []}}
                return request.fulfill(json=payload[name], headers=cors)
        net["errors"].append(f"unexpected {method} {request.request.url}")
        return request.abort()
    return route


def pull_page(browser, net, standalone=True):
    page = browser.new_page(viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True, timezone_id="UTC")
    page.set_default_timeout(6000)
    if standalone:
        page.add_init_script(PULL_STANDALONE)
    page.add_init_script(PULL_LOG)
    page.on("pageerror", lambda error: net["errors"].append(str(error)))
    page.route("**/*", pull_route(net))
    return page, page.context.new_cdp_session(page)


def touch(cdp, kind, points=()):
    cdp.send("Input.dispatchTouchEvent", {"type": kind, "touchPoints": [{"x": x, "y": y} for x, y in points]})


def drag(cdp, x0, y0, x1, y1, steps=8):
    """Move the finger in a straight line from (x0, y0) to (x1, y1)."""
    for i in range(1, steps + 1):
        touch(cdp, "touchMove", [(x0 + (x1 - x0) * i / steps, y0 + (y1 - y0) * i / steps)])


def swipe(cdp, x, y, dx, dy, release=True):
    """Put one finger down at (x, y), drag it by (dx, dy), and lift it unless release is false."""
    touch(cdp, "touchStart", [(x, y)])
    drag(cdp, x, y, x + dx, y + dy)
    if release:
        touch(cdp, "touchEnd")


def badge_state(page, value):
    """Wait until the badge shows this state; "" is idle."""
    page.wait_for_function("value => (document.querySelector('#pull-refresh').dataset.state || '') === value",
                           arg=value)


def badge_log(page):
    """Return every badge state since the last call, and clear the log."""
    return page.evaluate("() => { const log = window.__badge.slice(); window.__badge.length = 0; return log; }")


def settle(page):
    """A pull that should start no read has no event to wait for, so give it time to start one."""
    page.wait_for_timeout(400)


def wait_for_heads(page, net, count):
    for _ in range(60):
        if len(net["heads"]) >= count:
            return
        page.wait_for_timeout(100)  # unlike time.sleep, this lets the mocked requests run
    raise AssertionError(f"the page did not check for a newer dashboard: {net['heads']}")


def check_pull_refresh(browser):
    """Pull to refresh on the Home Screen app: real touches, the state file, the filters and the reload check."""
    net = dict(reads=0, heads=[], errors=[], live=copy.deepcopy(STATE), fail=False, modified=PULL_OLD)
    page, cdp = pull_page(browser, net)
    try:
        page.goto(PAGE)
        load_font(page)
        # A sideways swipe at the top is a browser back gesture on the empty first history entry.
        # A same-document entry makes that gesture harmless, without a reload.
        page.evaluate("history.pushState(null, '', location.href)")
        cards = page.locator("article.card")
        expect(cards).to_have_count(3)
        assert "10:00:00" in page.evaluate("document.lastModified"), page.evaluate("document.lastModified")
        page.evaluate("window.__marker = 'kept'")
        badge = page.locator("#pull-refresh")
        expect(badge).to_have_attribute("aria-hidden", "true")

        # 1. A 60px pull shows "pulling". Releasing it is a no-op.
        reads = net["reads"]
        swipe(cdp, PULL_X, PULL_Y, 0, 60, release=False)
        badge_state(page, "pulling")
        touch(cdp, "touchEnd")
        badge_state(page, "")
        settle(page)
        assert net["reads"] == reads, "a pull that stays short of ready read the state"

        # 2. A 200px pull is "ready". Back up to 40px is "pulling" again. Releasing there is a no-op.
        reads = net["reads"]
        swipe(cdp, PULL_X, PULL_Y, 0, 200, release=False)
        badge_state(page, "ready")
        drag(cdp, PULL_X, PULL_Y + 200, PULL_X, PULL_Y + 40)
        badge_state(page, "pulling")
        touch(cdp, "touchEnd")
        badge_state(page, "")
        settle(page)
        assert net["reads"] == reads, "a pull released below ready read the state"
        # A second finger ends the pull.
        swipe(cdp, PULL_X, PULL_Y, 0, 200, release=False)
        badge_state(page, "ready")
        touch(cdp, "touchStart", [(PULL_X, PULL_Y + 200), (PULL_X + 80, PULL_Y + 200)])
        badge_state(page, "")
        touch(cdp, "touchEnd")
        settle(page)
        assert net["reads"] == reads, "a pull with two fingers read the state"

        # 3. With a filter and a changed state, a 200px pull reloads the data and keeps the filter and the page.
        page.locator("#filter-toggle").click()
        tick(page, "country", "DE")
        expect(cards).to_have_count(2)
        page.evaluate(TOP)
        net["live"]["generated"] = 1600
        net["live"]["listings"]["1"].append(dict(COMMON, id="one:4", title="Lotus Elise H", first_seen=1600,
                                                 country="FR", mileage=20000, bhp=150, year=2010))
        reads, heads = net["reads"], len(net["heads"])
        swipe(cdp, PULL_X, PULL_Y, 0, 200)
        badge_state(page, "loading")
        badge_state(page, "")
        assert net["reads"] == reads + 1, (reads, net["reads"])
        wait_for_heads(page, net, heads + 1)
        expect(cards).to_have_count(3)
        expect(card_of(cards, "Lotus Elise H")).to_have_count(1)
        # Only the unticked countries are left out. One that was not in the list before arrives ticked.
        for country, shown in (("NL", True), ("FR", True), ("DE", False), ("GB", False)):
            expect(page.locator(f'input[name="country"][value="{country}"]')).to_be_checked(checked=shown)
        assert page.evaluate("window.__marker") == "kept", "the pull reloaded the page"

        # 4. Scrolled down, a pull does nothing.
        page.evaluate("scrollTo(0, 300)")
        assert page.evaluate("scrollY") == 300, "the page is too short to be scrolled down"
        page.evaluate("window.__badge.length = 0")
        reads = net["reads"]
        swipe(cdp, PULL_X, PULL_Y, 0, 200)
        settle(page)
        assert set(badge_log(page)) <= {""}, "a pull below the top showed the badge"
        assert net["reads"] == reads, "a pull below the top read the state"

        # 5. A sideways swipe at the top does nothing.
        page.evaluate(TOP)
        reads = net["reads"]
        swipe(cdp, PULL_X, PULL_Y, 200, 30)
        settle(page)
        assert set(badge_log(page)) <= {""}, "a sideways swipe showed the badge"
        assert net["reads"] == reads, "a sideways swipe read the state"

        # 6. With the settings dialog open, a pull does nothing.
        page.locator("#settings").click()
        expect(page.locator("#settings-dialog")).to_be_visible()
        reads = net["reads"]
        swipe(cdp, PULL_X, PULL_Y, 0, 200)
        settle(page)
        assert set(badge_log(page)) <= {""}, "a pull with a dialog open showed the badge"
        assert net["reads"] == reads, "a pull with a dialog open read the state"
        page.keyboard.press("Escape")
        expect(page.locator("#settings-dialog")).to_be_hidden()

        # 7. A failed state read shows the toast on every pull.
        toast = page.locator("#toast")
        net["fail"] = True
        swipe(cdp, PULL_X, PULL_Y, 0, 200)
        expect(toast).to_have_class(re.compile(r"\bshow\b"))
        badge_state(page, "")
        page.evaluate("document.querySelector('#toast').classList.remove('show')")
        expect(toast).not_to_have_class(re.compile(r"\bshow\b"))
        swipe(cdp, PULL_X, PULL_Y, 0, 200)
        expect(toast).to_have_class(re.compile(r"\bshow\b"))
        badge_state(page, "")
        net["fail"] = False
        assert page.evaluate("window.__marker") == "kept", "a failed read reloaded the page"

        # 8. A newer Last-Modified on the page reloads it.
        net["modified"] = PULL_NEW
        with page.expect_navigation(timeout=10000):
            swipe(cdp, PULL_X, PULL_Y, 0, 200)
        load_font(page)
        assert page.evaluate("window.__marker") is None, "the page was not reloaded"
        expect(cards).not_to_have_count(0)
        assert "11:00:00" in page.evaluate("document.lastModified"), page.evaluate("document.lastModified")

        # 9. Nothing unexpected happened.
        assert all(path.endswith("/occasion-tracker/") for path in net["heads"]), net["heads"]
        assert not net["errors"], net["errors"]
    finally:
        if net["errors"]:
            print(net["errors"])
        page.close()

    # Without navigator.standalone there is no badge, whatever the pull.
    net = dict(reads=0, heads=[], errors=[], live=copy.deepcopy(STATE), fail=False, modified=PULL_OLD)
    page, cdp = pull_page(browser, net, standalone=False)
    try:
        page.goto(PAGE)
        load_font(page)
        expect(page.locator("article.card")).to_have_count(3)
        reads = net["reads"]
        swipe(cdp, PULL_X, PULL_Y, 0, 200, release=False)
        settle(page)
        assert set(badge_log(page)) <= {""}, "the badge appeared outside the home screen app"
        touch(cdp, "touchEnd")
        settle(page)
        assert set(badge_log(page)) <= {""}, "the badge appeared outside the home screen app"
        assert net["reads"] == reads and not net["heads"], "a pull outside the home screen app made requests"
        assert not net["errors"], net["errors"]
    finally:
        if net["errors"]:
            print(net["errors"])
        page.close()
    print("Verified pull to refresh")


REJECTED = "Rejected name"  # the mock API refuses to save this one


def check_listing_edits(page, cards, width, writes):
    expect(cards.locator(".edit-listing")).to_have_count(3)
    long_title = card_of(cards, "Lotus Elise B")
    assert long_title.locator(".title").evaluate("node => node.scrollWidth > node.clientWidth"), (width, "name not clamped")
    button = long_title.locator(".edit-listing")
    assert long_title.evaluate("""card => {
      const bounds = card.getBoundingClientRect();
      const title = card.querySelector('.title').getBoundingClientRect();
      const edit = card.querySelector('.edit-listing').getBoundingClientRect();
      return title.left >= bounds.left - 1 && edit.right <= bounds.right + 1 &&
        title.right <= edit.left + 1 && title.top < edit.bottom && edit.top < title.bottom;
    }"""), (width, "edit button should sit beside the title")
    check_editor_layer(page, cards, width)

    button.click()
    editor = long_title.locator(".listing-editor")
    editor.locator('[name="title"]').fill(REJECTED)
    before = cards.evaluate_all(BOXES)
    editor.locator('[type="submit"]').click()
    expect(editor.locator(".form-error")).to_contain_text("Write denied")
    assert cards.evaluate_all(BOXES) == before, (width, "a long error moved the page")
    for action in (".edit-cancel", '[type="submit"]'):
        expect(editor.locator(action)).to_be_in_viewport(ratio=1)
    assert editor.evaluate("""form => {
      const box = form.getBoundingClientRect(), fields = form.querySelector('.edit-fields');
      return fields.scrollHeight > fields.clientHeight && [...form.querySelectorAll('.edit-actions button')].every(node =>
        node.getBoundingClientRect().bottom < box.bottom && node.getBoundingClientRect().top >= fields.getBoundingClientRect().bottom);
    }"""), (width, "a long error should scroll above the buttons")
    editor.locator(".edit-cancel").click()
    assert not writes

    listing = ROWS[0]
    original_title = listing["title"] + " Sport"
    changes = dict(title="Lotus Elise Club Racer", year=1998, mileage=25000, bhp=246, color="Green", country="DE")
    original = card_of(cards, original_title)
    edit = original.locator(".edit-listing")
    editor = original.locator(".listing-editor")
    edit.click()
    expect(editor.locator('[name="title"]')).to_have_value("Lotus Elise")
    editor.locator('[name="title"]').fill("Unsaved title")
    editor.locator(".edit-cancel").click()
    expect(editor).to_be_hidden()
    expect(original.locator(".title")).to_have_text("Lotus Elise")
    assert not writes, "cancel triggered a config write"

    edit.click()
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
    load_font(page)
    corrected.locator(".edit-listing").click()
    editor = corrected.locator(".listing-editor")
    for field, value in changes.items():
        expect(editor.locator(f'[name="{field}"]')).to_have_value(str(value))
    expect(editor.locator("[data-restore]")).to_have_count(6)
    crowded = editor.locator(".edit-field").evaluate_all("""fields => fields.filter(field => {
      const label = field.querySelector('label'), restore = field.querySelector('[data-restore]');
      return label.scrollWidth > label.clientWidth || restore && label.getBoundingClientRect().right > restore.getBoundingClientRect().left;
    }).map(field => field.textContent)""")
    assert not crowded, (width, crowded, "a label runs into its reset arrow")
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
    touch = listing_edits and width == 320  # taller fields
    # reduced_motion: these measure resting layouts.
    page = browser.new_page(viewport={"width": width, "height": 800}, has_touch=touch, is_mobile=touch, reduced_motion="reduce")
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
            return serve(r, url.path)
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
            saved = json.loads(base64.b64decode(body["content"]))
            if REJECTED in json.dumps(saved):
                return r.fulfill(status=403, json={"message": "Write denied. " * 60}, headers=headers)
            writes.append(saved)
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
        load_font(page)
        cards = page.locator("article.card")
        expect(cards).to_have_count(3)
        if listing_edits:
            check_listing_edits(page, cards, width, writes)
            assert not errors, errors
            print(f"Verified listing corrections at {width}px")
            return
        button = card_of(cards, "Lotus Elise C").locator(".photo-paint")
        dialog = page.locator("#paint-dialog")
        button.locator("button").focus()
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
        tick(page, "color", "Green")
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
        load_font(page)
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


def check_alert_switches(browser, width):
    """Alerts per saved car: state from config, saving, a rejected write, read-only and layout."""
    touch = width < 500
    long_name = "Lotus Exige " + "Sport Touring " * 6
    config = {"cars": [CAR, dict(id=2, make="Lotus", model="Exige", label="")], "interval": "day",
              "alerts_off": [2, 99], "color_overrides": {"1": {"one:3": "White"}}}
    kept = {key: copy.deepcopy(value) for key, value in config.items() if key != "alerts_off"}
    writes, errors, reject = [], [], []
    repo = "https://github.com/demo/occasion-tracker/settings/secrets/actions"
    stub = f"""
      localStorage.setItem('occasion-push:{repo}', 'device');
      Object.defineProperty(window, 'Notification', {{value: {{permission: 'granted'}}}});
      window.PushManager ||= function () {{}};
      navigator.serviceWorker.getRegistration = async () => ({{scope: '{PAGE}',
        pushManager: {{getSubscription: async () => ({{endpoint: 'x'}})}}}});
    """

    def route(r):
        req = r.request
        url = urlsplit(req.url)
        name = Path(url.path).name
        if url.hostname == "demo.github.io" and req.method == "GET":
            return serve(r, url.path)
        headers = {"Access-Control-Allow-Origin": "*", "Access-Control-Allow-Methods": "GET, PUT",
                   "Access-Control-Allow-Headers": "authorization, content-type, x-github-api-version"}
        data = {"config.json": config, "state.json": STATE, "1.json": {"prices": {}, "snapshots": []},
                "push-status.json": {"id": "device", "through": 1}}
        if url.hostname not in ("api.github.com", "raw.githubusercontent.com"):
            return r.abort()
        if req.method == "OPTIONS":
            return r.fulfill(status=204, headers=headers)
        if name == "runs":
            return r.fulfill(json={"total_count": 0}, headers=headers)
        if req.method == "GET" and name == "config.json" and req.headers.get("accept") == "application/vnd.github+json":
            content = base64.b64encode(json.dumps(config).encode()).decode()
            return r.fulfill(json={"sha": "1", "content": content}, headers=headers)
        if req.method == "PUT" and name == "config.json":
            if reject:
                return r.fulfill(status=403, json={"message": "Write denied"}, headers=headers)
            writes.append(json.loads(base64.b64decode(req.post_data_json["content"])))
            config.clear()
            config.update(writes[-1])
            return r.fulfill(json={}, headers=headers)
        if req.method == "GET" and name in data:
            return r.fulfill(json=data[name], headers=headers)
        errors.append(f"Unexpected {req.method} {url.path}")
        return r.abort()

    first = copy.deepcopy(config)
    for token in (True, False):
        config.clear()
        config.update(copy.deepcopy(first))
        # reduced_motion: this measures a dialog, which would still be growing into place.
        page = browser.new_page(viewport={"width": width, "height": 800}, has_touch=touch, is_mobile=touch, reduced_motion="reduce")
        page.set_default_timeout(6000)
        page.on("pageerror", lambda err: errors.append(str(err)))
        page.add_init_script(stub + ("localStorage.setItem('ot_token', 'fake-token');" if token else ""))
        page.route("**/*", route)
        try:
            page.goto(PAGE)
            load_font(page)
            page.locator("#alerts").click()
            dialog = page.locator("#alerts-dialog")
            switches = dialog.get_by_role("switch")
            elise, exige = switches.nth(0), switches.nth(1)
            expect(switches).to_have_count(2)
            expect(dialog.locator("#alerts-cars .switch")).to_have_text(["Elise", "Lotus Exige"])
            expect(elise).to_be_checked()
            expect(exige).not_to_be_checked()
            message = page.locator("#alerts-message")
            if not token:
                expect(elise).to_be_disabled()
                expect(exige).to_be_disabled()
                expect(page.locator("#alerts-cars-hint")).to_be_visible()
                continue
            expect(page.locator("#alerts-cars-hint")).to_be_hidden()
            elise.focus()
            page.keyboard.press("Space")
            expect(message).to_have_text("Elise alerts are off.")
            expect(elise).to_be_focused()
            assert writes[-1] == dict(kept, alerts_off=[1, 2]), "other keys stay, the deleted car goes"
            exige.locator("xpath=..").click()
            expect(message).to_have_text("Lotus Exige alerts are on.")
            elise.locator("xpath=..").click()
            expect(message).to_have_text("Elise alerts are on.")
            assert len(writes) == 3 and writes[-1] == dict(kept, alerts_off=[])
            reject.append(True)
            elise.locator("xpath=..").click()
            expect(message).to_have_text("Couldn’t save the change. Try again.")
            expect(message).to_have_class(re.compile("error"))
            expect(elise).to_be_checked()
            expect(elise).not_to_have_attribute("aria-disabled", "true")
            config["cars"][1]["label"] = long_name
            page.reload()
            load_font(page)
            page.locator("#alerts").click()
            expect(switches).to_have_count(2)
            assert dialog.evaluate("d => d.scrollWidth <= d.clientWidth"), (width, "dialog overflows")
            track = dialog.locator(".switch .track").nth(1).bounding_box()
            assert round(track["width"]) == 28 and track["x"] + track["width"] <= width, (width, track)
        finally:
            page.close()
    assert not errors, errors
    print(f"Verified alert switches at {width}px")


SERIES = [dict(key=key, label=f"Series {key[1]}", groups=[dict(key=g, label=name) for g, name in groups]) for key, groups in (
    ("S1", [("s1-std", "Standard 1.8"), ("s1-111s", "111S / VVC")]),
    ("S2", [("s2-rover", "Rover 1.8"), ("s2-toy-r", "Toyota 111R / R")]),
    ("S3", [("s3-final", "Sport 240 / Final Edition")]))]
# one:10 and two:11 are one car without a series; the others state theirs, or have it estimated from the year.
TWIN = dict(COMMON, title="Lotus Elise Twin", year=2005, mileage=31234, country="NL", bhp=None)
KNOWN = dict(COMMON, country="NL", drive="LHD", gear="Automatic", fuel="Petrol", bhp=None)
LABEL_ROWS = [
    dict(TWIN, id="one:10"),
    dict(TWIN, id="two:11", source="two", source_name="Two"),
    dict(KNOWN, id="one:12", title="Lotus Elise Rover", year=2002, mileage=52000, series="S2", group="s2-rover",
         group_label="Rover 1.8", first_seen=900),
    dict(KNOWN, id="one:13", title="Lotus Elise Early", year=1998, mileage=61000, series="S1", series_estimated=True,
         group="s1-std", group_label="Standard 1.8", first_seen=800),
]


def check_labels(browser, width):
    """Label a car by hand and correct its price: tabs, filters, every ad of the same car, ads found later, layout."""
    touch = width < 500
    # reduced_motion: these measure resting layouts.
    page = browser.new_page(viewport={"width": width, "height": 800}, has_touch=touch, is_mobile=touch, reduced_motion="reduce")
    page.set_default_timeout(6000)
    page.add_init_script("localStorage.setItem('ot_token', 'fake-token')")
    config = {"cars": [CAR], "interval": "hour"}
    rows = [dict(row) for row in LABEL_ROWS]
    # Server figures no correction could produce, to tell them from the page's own.
    car = dict(CAR, active=4, source_status=SITES, series_list=SERIES, median_price=99999, min_price=11111)
    writes, errors = [], []
    page.on("pageerror", lambda err: errors.append(str(err)))

    def route(r):
        req = r.request
        url = urlsplit(req.url)
        name = Path(url.path).name
        if url.hostname == "demo.github.io" and req.method == "GET":
            return serve(r, url.path)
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
        if req.method == "PUT" and name == "config.json":
            writes.append(json.loads(base64.b64decode(req.post_data_json["content"])))
            config.clear()
            config.update(writes[-1])
            return r.fulfill(json={}, headers=headers)
        if req.method == "GET" and name in ("config.json", "state.json", "1.json"):
            data = {"config.json": config, "state.json": dict(STATE, cars=[car], listings={"1": rows}, rates={"GBP": 1.2}),
                    "1.json": {"prices": {}, "snapshots": []}}
            return r.fulfill(json=data[name], headers=headers)
        errors.append(f"Unexpected {req.method} {url.path}")
        return r.abort()

    page.route("**/*", route)
    cards = page.locator("article.card")
    twin = cards.filter(has=page.locator(".facts", has_text="31,234"))
    editor = twin.locator(".listing-editor")

    def field(name):
        return editor.locator(f'[name="{name}"]')

    def options(name):
        return field(name).locator("option").all_text_contents()

    def tabs(**counts):
        names = dict(all="All", s1="Series 1", s2="Series 2", s3="Series 3", unknown="Unknown")
        for key, count in counts.items():
            button = page.locator(f'.seg-btn[aria-label="{names[key]} {count}"]')
            expect(button).to_have_count(1 if count or key != "unknown" else 0)

    def save():
        count = len(writes)
        editor.locator('[type="submit"]').click()
        expect(editor).to_have_count(0)
        assert len(writes) == count + 1, "one save should be one write"
        return writes[-1].get("listing_overrides", {}).get("1", {})

    def fits():
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (width, "horizontal overflow")
        bad = editor.evaluate("""form => {
          const fields = form.querySelector('.edit-fields'), own = form.getBoundingClientRect();
          return [fields.scrollWidth > fields.clientWidth ? 'sideways scroll' : '',
            ...[...fields.querySelectorAll('.edit-field')].filter(node => {
              const box = node.getBoundingClientRect(), label = node.querySelector('label');
              const restore = node.querySelector('[data-restore]');
              return box.left < own.left || box.right > own.right || label.scrollWidth > label.clientWidth ||
                restore && label.getBoundingClientRect().right > restore.getBoundingClientRect().left;
            }).map(node => node.dataset.field)].filter(Boolean);
        }""")
        assert not bad, (width, bad)
        order = editor.locator(".edit-field").evaluate_all("""nodes => {
          const rows = {};
          for (const node of nodes) (rows[node.offsetTop] ||= []).push(node.dataset.field);
          return Object.values(rows);
        }""")
        assert order == [["title"], ["series", "group"], ["year", "mileage", "bhp"], ["price", "color"],
                         ["fuel", "country"]], (width, order)

    try:
        page.goto(PAGE)
        load_font(page)
        expect(cards).to_have_count(3)
        tabs(all=4, s1=1, s2=1, unknown=2)

        # An estimated series says so, and saving without a change writes nothing.
        early = card_of(cards, "Lotus Elise Early")
        early.locator(".edit-listing").click()
        chosen = early.locator('[name="series"] option:checked')
        expect(chosen).to_have_text("Series 1 (estimated)")
        assert early.locator('[name="series"] option').count() == 3
        expect(early.locator(".edit-fields p.small")).to_have_text("Only this ad will change. Edits are public on GitHub.")
        early.locator('[type="submit"]').click()
        expect(early.locator(".listing-editor")).to_have_count(0)
        assert not writes
        # The scan's transmission and steering side stay out of the card.
        expect(early.locator(".facts span").last).to_have_attribute("title", "Petrol")

        twin.locator(".edit-listing").click()
        expect(field("series")).to_be_focused()
        assert options("series") == ["Unknown", "Series 1", "Series 2", "Series 3"]
        assert options("group") == ["Unknown"]
        expect(field("group")).to_be_disabled()
        expect(editor.locator(".edit-fields p.small")).to_have_text(
            "Also changes this car on Two, except the name. Edits are public on GitHub.")
        fits()
        field("series").select_option("S1")
        assert options("group") == ["Unknown", "Standard 1.8", "111S / VVC"]
        field("title").fill("My twin")
        for name, value in (("group", "s1-111s"), ("fuel", "hybrid")):
            field(name).select_option(value)
        saved = save()
        shared = dict(series="S1", group="s1-111s", fuel="hybrid")
        assert saved == {"one:10": dict(shared, title="My twin"), "two:11": shared}, saved
        tabs(all=4, s1=3, s2=1, unknown=0)
        expect(twin.locator(".facts span").last).to_have_attribute("title", "Hybrid")
        page.locator('.seg-btn[aria-label="Series 1 3"]').click()
        expect(cards).to_have_count(2)
        page.locator("#qf2 .chip", has_text="111S / VVC").click()
        expect(cards).to_have_count(1)
        page.locator("#filter-reset").click()
        page.locator("#filter-toggle").click()
        tick(page, "fuel", "hybrid")
        expect(twin).to_have_count(1)
        expect(cards).to_have_count(1)
        page.locator("#filter-reset").click()
        expect(cards).to_have_count(3)

        # The quick color dialog is for every ad of the car too.
        twin.locator(".photo-paint button").click()
        expect(page.locator("#paint-note")).to_have_text("Also changes this car on Two. Changes are public on GitHub.")
        page.locator("#paint-options").get_by_text("Green", exact=True).click()
        page.locator("#paint-save").click()
        expect(page.locator("#paint-dialog")).to_be_hidden()
        assert writes[-1]["color_overrides"] == {"1": {"one:10": "Green", "two:11": "Green"}}

        # An ad of the same car that appears later inherits everything but the name.
        count = len(writes)
        rows.append(dict(TWIN, id="three:14", source="three", source_name="Three"))
        car["active"] = 5
        page.reload()
        load_font(page)
        expect(cards).to_have_count(3)
        tabs(all=5, s1=4, s2=1)
        expect(twin.locator(".more-ads")).to_have_text("+2")
        page.locator("#group-matches").click()
        expect(twin).to_have_count(3)
        expect(twin.locator('.photo-paint[data-label="Green (manual)"]')).to_have_count(3)
        expect(twin.locator(".title", has_text="My twin")).to_have_count(1)
        later = twin.filter(has=page.locator(".source a", has_text="Three"))
        expect(later.locator(".facts span").last).to_have_attribute("title", "Hybrid")
        page.locator("#group-matches").click()
        expect(cards).to_have_count(3)
        assert len(writes) == count, "inheriting a label should not write"

        # Another series drops the old version, on every ad of the car.
        twin.locator(".edit-listing").click()
        expect(field("series")).to_have_value("S1")
        expect(field("group")).to_have_value("s1-111s")
        expect(editor.locator(".edit-fields p.small")).to_contain_text("on Two and Three, except the name")
        fits()
        field("series").select_option("S2")
        expect(field("group")).to_have_value("")
        assert options("group") == ["Unknown", "Rover 1.8", "Toyota 111R / R"]
        saved = save()
        shared = dict(series="S2", fuel="hybrid")
        # Only the changed field is written; the later ad inherits the rest.
        assert saved == {"one:10": dict(shared, title="My twin"), "two:11": shared, "three:14": {"series": "S2"}}, saved
        tabs(all=5, s1=1, s2=4)

        # The arrows return to the scan.
        twin.locator(".edit-listing").click()
        field("group").select_option("s2-toy-r")
        editor.locator('[data-restore="series"]').click()
        expect(field("series")).to_have_value("")
        expect(field("group")).to_be_disabled()
        saved = save()
        shared = dict(fuel="hybrid")
        assert saved == {"one:10": dict(shared, title="My twin"), "two:11": shared}, saved
        tabs(all=5, s1=1, s2=1, unknown=3)

        # A corrected price, for a car advertised in pounds at two slightly different prices.
        later_row = rows.pop()
        car["active"] = 4
        for row, price in zip(rows, (22000, 22200)):
            row.update(currency="GBP", price=price, price_eur=round(price * 1.2), previous_price=23000)
        for row, price in zip(rows[2:], (35000, 30000)):
            row["price_eur"] = row["price"] = price
        for row in rows:
            row["car_id"] = 1  # the history dialog asks for it
        page.reload()
        load_font(page)
        expect(cards).to_have_count(3)

        def figures(median, lowest):
            for box in ("#market", ".summary"):
                expect(page.locator(f'{box} [data-figure="median_price"]')).to_have_text(median)
                expect(page.locator(f'{box} [data-figure="min_price"]')).to_have_text(lowest)

        def order(*expected):
            expect(cards.locator(".price-row .price")).to_have_text(list(expected))

        figures("€99,999", "€11,111")
        page.locator("#sort").select_option("price_asc")
        order("€26,400", "€30,000", "€35,000")
        twin.locator(".edit-listing").click()
        expect(editor.locator('label[for="edit-price"]')).to_have_text("Price (GBP)")
        expect(field("price")).to_have_value("22000")
        expect(field("price")).to_have_attribute("min", "100")
        field("price").fill("30000")
        saved = save()
        assert {ad: (v["price"], v["price_scan"]) for ad, v in saved.items()} == {
            "one:10": (30000, 22000), "two:11": (30000, 22200)}, saved
        figures("€35,500", "€30,000")
        order("€30,000", "€35,000", "€36,000")
        expect(twin).to_have_count(1)
        expect(twin.locator(".price-alt")).to_have_text("£30,000")
        expect(twin.locator(".change")).to_have_count(0)
        twin.locator(".edit-listing").click()
        expect(field("price")).to_have_value("30000")
        expect(editor.locator('[data-restore="price"]')).to_be_visible()
        fits()
        if width == 1280:
            # A number input reads "25.000" as 25, which the browser refuses.
            count = len(writes)
            field("price").fill("25.000")
            editor.locator('[type="submit"]').click()
            assert field("price").evaluate("node => node.validity.rangeUnderflow")
            expect(editor).to_be_visible()
            assert len(writes) == count
            editor.locator(".edit-cancel").click()

            page.locator("#filter-toggle").click()
            page.locator('[name="price-min"]').fill("35500")
            expect(cards).to_have_count(1)
            expect(twin).to_have_count(1)
            page.locator("#filter-reset").click()
            twin.locator(".more-ads").click()
            expect(page.locator(".other-ads a")).to_have_count(1)
            expect(page.locator(".other-ads a")).not_to_contain_text("£")
            page.keyboard.press("Escape")

            twin.locator(".edit-listing").click()
            editor.locator('[data-restore="price"]').click()
            expect(field("price")).to_have_value("22000")
            saved = save()
            assert not any("price" in v or "price_scan" in v for v in saved.values()), saved
            figures("€99,999", "€11,111")
            order("€26,400", "€30,000", "€35,000")
            expect(twin.locator(".change")).to_have_count(1)
            twin.locator(".edit-listing").click()
            field("price").fill("30000")
            save()
            figures("€35,500", "€30,000")

            # An ad found later takes the corrected price, until the seller changes the price of one ad.
            count = len(writes)
            rows.append(dict(later_row, currency="GBP", price=22100, price_eur=26520))
            car["active"] = 5
            page.reload()
            load_font(page)
            figures("€36,000", "€30,000")
            page.locator("#group-matches").click()
            expect(twin.locator(".price-alt")).to_have_text(["£30,000"] * 3)
            rows[1].update(price=21000, price_eur=25200)
            page.reload()
            load_font(page)
            figures("€99,999", "€11,111")
            expect(twin.locator(".price-alt")).to_have_count(3)
            assert sorted(twin.locator(".price-alt").all_text_contents()) == ["£21,000", "£22,000", "£22,100"]
            twin.first.locator(".edit-listing").click()
            expect(twin.locator('[data-restore="price"]')).to_have_count(0)
            assert len(writes) == count, "checking a price should not write"
        check_names(page, cards, rows, writes)
        assert not errors, errors
        print(f"Verified manual labels at {width}px")
    finally:
        if errors:
            print(errors)
        page.close()


def check_names(page, cards, rows, writes):
    """Short names in place of headlines: tooltip, search, manual series and version, manual name and its reset."""
    headline = "Lotus Elise Early *** SUPERB, garaged ***"
    rows[3]["title"] = headline
    page.reload()
    load_font(page)
    card = card_of(cards, "Lotus Elise Early")
    name, editor = card.locator(".title"), card.locator(".listing-editor")
    title = editor.locator('[name="title"]')

    def save():
        count = len(writes)
        editor.locator('[type="submit"]').click()
        expect(editor).to_have_count(0)
        assert len(writes) == count + 1, "one save should be one write"
        return writes[-1]["listing_overrides"]["1"].get("one:13", {})

    expect(name).to_have_text("Lotus Elise S1")
    expect(name).to_have_attribute("title", headline)
    total = cards.count()
    page.locator("#find").fill("superb")
    expect(cards).to_have_count(1)
    expect(name).to_have_text("Lotus Elise S1")
    page.locator("#find").fill("")
    expect(cards).to_have_count(total)

    card.locator(".edit-listing").click()
    expect(title).to_have_value("Lotus Elise S1")
    editor.locator('[name="series"]').select_option("S2")
    editor.locator('[name="group"]').select_option("s2-toy-r")
    assert "title" not in save(), "an untouched name was stored"
    expect(name).to_have_text("Lotus Elise S2 111R")

    card.locator(".edit-listing").click()
    expect(title).to_have_value("Lotus Elise S2 111R")
    editor.locator('[name="year"]').fill("2005")
    assert "title" not in save(), "saving another field stored a name"

    card.locator(".edit-listing").click()
    title.fill("Weekend car")
    assert save()["title"] == "Weekend car"
    expect(name).to_have_text("Weekend car")
    expect(name).to_have_attribute("title", headline)
    for word in ("weekend", "superb"):
        page.locator("#find").fill(word)
        expect(cards).to_have_count(1)
    page.locator("#find").fill("")

    card.locator(".edit-listing").click()
    editor.locator('[data-restore="title"]').click()
    expect(title).to_have_value("Lotus Elise S2 111R")
    assert "title" not in save()
    expect(name).to_have_text("Lotus Elise S2 111R")


# one:10 and two:11 are one car; two single cars, one British car and one sold car.
MARK_ROWS = [
    *LABEL_ROWS[:2],
    dict(LABEL_ROWS[2], price=20000),
    dict(LABEL_ROWS[3], price=10000),
    dict(KNOWN, id="one:14", title="Lotus Elise British", year=2010, mileage=21000, country="GB", first_seen=700),
    dict(KNOWN, id="one:15", title="Lotus Elise Gone", year=2008, mileage=45000, active=0, first_seen=600),
]
TWINS = ["one:10", "two:11"]
# Every part of a card that a mark button could cover. Text is measured by its letters, cut off where the box ends.
MARK_CLASHES = """card => {
  const c = card.getBoundingClientRect(), found = [];
  const round = b => [b.left - c.left, b.top - c.top, b.width, b.height].map(n => Math.round(n * 10) / 10);
  const hit = (a, b) => [Math.min(a.right, b.right) - Math.max(a.left, b.left), Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top)];
  const shown = n => n.checkVisibility({visibilityProperty: true, opacityProperty: true}) && n.getBoundingClientRect().width > 0;
  const marks = [...card.querySelectorAll('[data-mark]')];
  if (marks.length !== 2) found.push(['buttons', marks.length]);
  const others = [...card.querySelectorAll('.title, .badge, .hist, .photo-paint .paint-swatch, .loc, .price-row, .when')]
    .filter(shown).map(node => {
      let box = node.getBoundingClientRect();
      if (node.matches('.title')) {
        const range = document.createRange(); range.selectNodeContents(node);
        const t = range.getBoundingClientRect();
        box = new DOMRect(t.left, t.top, Math.min(t.right, box.right) - t.left, t.height);
      }
      return [node.getAttribute('class'), box];
    });
  for (const [i, mark] of marks.entries()) {
    const m = mark.getBoundingClientRect(), name = mark.dataset.mark;
    if (!shown(mark)) { found.push([name, 'hidden']); continue; }
    if (m.left < c.left - .5 || m.top < c.top - .5 || m.right > c.right + .5 || m.bottom > c.bottom + .5)
      found.push([name, 'leaves the card', round(m), [c.width, c.height]]);
    for (const [other, box] of [...others, ...marks.slice(i + 1).map(n => [n.dataset.mark, n.getBoundingClientRect()])]) {
      const [x, y] = hit(m, box);
      if (x > .5 && y > .5) found.push([name, round(m), 'covers', other, round(box), 'by', Math.round(x * 10) / 10, Math.round(y * 10) / 10]);
    }
  }
  return found;
}"""


def check_marks(browser, width):
    """Favorites and pins: saved per search for every ad of a car, filtering, slow and refused writes, layout."""
    touch = width < 500
    config = {"cars": [CAR], "interval": "day", "alerts_off": [2], "color_overrides": {"2": {"one:3": "White"}},
              "favorites": {"2": ["one:98"]}, "pins": {"2": ["one:99"]}}
    kept = copy.deepcopy(config)
    rows = [dict(row) for row in MARK_ROWS]
    writes, errors, reject, hold, held = [], [], [], [], []
    headers = {"Access-Control-Allow-Origin": "*", "Access-Control-Allow-Methods": "GET, PUT",
               "Access-Control-Allow-Headers": "authorization, content-type, x-github-api-version"}

    def accept(r):
        body = r.request.post_data_json
        assert body["branch"] == "data" and body["sha"] == str(len(writes))
        writes.append(json.loads(base64.b64decode(body["content"])))
        config.clear()
        config.update(writes[-1])
        return r.fulfill(json={}, headers=headers)

    def route(r):
        req = r.request
        url = urlsplit(req.url)
        name = Path(url.path).name
        if url.hostname == "demo.github.io" and req.method == "GET":
            return serve(r, url.path)
        if url.hostname not in ("api.github.com", "raw.githubusercontent.com"):
            return r.abort()
        if req.method == "OPTIONS":
            return r.fulfill(status=204, headers=headers)
        if req.method == "GET" and name == "runs":
            return r.fulfill(json={"total_count": 0}, headers=headers)
        if req.method == "GET" and name == "config.json" and req.headers.get("accept") == "application/vnd.github+json":
            content = base64.b64encode(json.dumps(config).encode()).decode()
            return r.fulfill(json={"sha": str(len(writes)), "content": content}, headers=headers)
        if req.method == "PUT" and name == "config.json":
            if reject:
                return r.fulfill(status=403, json={"message": "Write denied"}, headers=headers)
            if hold:
                hold.clear()
                return held.append(r)  # answered later
            return accept(r)
        if req.method == "GET" and name in ("config.json", "state.json", "1.json"):
            data = {"config.json": config, "state.json": dict(STATE, listings={"1": rows}),
                    "1.json": {"prices": {}, "snapshots": []}}
            return r.fulfill(json=data[name], headers=headers)
        errors.append(f"Unexpected {req.method} {url.path}")
        return r.abort()

    def open_page(token):
        # reduced_motion: this measures resting layouts.
        page = browser.new_page(viewport={"width": width, "height": 800}, has_touch=touch, is_mobile=touch, reduced_motion="reduce")
        page.set_default_timeout(6000)
        page.on("pageerror", lambda err: errors.append(str(err)))
        if token:
            page.add_init_script("localStorage.setItem('ot_token', 'fake-token')")
        page.route("**/*", route)
        page.goto(PAGE)
        load_font(page)
        return page

    page = open_page(True)
    cards = page.locator("article.card")
    favorites, count = page.locator("#favorites"), page.locator("#favorite-count")

    def card(ident):
        return page.locator(f'article.card[data-id="{ident}"]')

    def mark(ident, kind):
        return card(ident).locator(f'[data-mark="{kind}"]')

    def tap(button):
        button.tap() if touch else button.click()

    def order():
        return cards.evaluate_all("cards => cards.map(card => card.dataset.id)")

    def saved(total):
        """Wait for the write, and check that it left everything else alone."""
        for _ in range(100):
            if len(writes) >= total:
                break
            page.wait_for_timeout(20)
        assert len(writes) == total, (width, total, len(writes))
        for key, value in kept.items():
            if key in ("favorites", "pins"):
                assert config[key]["2"] == value["2"], (width, key, config[key])
            else:
                assert config[key] == value, (width, key, config.get(key))

    def reload():
        page.reload()
        load_font(page)

    try:
        expect(cards).to_have_count(3)
        start = order()
        twin, rover, early = start
        assert twin in TWINS and [rover, early] == ["one:12", "one:13"], start
        for button in page.locator("[data-mark]").all():
            expect(button).to_have_attribute("aria-pressed", "false")

        # No favorites yet.
        expect(count).to_be_hidden()
        tap(favorites)
        expect(favorites).to_have_attribute("aria-pressed", "true")
        expect(cards).to_have_count(0)
        expect(page.locator("#results .empty h2")).to_have_text("No favorites yet")
        page.locator("#filter-reset").click()
        expect(cards).to_have_count(3)

        # A pin moves the card to the front, whatever the order.
        pin = mark(early, "pins")
        tap(pin)
        expect(pin).to_have_attribute("aria-pressed", "true")
        expect(pin).to_be_focused()
        expect(card(early)).to_have_class(re.compile(r"\bpinned\b"))
        assert order() == [early, twin, rover], order()
        saved(1)
        assert config["pins"] == {"1": [early], "2": ["one:99"]}, config["pins"]
        for sort in ("price_desc", "year", "price_asc", "mileage", "newest"):
            page.locator("#sort").select_option(sort)
            expect(cards).to_have_count(3)
            assert order()[0] == early, (sort, order())
        tap(pin)
        expect(pin).to_have_attribute("aria-pressed", "false")
        expect(pin).to_be_focused()
        expect(card(early)).not_to_have_class(re.compile(r"\bpinned\b"))
        assert order() == start, order()
        saved(2)
        assert config["pins"] == {"2": ["one:99"]}, config["pins"]

        # A favorite counts for every ad of the car, and counts as one car.
        heart = mark(twin, "favorites")
        tap(heart)
        expect(heart).to_have_attribute("aria-pressed", "true")
        expect(heart).to_be_focused()
        expect(count).to_have_text("1")
        saved(3)
        assert sorted(config["favorites"]["1"]) == TWINS, config["favorites"]
        tap(favorites)
        expect(cards).to_have_count(1)
        expect(card(twin)).to_have_count(1)
        page.locator("#filter-reset").click()
        expect(favorites).to_have_attribute("aria-pressed", "false")
        expect(cards).to_have_count(3)
        # Removing the last favorite while only favorites show leaves the empty state.
        tap(favorites)
        tap(heart)
        expect(cards).to_have_count(0)
        expect(page.locator("#results .empty h2")).to_have_text("No favorites yet")
        expect(favorites).to_be_focused()
        expect(count).to_be_hidden()
        saved(4)
        assert config["favorites"] == {"2": ["one:98"]}, config["favorites"]
        page.locator("#filter-reset").click()

        # A second tap during a slow write: both are saved, and neither mark flickers.
        hold.append(True)
        first, second = mark(rover, "favorites"), mark(early, "favorites")
        tap(first)
        tap(second)
        page.evaluate("""ids => {
          window.flicker = [];
          const look = () => ids.forEach(id => {
            const button = document.querySelector(`.card[data-id="${id}"] [data-mark="favorites"]`);
            if (button?.getAttribute('aria-pressed') !== 'true') window.flicker.push(id);
          });
          new MutationObserver(look).observe(document.querySelector('#results'), {subtree: true, childList: true, attributes: true});
          look();
        }""", [rover, early])
        expect(count).to_have_text("2")
        page.evaluate("refreshState()")  # a poll that still reads the old file
        for button in (first, second):
            expect(button).to_have_attribute("aria-pressed", "true")
        assert len(held) == 1 and len(writes) == 4, (len(held), len(writes))
        accept(held.pop())
        saved(6)
        assert sorted(config["favorites"]["1"]) == [rover, early], config["favorites"]
        page.evaluate("refreshState()")
        expect(count).to_have_text("2")
        assert page.evaluate("window.flicker") == [], page.evaluate("window.flicker")

        # A refused write puts the mark back.
        reject.append(True)
        for kind in ("favorites", "pins"):
            if page.locator("#toast").count():
                page.locator("#toast").evaluate("t => t.textContent = ''")
            button = mark(twin if kind == "favorites" else early, kind)
            tap(button)
            expect(page.locator("#toast")).to_have_text("GitHub: Write denied")
            expect(page.locator("#toast")).to_have_class(re.compile(r"\bshow\b"))
            expect(button).to_have_attribute("aria-pressed", "false")
        expect(count).to_have_text("2")
        expect(page.locator(".card.pinned")).to_have_count(0)
        assert order() == start and len(writes) == 6, (order(), len(writes))
        reject.clear()

        # A pinned British car shows although the United Kingdom starts unticked. A favorite one does not.
        config["favorites"].pop("1")
        reload()
        page.locator("#filter-toggle").click()
        tick(page, "country", "GB")
        expect(cards).to_have_count(4)
        tap(mark("one:14", "pins"))
        saved(7)
        reload()
        expect(cards).to_have_count(4)
        assert order()[0] == "one:14", order()
        expect(mark("one:14", "pins")).to_have_attribute("aria-pressed", "true")
        tap(mark("one:14", "pins"))
        saved(8)
        tap(mark("one:14", "favorites"))
        saved(9)
        reload()
        expect(cards).to_have_count(3)
        expect(card("one:14")).to_have_count(0)
        tap(favorites)
        expect(cards).to_have_count(1)
        expect(card("one:14")).to_have_count(1)

        # A sold favorite stays behind "Show sold", and the page says so.
        config["favorites"]["1"] = ["one:15"]
        reload()
        tap(favorites)
        expect(cards).to_have_count(0)
        past = page.locator("#past-results")
        expect(past).to_have_text("Show 1 sold favorite")
        past.click()
        expect(cards).to_have_count(1)
        expect(mark("one:15", "favorites")).to_have_attribute("aria-pressed", "true")
        assert len(writes) == 9
        page.close()

        # Without a token nothing changes, and Settings opens.
        config.clear()
        config.update(copy.deepcopy(kept))
        for kind in ("pins", "favorites"):
            page = open_page(False)
            cards = page.locator("article.card")
            expect(cards).to_have_count(3)
            before = order()
            tap(mark(before[-1], kind))
            expect(page.locator("#settings-dialog")).to_be_visible()
            expect(mark(before[-1], kind)).to_have_attribute("aria-pressed", "false")
            expect(page.locator(".card.pinned")).to_have_count(0)
            expect(page.locator("#favorite-count")).to_be_hidden()
            assert order() == before and len(writes) == 9 and config == kept, (order(), len(writes))
            page.close()

        # The buttons cover nothing, also next to both badges of a new auction lot and with marks set.
        rows += [dict(AUCTIONS[0], id="house:9", title="Lotus Elise Lot", first_seen=int(time.time()) - 100),
                 dict(ROWS[1], id="two:16", active=1)]
        config["pins"]["1"] = ["house:9", "two:16"]
        config["favorites"]["1"] = ["house:9"]
        page = open_page(True)
        cards = page.locator("article.card")
        expect(cards).to_have_count(5)
        expect(card("house:9").locator(".badge")).to_contain_text(["Auction", "New"])
        clashes = []
        for size in (width, 320) if width == 375 else (width,):
            page.set_viewport_size({"width": size, "height": 800})
            for layout in ("grid", "list", "compact"):
                page.locator(f'[data-view="{layout}"]').click()
                expect(page.locator("#results")).to_have_attribute("data-layout", layout)
                overflow = page.evaluate("document.documentElement.scrollWidth - innerWidth")
                if overflow > 0:
                    clashes.append((size, layout, "page overflows", overflow))
                for item in cards.all():
                    item.scroll_into_view_if_needed()
                    page.evaluate("() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))")
                    found = item.evaluate(MARK_CLASHES)
                    if found:
                        clashes.append((size, layout, item.get_attribute("data-id"), found))
                if SHOTS:
                    page.locator("#results").screenshot(path=f"{SHOTS}/marks-{size}-{layout}.png")
        assert not clashes, "\n".join(map(str, clashes))
        assert not errors, errors
        print(f"Verified favorites and pins at {width}px")
    finally:
        page.close()


if __name__ == "__main__":
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"))
        for width in (1280, 320):
            check_github_edits(browser, width, listing_edits=True)
        for width in (1440, 1280, 900, 768, 440, 375, 320):
            check(browser, width)
            check(browser, width, AUCTION_STATE)
        for width in (1280, 375):
            check_github_edits(browser, width)
        for width in (1280, 390, 375, 320):
            check_labels(browser, width)
        for width in (1280, 375):
            check_hidden_country(browser, width)
        for width in (1280, 375):
            check_marks(browser, width)
        for width in (390, 320):
            check_alert_switches(browser, width)
        check_pull_refresh(browser)
        browser.close()
