"""One-time migration: colors stated in stored title/version text reach ads that have no color yet."""
import os
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import exterior  # noqa: E402
import server  # noqa: E402


class StoredPaintMigrationTest(unittest.TestCase):
    def setUp(self):
        # Patch DB_PATH directly: other test modules set OT_DB at import time, and patch restores it afterwards.
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        patcher = patch.object(server, "DB_PATH", os.path.join(tmp, "stored_paint.db"))
        patcher.start()
        self.addCleanup(patcher.stop)
        server.init_db()

    def _run(self, sql, params=()):
        con = server.db()
        con.execute(sql, params)
        con.commit()
        con.close()

    def _rows(self):
        con = server.db()
        rows = {r["id"]: dict(r) for r in con.execute("SELECT * FROM listings")}
        con.close()
        return rows

    def test_stored_text_paint_applied_once(self):
        self._run("""INSERT INTO listings(car_id, id, title, version, color, color_rank, active) VALUES
                     (1, 'sold', 'Lotus Elise', 'Benzine, 1796cc, Cabriolet, Zwart, 2-deuren', '', 0, 0),
                     (1, 'live', 'Lotus Elise 1.8', '', '', 0, 1),
                     (1, 'red', 'Lotus Elise', 'Zwart', 'Red', 6, 1)""")

        # Clear the guard so the migration runs again on the next init_db.
        self._run("DELETE FROM settings WHERE key='stored_text_paint_checked'")
        server.init_db()
        rows = self._rows()
        self.assertEqual(rows["sold"]["color"], "Black")
        self.assertEqual(rows["sold"]["color_estimated"], 1)
        self.assertEqual(rows["sold"]["color_rank"], exterior.TITLE)
        self.assertEqual(rows["live"]["color"], "")
        self.assertEqual(rows["red"]["color"], "Red")
        self.assertEqual(rows["red"]["color_rank"], 6)

        # With the guard kept, another init_db must not apply the migration again: undo its effect and check it stays.
        self._run("UPDATE listings SET color='', color_rank=0 WHERE id='sold'")
        server.init_db()
        self.assertEqual(self._rows()["sold"]["color"], "")
        self.assertEqual(self._rows()["sold"]["color_rank"], 0)


if __name__ == "__main__":
    unittest.main()
