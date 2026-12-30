"""Offline tests for the Redline Specialist Cars source. Fixtures mirror the real markup."""
import json
import unittest
from unittest.mock import patch

from sources import redline
from sources._site import LayoutError

ELISE = {"make": "Lotus", "model": "Elise", "filters": {}}
PHOTO = redline.BASE + "/wp-content/uploads/first.jpg"


def card(ident, model="Elise", price="£37,950", tag="New in stock", details="JUST ARRIVED"):
    url = f"{redline.BASE}/car/lotus-{model.lower()}-{ident}/"
    return f"""<div class="col-md-4" data-at-price="37950" data-at-year="2019" data-at-mileage="1000">
<div class="product-card"><div class="owl-carousel cars-slider">
<div class="product-card-img-tag bg-deep-red">{tag}</div>
<div class="item"><a href="{url}" class="product-card-img" style="background-image: url({PHOTO})"></a></div>
<div class="item"><a href="{url}" class="product-card-img" style="background-image: url(https://x/2.jpg)"></a></div>
</div><div class="icons card-specs"><span><i class="fa-solid fa-calendar-days"></i> 2019</span>
<span><i class="fa-light fa-gas-pump"></i> Petrol</span></div>
<div class="product-content"><div><div><h4 class="text-uppercase">Lotus  {model}</h4>
<p>1.8 Sport 220 2dr</p><p class="details">{details}</p></div></div>
<div class="price-row"><span class="price">{price}</span></div>
<a class="item-link" href="{url}"></a></div></div></div>"""


def answer(*cards, count=None, pages=1, success=True):
    return json.dumps({"success": success, "count": len(cards) if count is None else count,
                       "total_pages": pages, "current_page": 1, "html": "".join(cards)})


def search(*answers, car=ELISE, max_pages=3):
    with patch.object(redline, "fetch", side_effect=list(answers)) as fetch, patch.object(redline, "polite_sleep"):
        return redline.search(car, ["GB"], max_pages), fetch


class Redline(unittest.TestCase):
    def test_full_advert(self):
        found, fetch = search(answer(card("101")))
        self.assertEqual(fetch.call_args.args[0], redline.API + "?make=Lotus")
        self.assertIn("OccasionTracker", fetch.call_args.kwargs["headers"]["User-Agent"])
        self.assertTrue(found.complete)
        row = found.listings[0]
        expected = {"id": "redline:101", "url": redline.BASE + "/car/lotus-elise-101/", "title": "Lotus Elise",
                    "version": "1.8 Sport 220 2dr", "price": 37950, "currency": "GBP", "year": 2019,
                    "mileage": 1609, "fuel": "Petrol", "image": PHOTO, "country": "GB", "seller": redline.NAME}
        self.assertEqual({k: row[k] for k in expected}, expected)

    def test_skips_other_model_sold_and_reserved(self):
        found, _ = search(answer(card("1", "Emira"), card("2", tag="Sold"), card("3", details="DEPOSIT TAKEN"),
                                 card("4", price="RESERVED"), card("5", price="POA", details="SOLD WITH HISTORY")))
        self.assertEqual([(r["id"], r["price"]) for r in found.listings], [("redline:5", None)])
        self.assertTrue(found.complete)

    def test_no_stock_is_an_honest_empty_result(self):
        found, _ = search(answer())
        self.assertEqual((found.listings, found.complete), ([], True))

    def test_changed_answer_is_a_layout_error(self):
        for bad in ("<html></html>", answer(success=False), answer("<div>new design</div>", count=2), "[]"):
            with self.assertRaises(LayoutError):
                search(bad)

    def test_pages(self):
        pages = (answer(card("1"), count=2, pages=2), answer(card("2"), count=2, pages=2))
        found, fetch = search(*pages)
        self.assertEqual(fetch.call_args.args[0], redline.API + "?make=Lotus&page=2")
        self.assertEqual((len(found.listings), found.complete), (2, True))
        self.assertFalse(search(*pages, max_pages=1)[0].complete)

    def test_no_request_for_other_country_or_no_make(self):
        with patch.object(redline, "fetch") as fetch:
            self.assertEqual(redline.search(ELISE, ["NL"], 3).listings, [])
            self.assertEqual(redline.search({"make": "", "model": ""}, ["GB"], 3).listings, [])
            fetch.assert_not_called()


if __name__ == "__main__":
    unittest.main()
