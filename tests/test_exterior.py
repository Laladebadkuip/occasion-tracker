import io
import socket
import sqlite3
import threading
import time
import unittest
from unittest.mock import Mock, patch

from PIL import Image, ImageDraw

import exterior


def _sample_photo(body, background, wheels=True):
    image = Image.new("RGB", (192, 128), background)
    draw = ImageDraw.Draw(image)
    draw.polygon(
        ((18, 80), (29, 67), (66, 55), (80, 43), (126, 43), (143, 56),
         (166, 65), (176, 89), (161, 95), (20, 95)),
        fill=body,
    )
    if wheels:
        for x in (47, 144):
            draw.ellipse((x - 12, 78, x + 12, 102), fill="#19191b")
            draw.ellipse((x - 7, 83, x + 7, 97), fill="#cccccc")
    data = io.BytesIO()
    image.save(data, format="PNG")
    return data.getvalue()


def _front_photo(body, *, sky="#c2d6df", ground="#999b99", trim=True, stripe=False):
    image = Image.new("RGB", (192, 128), sky)
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 48, 191, 127), fill=ground)
    if trim:
        draw.polygon(((55, 60), (70, 39), (124, 42), (145, 62)), fill="#283034")
        draw.ellipse((22, 91, 175, 109), fill="#27292b")
    draw.polygon(((37, 73), (53, 61), (135, 57), (161, 70), (170, 83),
                  (163, 97), (39, 97), (26, 88)), fill=body)
    if trim:
        draw.polygon(((43, 76), (63, 73), (63, 80), (41, 84)), fill="#ccd0d0")
        draw.polygon(((140, 71), (159, 77), (159, 82), (142, 78)), fill="#ccd0d0")
        draw.rectangle((69, 90, 132, 99), fill="#202525")
    if stripe:
        draw.rectangle((92, 59, 97, 87), fill="#2864bd")
    data = io.BytesIO()
    image.save(data, format="PNG")
    return data.getvalue()


class TextColorTests(unittest.TestCase):
    def test_prioritizes_structured_exterior_color(self):
        self.assertEqual(exterior.color_from_text({
            "exterior_color": "Gris argent métallisé", "color": "Gray", "title": "Blue Elise"
        }), "Silver")
        self.assertEqual(exterior.color_from_text({"color": "SCHWARZMETALLIC"}), "Black")
        self.assertEqual(exterior.color_from_text({"color": "Red / White", "title": "Red Elise"}), "")

    def test_normalizes_structured_paint_values(self):
        cases = (
            ({"name": "Blau", "value": "BLUE"}, "Blue"),
            ({"id": 3, "value": {"label": "Gris argent métallisé"}}, "Silver"),
            ({"name": "Gray", "manufacturerColor": "New Aluminium"}, "Silver"),
            ({"name": "Red", "value": "Blue"}, ""),
            ({"interiorColor": "Red", "id": 4}, ""),
            ("Storm-Titanium metallic", "Gray"),
            ({"name": "White", "bodyColorOriginal": "Magnetic Blue"}, "Blue"),
            ("TITANGRAUMETALLICLACK", "Gray"),
            ("Blanco nacarado", "White"),
            ("Verde metalizada", "Green"),
            ("Calypso Red over White with Black and Red leather", ""),
            ("Black Pack", ""),
            ("Gold Leaf", ""),
            ("White / Multicolour", ""),
        )
        for paint, expected in cases:
            with self.subTest(paint=paint):
                self.assertEqual(exterior.explicit_paint(paint), expected)

    def test_seller_paint_can_resolve_a_structured_alternative(self):
        self.assertEqual(exterior.color_from_text({
            "color": "Zilver of Grijs", "description": "Gespoten in Storm Titanium.",
        }), "Gray")
        self.assertEqual(exterior.color_from_text({
            "color": "Zilver of Grijs", "title": "Silver Elise",
        }), "")

    def test_exterior_details_in_multiple_languages(self):
        cases = (
            ("12/2021, colore rosso, con 15.000 km.", "Red"),
            ("Lotus Elise British Racing Green acquistata presso il concessionario.", "Green"),
            ("Silver with blue interior.", "Silver"),
            ("Exterior Colour: Blue Interior Colour: Red", "Blue"),
            ("Farbe: Dunkelgrün. Innenausstattung: Leder schwarz", "Green"),
            ("Couleur extérieure : Bleu métal, intérieur noir.", "Blue"),
            ("Gespoten in Norfolk Mustard met zwart leder.", "Yellow"),
            ("Finished in Lotus Calypso Red with a black soft top.", "Red"),
            ("Solar Yellow Metallic, ich biete meinen Lotus Elise an.", "Yellow"),
            ("The Azure Blue exterior is complemented by the black leather interior.", "Blue"),
            ("Storm Titanium with red leather interior.", "Gray"),
            ("Kleur: Grijs metallic Referentienummer 1234", "Gray"),
            ("Sa couleur d’origine est Storm Titanium.", "Gray"),
            ("Colore esterno: Rossa. Colore interni: Neri.", "Red"),
            ("<p>Au&szlig;enfarbe:<br> Dunkelgrau Metallic</p><p>Verdeck: Schwarz</p>", "Gray"),
            ("Originally finished in silver, now resprayed in British Racing Green.", "Green"),
            ("Calypso Red over White with Black and Red leather.", ""),
            ("Finished in Blue with Red bodywork.", ""),
            ("Colour: black and white", ""),
            ("Relatively shiny paint in Cobalt Blue.", "Blue"),
            ("Finition blanche avec jantes noires.", "White"),
            ("La peinture blanche est éclatante.", "White"),
            ("Uitgevoerd in de iconische Sprintblauw.", "Blue"),
            ("2008 Elise in sehr seltenem Werkssondermodell IBIS WEISS lackiert.", "White"),
            ("Ein guter Wagen in Ice-Blau Metallic.", "Blue"),
            ("Lackierung in Storm Titanium, Sitze mit roten Nähten.", "Gray"),
            ("Innenausstattung: Leder in Schwarz. Karosserie in Englischgrün.", "Green"),
            ("Colore della carrozzeria: Blu metallizzato, interni in pelle rossa.", "Blue"),
            ("Color de la carrocería: Gris metalizado con capota negra.", "Gray"),
            ("Finished in red with a spare hardtop in pearlescent white.", "Red"),
            ("Oorspronkelijk uitgevoerd in Norfolk Mustard, nu gespoten in blauw.", "Blue"),
            ("The red and white exterior has been polished.", ""),
        )
        for description, expected in cases:
            with self.subTest(description=description):
                self.assertEqual(exterior.color_from_text({"description": description}), expected)

    def test_first_usable_paint_from_feed_preserves_ambiguous_values(self):
        self.assertEqual(exterior.paint_field({"manufacturerColor": "Unknown", "bodyColour": "Noir"}), "Noir")
        self.assertEqual(exterior.paint_field({"exteriorColour": "Red / White", "color": "Green"}), "Red / White")
        self.assertIsNone(exterior.paint_field({"vehicleInteriorColor": "Red", "trimColour": "Black"}))
        self.assertEqual(exterior.paint_field({"colour": ""}, {"kleur": "Groen"}), "Groen")

    def test_headline_color_ignores_trim(self):
        self.assertEqual(exterior.color_from_text({"title": "Lotus Elise White | Black Pack"}), "White")
        self.assertEqual(exterior.color_from_text({"title": "Lotus Elise 111R, lichtblauw"}), "Blue")
        self.assertEqual(exterior.color_from_text({"title": "Elise 111R met zwarte velgen"}), "")
        self.assertEqual(exterior.color_from_text({"title": "Lotus Elise | Blue Alcantara Seats"}), "")
        self.assertEqual(exterior.color_from_text({"version": "Edizione limitata Type 49 Gold Leaf"}), "")
        self.assertEqual(exterior.color_from_text({"title": "Elise in solid red with blue and white stripes"}), "Red")
        self.assertEqual(exterior.color_from_text({"title": "Elise | Wheel Colour: Blue"}), "")
        self.assertEqual(exterior.color_from_text({"title": "Lotus Elise. Red leather seats. Red mohair soft top."}), "")
        self.assertEqual(exterior.color_from_text({"title": "Lotus Elise | Innenfarbe - Rot"}), "")

    def test_unrelated_text_and_interior_color_are_unknown(self):
        for description in ("A blue Lotus was seen in one of the pictures",
                            "Interieur kleur: zwart", "Finished in black leather",
                            "Wheels freshly painted in black", "Couleur de la sellerie: noir",
                            "The black and red leather is new.", "Leather seats are finished in blue",
                            "Hard-top finished in Motorsport Green.",
                            "Incluye capota pintada en Aspen White.",
                            "I sold my previous Elise in Motorsport Green."):
            with self.subTest(description=description):
                self.assertEqual(exterior.color_from_text({"description": description}), "")

    def test_factory_paint_requires_context_for_the_advertised_vehicle(self):
        self.assertEqual(exterior.named_paint("Finished in Lotus Magma Red."), "Red")
        self.assertEqual(exterior.named_paint("The previous owner had another Elise in Storm Titanium."), "")
        self.assertEqual(exterior.named_paint("An optional hardtop finished in Aspen White."), "")
        self.assertEqual(exterior.named_paint("Oorspronkelijk uitgevoerd in Norfolk Mustard."), "")


class LocalPaintTests(unittest.TestCase):
    def test_paint_fields_in_other_eu_languages(self):
        for value, color in {"Biały": "White", "Czarny metalik": "Black", "Rød": "Red", "Grå metallic": "Gray",
                             "Fekete (metál)": "Black", "Бял": "White", "Roșu": "Red", "Tmavě modrá": "Blue",
                             "Prateado": "Silver", "Rdeča": "Red", "Must": "Black"}.items():
            self.assertEqual(exterior.explicit_paint(value), color, value)

    def test_ordinary_words_are_not_paint(self):
        for value in ("must see", "sort of", "Elan", "", "hall floor"):
            self.assertEqual(exterior.explicit_paint(value), "", value)
        self.assertEqual(exterior.color_from_text({"description": "You must see this car. Sort out a viewing."}), "")


class PhotoColorTests(unittest.TestCase):
    def test_side_panel_requires_distinct_body_color(self):
        self.assertEqual(exterior._color_in_photo(_sample_photo("#2878cf", "#c02026")), "Blue")
        self.assertEqual(exterior._color_in_photo(_sample_photo("#f4f4f4", "#454945")), "White")
        self.assertEqual(exterior._color_in_photo(_sample_photo("#ac1f2f", "#c02026")), "")
        self.assertEqual(exterior._color_in_photo(_sample_photo("#2878cf", "#c02026", wheels=False)), "")

    def test_front_fallback_requires_a_distinct_panel_and_trim(self):
        cases = (
            ("#d92332", {}, "Red"),
            ("#2549ba", {}, "Blue"),
            ("#38a046", {"ground": "#3c9b43"}, ""),
            ("#2864bd", {"sky": "#2864bd"}, ""),
            ("#d92332", {"trim": False}, ""),
            ("#d0d0d0", {"stripe": True}, ""),
            ("#f3f3f3", {}, ""),
        )
        for body, kwargs, expected in cases:
            with self.subTest(body=body, options=kwargs):
                self.assertEqual(exterior._color_in_photo(_front_photo(body, **kwargs)), expected)

    def test_photo_targets_require_public_ipv4_and_https(self):
        def record(address):
            return socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, 443)

        resolver = Mock(return_value=[record("93.184.216.34")])
        self.assertEqual(
            exterior._public_photo_target("https://photos.example.com/car.jpg?size=2", resolver),
            ("photos.example.com", "93.184.216.34", "/car.jpg?size=2"),
        )
        for url in ("http://photos.example.com/car.jpg", "https://user@photos.example.com/car.jpg",
                    "https://photos.example.com:8080/car.jpg", "https://127.0.0.1/car.jpg"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                exterior._public_photo_target(url, resolver)
        resolver.return_value.append(record("127.0.0.1"))
        with self.assertRaises(ValueError):
            exterior._public_photo_target("https://photos.example.com/car.jpg", resolver)

    def test_redirect_rechecks_the_target(self):
        response = Mock(status=302)
        response.getheader.return_value = "https://127.0.0.1/car.jpg"
        connection = Mock()
        connection.__enter__ = Mock(return_value=connection)
        connection.__exit__ = Mock(return_value=False)
        connection.getresponse.return_value = response
        record = (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))
        with patch("socket.getaddrinfo", return_value=[record]), patch.object(
            exterior, "_PhotoConnection", return_value=connection
        ) as connect:
            with self.assertRaises(ValueError):
                exterior._download_photo("https://photos.example.com/car.jpg", time.monotonic() + 2)
        connect.assert_called_once()

    def test_jobs_round_robin_hosts_and_stay_within_batch_limit(self):
        urls = [f"https://a.example.com/{n}.jpg" for n in range(100)] + [
            "https://b.example.com/1.jpg", "https://c.example.com/1.jpg"
        ]
        self.assertEqual(list(exterior._ordered_photos(urls))[:3], [urls[0], *urls[-2:]])
        with patch.object(exterior, "_estimate_photo", return_value="Blue") as estimate:
            completed = dict(exterior._photo_results(urls, time.monotonic() + 2))
        self.assertEqual(estimate.call_count, exterior.PHOTO_LIMIT)
        self.assertEqual(len(completed), exterior.PHOTO_LIMIT)
        self.assertEqual(completed[urls[-1]], "Blue")

    def test_host_slots_are_bounded_and_pausing_prevents_new_requests(self):
        hosts = exterior._PhotoHosts()
        ready = threading.Barrier(3)
        release = threading.Event()
        deadline = time.monotonic() + 3

        def occupy():
            with hosts.request("a.example.com", deadline):
                ready.wait(timeout=2)
                release.wait(timeout=2)

        workers = [threading.Thread(target=occupy) for _ in range(2)]
        for worker in workers:
            worker.start()
        try:
            ready.wait(timeout=2)
            with self.assertRaises(exterior._PhotoDeferred):
                with hosts.request("a.example.com", time.monotonic() + .05):
                    self.fail("A third request to the same host was allowed")
            with hosts.request("b.example.com", deadline):
                pass
        finally:
            release.set()
            for worker in workers:
                worker.join()
        hosts.pause("a.example.com")
        with self.assertRaises(exterior._PhotoDeferred):
            with hosts.request("a.example.com", deadline):
                self.fail("A paused host accepted a request")

    def test_skips_cached_and_explicit_colors_and_updates_current_images(self):
        with sqlite3.connect(":memory:") as con:
            con.execute("""CREATE TABLE listings (
                car_id INTEGER, id TEXT, first_seen REAL, image TEXT, active INTEGER,
                color TEXT, color_estimated INTEGER, color_checked REAL, color_rank INTEGER DEFAULT 0,
                auction INTEGER DEFAULT 0)""")
            now = time.time()
            rows = (
                ("explicit", 7, 1, "Yellow", 0, None),
                ("estimate", 6, 1, "Green", 1, now),
                ("recent", 5, 1, None, 0, now),
                ("inactive", 4, 0, None, 0, None),
                ("unknown", 3, 1, None, 0, None),
                ("changed", 2, 1, None, 0, None),
                ("expired", 1, 1, None, 0, now - exterior.PHOTO_RETRY - 1),
                ("deferred", 0, 1, None, 0, None),
            )
            con.executemany("INSERT INTO listings VALUES (1, ?, ?, ?, ?, ?, ?, ?, 0, 0)", (
                (name, first, f"https://photos.example.com/{name}.jpg", active, color, estimated, checked)
                for name, first, active, color, estimated, checked in rows
            ))

            def results(urls, deadline):
                for url in urls:
                    if url.endswith("changed.jpg"):
                        con.execute("UPDATE listings SET image = 'https://example.com/new.jpg' WHERE id = 'changed'")
                        yield url, "Blue"
                    elif url.endswith("deferred.jpg"):
                        yield url, None
                    else:
                        yield url, "Blue" if url.endswith("unknown.jpg") else ""

            with patch.object(exterior, "_photo_results", side_effect=results) as mocked:
                exterior.refresh_photos(con, 1)
            self.assertEqual(len(mocked.call_args.args[0]), 4)
            colors = {name: (color, estimated, checked) for name, color, estimated, checked in con.execute(
                "SELECT id, color, color_estimated, color_checked FROM listings"
            )}
            self.assertEqual(colors["unknown"][:2], ("Blue", 1))
            self.assertEqual(colors["changed"], (None, 0, None))
            self.assertGreater(colors["expired"][2], now)
            self.assertEqual(colors["explicit"], ("Yellow", 0, None))
            self.assertEqual(colors["estimate"], ("Green", 1, now))
            self.assertEqual(colors["deferred"], (None, 0, None))
