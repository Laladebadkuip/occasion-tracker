"""Exercise GitHub's scheduled and manual entry points without a browser or network."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import collect
import server


class ScheduleTests(unittest.TestCase):
    def test_due_slots(self):
        hour = 500000 * 3600
        self.assertFalse(collect.refresh_due("hour", hour + 7 * 60, hour + 55 * 60))
        self.assertTrue(collect.refresh_due("hour", hour + 22 * 60, hour + 67 * 60))
        self.assertTrue(collect.refresh_due("hour", hour, hour + 6 * 3600))
        for key in ("minute", "15min"):
            self.assertFalse(collect.refresh_due(key, hour + 60, hour + 899))
            self.assertTrue(collect.refresh_due(key, hour + 60, hour + 900))
        self.assertFalse(collect.refresh_due("day", hour, hour + 3600))
        self.assertTrue(collect.refresh_due("day", hour, hour + 86400))
        self.assertFalse(collect.refresh_due("manual", 0, hour))

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(server, "DB_PATH", str(self.root / "tracker.db")))
        self.scan = self.enterContext(patch.object(server, "refresh_all"))
        self.config = {"interval": "hour", "cars": [{"make": "Lotus", "model": "Elise", "id": 1}]}

    def invoke(self, *args):
        (self.root / "config.json").write_text(json.dumps(self.config))
        collect.main(["--data", str(self.root), *args])

    def test_one_full_scan_even_for_changed_cars(self):
        self.invoke()
        self.scan.assert_called_once_with(force_full=True)
        self.scan.reset_mock()
        con = server.db()
        self.addCleanup(con.close)
        server.set_setting(con, "last_refresh", 500000 * 3600)
        with patch("collect.time.time", return_value=500000 * 3600 + 100):
            self.invoke()
            self.scan.assert_not_called()
            self.invoke("--on-deploy")
            self.scan.assert_called_once_with(None, force_full=True)

    def test_manual_mode_and_targeted_refresh(self):
        self.config["interval"] = "manual"
        self.invoke()
        self.scan.assert_called_once_with(1, force_full=True)
        self.scan.reset_mock()
        self.invoke("--on-deploy")
        self.invoke()
        self.scan.assert_not_called()
        self.invoke("--force", "--car", "1")
        self.scan.assert_called_once_with(1, force_full=True)

    def test_failure_propagates_without_publishing(self):
        self.scan.side_effect = RuntimeError("no live sources")
        with self.assertRaisesRegex(RuntimeError, "no live sources"):
            self.invoke()
        self.assertFalse((self.root / "state.json").exists())

    def test_no_cars_no_refresh(self):
        self.config["cars"] = []
        self.invoke("--force")
        self.scan.assert_not_called()
