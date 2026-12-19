import io
import socket
import sqlite3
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


class TextColorTests(unittest.TestCase):
    def test_prioritizes_structured_exterior_color(self):
        self.assertEqual(exterior.color_from_text({
            "exterior_color": "Gris argent métallisé", "color": "Gray", "title": "Blue Elise"
        }), "Silver")
        self.assertEqual(exterior.color_from_text({"color": "SCHWARZMETALLIC"}), "Black")
        self.assertEqual(exterior.color_from_text({"color": "Red / White", "title": "Red Elise"}), "")

    def test_exterior_details_in_multiple_languages(self):
        cases = (
            ("Exterior Colour: Blue Interior Colour: Red", "Blue"),
            ("Farbe: Dunkelgrün. Innenausstattung: Leder schwarz", "Green"),
            ("Couleur extérieure : Bleu métal, intérieur noir.", "Blue"),
            ("Gespoten in Norfolk Mustard met zwart leder.", "Yellow"),
            ("Finished in Lotus Calypso Red with a black soft top.", "Red"),
            ("Colour: black and white", ""),
        )
        for description, expected in cases:
            with self.subTest(description=description):
                self.assertEqual(exterior.color_from_text({"description": description}), expected)

    def test_headline_color_ignores_trim(self):
        self.assertEqual(exterior.color_from_text({"title": "Lotus Elise White | Black Pack"}), "White")
        self.assertEqual(exterior.color_from_text({"title": "Lotus Elise 111R, lichtblauw"}), "Blue")
        self.assertEqual(exterior.color_from_text({"title": "Elise 111R met zwarte velgen"}), "")
        self.assertEqual(exterior.color_from_text({"title": "Lotus Elise | Blue Alcantara Seats"}), "")

    def test_unrelated_text_and_interior_color_are_unknown(self):
        for description in ("A blue Lotus was seen in one of the pictures",
                            "Interieur kleur: zwart", "Finished in black leather"):
            with self.subTest(description=description):
                self.assertEqual(exterior.color_from_text({"description": description}), "")


class PhotoColorTests(unittest.TestCase):
    def test_requires_wheels_and_distinct_body_color(self):
        self.assertEqual(exterior._color_in_photo(_sample_photo("#2878cf", "#c02026")), "Blue")
        self.assertEqual(exterior._color_in_photo(_sample_photo("#f4f4f4", "#454945")), "White")
        self.assertEqual(exterior._color_in_photo(_sample_photo("#ac1f2f", "#c02026")), "")
        self.assertEqual(exterior._color_in_photo(_sample_photo("#2878cf", "#c02026", wheels=False)), "")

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

    def test_skips_cached_and_explicit_colors_and_updates_current_images(self):
        with sqlite3.connect(":memory:") as con:
            con.execute("""CREATE TABLE listings (
                car_id INTEGER, id TEXT, first_seen REAL, image TEXT, active INTEGER,
                color TEXT, color_estimated INTEGER, color_checked REAL)""")
            now = time.time()
            rows = (
                ("explicit", 7, 1, "Yellow", 0, None),
                ("estimate", 6, 1, "Green", 1, now),
                ("recent", 5, 1, None, 0, now),
                ("inactive", 4, 0, None, 0, None),
                ("unknown", 3, 1, None, 0, None),
                ("changed", 2, 1, None, 0, None),
                ("expired", 1, 1, None, 0, now - exterior.PHOTO_RETRY - 1),
            )
            con.executemany("INSERT INTO listings VALUES (1, ?, ?, ?, ?, ?, ?, ?)", (
                (name, first, f"https://photos.example.com/{name}.jpg", active, color, estimated, checked)
                for name, first, active, color, estimated, checked in rows
            ))

            def estimate(url, deadline):
                if url.endswith("changed.jpg"):
                    con.execute("UPDATE listings SET image = 'https://example.com/new.jpg' WHERE id = 'changed'")
                    return "Blue"
                return "Blue" if url.endswith("unknown.jpg") else ""

            with patch.object(exterior, "_estimate_photo", side_effect=estimate) as mocked:
                exterior.refresh_photos(con, 1)
            self.assertEqual(mocked.call_count, 3)
            colors = {name: (color, estimated, checked) for name, color, estimated, checked in con.execute(
                "SELECT id, color, color_estimated, color_checked FROM listings"
            )}
            self.assertEqual(colors["unknown"][:2], ("Blue", 1))
            self.assertEqual(colors["changed"], (None, 0, None))
            self.assertGreater(colors["expired"][2], now)
            self.assertEqual(colors["explicit"], ("Yellow", 0, None))
            self.assertEqual(colors["estimate"], ("Green", 1, now))
