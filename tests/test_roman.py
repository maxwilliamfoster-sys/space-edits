"""The Roman format (Max, 2026-12-11): music-only zooms of the Roman Space Telescope's first images, with dreamy music."""
import sys
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import gate  # noqa: E402
from spacepipe import compose, music, render, roman  # noqa: E402


def plan(seed, usage=None):
    with mock.patch.object(compose, "history", return_value={"usage": usage or {}, "edits": []}):
        return compose.plan(seed, template="roman")


class Plan(unittest.TestCase):
    def test_music_only_with_a_dreamy_track_and_clean_text(self):
        for seed in range(7000, 7012):
            p = plan(seed)
            self.assertEqual(p["template"], "roman")
            self.assertFalse(p["narrate"])
            self.assertTrue(p["music"].get("ethereal"), p["music"]["title"])
            self.assertIn("slowed + reverb", p["music"]["credit"])
            self.assertEqual(gate.text_lint(p), [], p["hook"])
            self.assertTrue(p["shots"][0]["asset"].startswith("roman_"))
            self.assertIn("Roman Space Telescope", p["shots"][0]["credit"])

    def test_hook_fits_the_two_line_band(self):
        for seed in range(7100, 7130):
            p = plan(seed)
            for L in [L for L in render.text_layers(p) if L.get("hook")]:
                self.assertTrue(380 <= L["y"] <= 520, (p["hook"], L))

    def test_least_used_image_comes_next(self):
        usage = {f"roman_{k}": 5 for k in roman.IMAGES}
        usage["roman_lmc"] = 0
        self.assertEqual(plan(7200, usage)["shots"][0]["asset"], "roman_lmc")

    def test_normal_pool_has_no_dreamy_tracks(self):
        self.assertFalse(any(t.get("ethereal") for t in music.usable(music.pool())))


class Share(unittest.TestCase):
    def test_launch_week_then_a_third(self):
        with mock.patch.dict("os.environ", {"ROMAN_SHARE": ""}):
            self.assertEqual(compose.roman_share(date(2026, 12, 11)), 0.7)
            self.assertEqual(compose.roman_share(date(2026, 12, 19)), 0.34)

    def test_env_and_constant_override(self):
        with mock.patch.dict("os.environ", {"ROMAN_SHARE": "0"}):
            self.assertEqual(compose.roman_share(date(2026, 12, 11)), 0.0)
        with mock.patch.object(compose, "ROMAN_SHARE", 0.5):
            self.assertEqual(compose.roman_share(), 0.5)


class Gate(unittest.TestCase):
    def test_two_romans_in_a_row_only_with_different_images(self):
        a = plan(7300, {f"roman_{k}": (0 if k == "orion" else 9) for k in roman.IMAGES})
        b = plan(7301, {f"roman_{k}": (0 if k == "carina" else 9) for k in roman.IMAGES})
        a2 = plan(7302, {f"roman_{k}": (0 if k == "orion" else 9) for k in roman.IMAGES})
        prev = gate.entry_for(a, [], "prev")
        self.assertFalse([r for r in gate.novelty(b, [], [prev]) if "same format" in r or "clip" in r])
        self.assertTrue([r for r in gate.novelty(a2, [], [prev]) if "clip roman_orion" in r])

    def test_an_image_may_come_back_after_three_edits(self):
        a = plan(7400, {f"roman_{k}": (0 if k == "abell" else 9) for k in roman.IMAGES})
        log = [gate.entry_for(a, [], "old")] + [dict(gate.entry_for(a, [], f"x{i}"), assets=[f"c{i}"], template="ai")
                                                 for i in range(3)]
        self.assertFalse([r for r in gate.novelty(a, [], log) if r.startswith("clip")])


if __name__ == "__main__":
    unittest.main()
