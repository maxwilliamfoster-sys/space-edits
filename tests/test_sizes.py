"""Sizes format (tracker test 'space-sizes', built 2026-12-06 from the view-ceiling report): an original rendered size ladder
that starts on a familiar object and jumps up in scale, ~30 s, alternating with the stock-footage formats."""
import math
import os
import re
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import gate  # noqa: E402
from spacepipe import compose, narrate, render, sizes  # noqa: E402

NO_HISTORY = {"usage": {}, "edits": []}


def plan(seed, template="sizes"):
    with mock.patch.object(compose, "history", return_value=NO_HISTORY):
        return compose.plan(seed, template)


class Ladders(unittest.TestCase):
    def test_every_stage_is_a_known_object_and_ladders_grow(self):
        for name, lad in sizes.LADDERS.items():
            self.assertGreaterEqual(len(lad["stages"]), 3, name)
            ms = [sizes.OBJECTS[k]["h"] for k in lad["stages"]]   # h: Everest goes by its height, not its base
            self.assertEqual(ms, sorted(ms), name)

    def test_hooks_pass_the_text_lint_and_fit_two_lines(self):
        for name, lad in sizes.LADDERS.items():
            for h in lad["hooks"]:
                p = dict(hook=h, hashtags=list(lad["tags"]))
                self.assertEqual(gate.text_lint(p), [], (name, h))
                self.assertLessEqual(len(textwrap.wrap(h.upper(), render.HOOK_WRAP)), 2, h)


class Plan(unittest.TestCase):
    def test_shape(self):
        for seed in range(6):
            p = plan(seed)
            self.assertEqual(p["template"], "sizes")
            self.assertEqual(len(p["shots"]), 1)
            s = p["shots"][0]
            self.assertEqual(s["src"], "rendered")
            self.assertTrue(s["asset"].startswith("sizes_"))
            dur = p["T0"] + p["total_beats"] * p["P"]
            self.assertTrue(27 <= dur <= 33, dur)
            starts = [t for _, t in s["sizes"]["stages"]]
            self.assertEqual(starts[0], 0.0)
            self.assertEqual(starts, sorted(starts))
            self.assertLess(starts[-1], dur - 3)

    def test_texts_fit_the_frame_and_the_closer_is_logged(self):
        p = plan(3)
        for L in render.text_layers(p):
            self.assertTrue(0 < L["y"] < 1920 - L["size"], L)
        e = gate.entry_for(p, [], "x")
        self.assertEqual(e["closer"], sizes.LADDERS[p["shots"][0]["sizes"]["ladder"]]["closer"])
        self.assertEqual(e["assets"], [p["shots"][0]["asset"]])

    def test_narration_is_one_line_per_stage_in_order(self):
        p = plan(4)
        cues = narrate.script(p)
        st = p["shots"][0]["sizes"]["stages"]
        self.assertEqual(len(cues), len(st))
        for c, (key, _) in zip(cues, st):
            self.assertEqual(c["options"], [sizes.OBJECTS[key]["say"]])
            self.assertLess(c["t0"], c["t1"])

    def test_back_to_back_sizes_is_rejected(self):
        p = plan(5)
        prev = gate.entry_for(plan(6), [], "prev")
        self.assertTrue(any("same format" in r for r in gate.novelty(p, [], [prev])))

    def test_nebulae_dropped_from_the_auto_zoom_rotation(self):
        self.assertNotIn("nebulae", compose.AUTO_ZOOM)
        with mock.patch.object(compose, "SIZES_SHARE", 0), mock.patch.object(compose, "TARGET_SHARE", 0), \
                mock.patch.object(compose, "FLASH_SHARE", 0), mock.patch.object(compose, "TOP7_SHARE", 0):
            self.assertFalse(any(plan(s, None)["template"] == "nebulae" for s in range(80)))

    def test_share_switches_it_off(self):
        with mock.patch.object(compose, "SIZES_SHARE", 0):
            self.assertFalse(any(plan(s, None)["template"] == "sizes" for s in range(60)))


class Render(unittest.TestCase):
    def test_short_render_has_every_frame(self):
        p = plan(7)
        s = dict(p["shots"][0], len=0.5)
        with tempfile.TemporaryDirectory() as d, mock.patch.object(sizes, "CACHE", Path(d)):
            out = sizes.render_shot(s)
            self.assertTrue(Path(s["file"]).exists())
            r = subprocess.run([sizes.FFMPEG, "-i", str(out), "-map", "0:v", "-c", "copy", "-f", "null", "-"],
                               capture_output=True, text=True)
            frames = int(re.findall(r"frame=\s*(\d+)", r.stderr)[-1])
            self.assertEqual(frames, math.ceil(0.5 * sizes.FPS))


class Mix(unittest.TestCase):
    def test_about_a_quarter_of_posts_are_size_ladders_and_never_two_in_a_row(self):
        import gate
        log, usage, seed = [], {}, 1000
        with mock.patch.object(compose, "history", side_effect=lambda: {"usage": usage, "edits": []}), \
                mock.patch.object(compose, "SIZES_SHARE", 0.25), mock.patch.object(compose, "ROMAN_SHARE", 1.0), \
                mock.patch.object(compose, "_gate_log", side_effect=lambda: log):
            while len(log) < 60:                          # 20 days
                seed += 1
                p = compose.plan(seed)
                if gate.novelty(p, [], log):
                    self.assertLess(seed, 3000)
                    continue
                for s in p["shots"]:
                    if not s.get("insert"):
                        usage[s["asset"]] = usage.get(s["asset"], 0) + 1
                log.append(gate.entry_for(p, [], str(seed)))
        kinds = [e["template"] for e in log]
        self.assertEqual(set(kinds), {"sizes", "roman"})
        self.assertTrue(0.15 <= kinds.count("sizes") / 60 <= 0.4, kinds.count("sizes"))
        self.assertNotIn(("sizes", "sizes"), list(zip(kinds, kinds[1:])))


if __name__ == "__main__":
    unittest.main()
