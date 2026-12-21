"""The Roman format (Max, 2026-12-11): a music-only montage. Earth first, then cuts across the Roman Space Telescope's first
images and one slow reveal, on dreamy music."""
import sys
import textwrap
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import gate  # noqa: E402
from spacepipe import compose, music, render, roman  # noqa: E402


def plan(seed, usage=None, log=()):
    with mock.patch.object(compose, "history", return_value={"usage": usage or {}, "edits": []}), \
            mock.patch.object(compose, "_gate_log", return_value=list(log)):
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
            self.assertTrue(p["shots"][-1]["asset"].startswith("roman_"))
            self.assertIn("Roman Space Telescope", p["shots"][-1]["credit"])

    def test_hook_fits_the_two_line_band(self):
        for seed in range(7100, 7130):
            p = plan(seed)
            for L in [L for L in render.text_layers(p) if L.get("hook")]:
                self.assertTrue(380 <= L["y"] <= 520, (p["hook"], L))

    def test_least_used_image_comes_next(self):
        usage = {f"roman_{k}": 5 for k in roman.IMAGES}
        usage["roman_lmc"] = 0
        self.assertEqual(plan(7200, usage)["shots"][-1]["asset"], "roman_lmc")

    def test_recent_reveal_is_skipped_even_when_least_used(self):
        # 12 Dec 2026: Fornax was the least-shown image AND the last reveal, so every seed picked it and the gate (no image
        # back within NO_REPEAT_ROMAN edits) refused all 20 - no upload that evening
        usage = {f"roman_{k}": 5 for k in roman.IMAGES}
        usage["roman_fornax"] = 1
        usage["roman_lmc"] = 2
        log = [{"template": "roman", "assets": ["roman_fornax"], "music": "-", "hook": "-", "closer": "-", "windows": []}]
        for seed in range(7600, 7620):
            p = plan(seed, usage, log)
            with self.subTest(seed=seed):
                self.assertEqual(p["shots"][-1]["asset"], "roman_lmc")
                self.assertFalse([r for r in gate.novelty(p, [], log) if r.startswith("clip") or "same format" in r])

    def test_all_images_recent_falls_back_to_least_used(self):
        log = [{"template": "roman", "assets": [f"roman_{k}"]} for k in roman.IMAGES]
        usage = {f"roman_{k}": 5 for k in roman.IMAGES}
        usage["roman_orion"] = 0
        with mock.patch.object(gate, "NO_REPEAT_ROMAN", 6):
            self.assertEqual(plan(7700, usage, log)["shots"][-1]["asset"], "roman_orion")

    def test_closer_is_big_and_clear_of_the_credit_card(self):
        # autopilot review 2026-12-13: the payoff line was 48 px (a third of the hook) and sat right on the credit card
        for seed in range(7800, 7830):
            p = plan(seed)
            total = p["total_beats"]
            closer = next(t for t in p["texts"] if t["k1"] == total)
            layers = [L for L in render.text_layers(p) if not L["hook"] and L["text"] in render.fit_lines(
                closer["text"], closer["size"], closer["font"])]
            self.assertTrue(layers, closer)
            for L in layers:
                self.assertGreaterEqual(L["size"], 64, L)
                self.assertGreaterEqual(L["y"], 380, L)
                self.assertLessEqual(L["y"] + L["size"] + 10, 700 - 20, L)   # credit card box starts at y 700
                self.assertLessEqual(render.text_width(L["text"], L["size"], L["font"]), render.MAX_TEXT_W, L)

    def test_no_line_starts_with_a_dot(self):
        for k in roman.IMAGES:
            p = plan(7900, {f"roman_{j}": (0 if j == k else 9) for j in roman.IMAGES})
            for L in render.text_layers(p):
                self.assertFalse(L["text"].lstrip().startswith("·"), L)

    def test_montage_shape(self):
        for seed in range(7500, 7520):
            p = plan(seed)
            sh, P = p["shots"], p["P"]
            self.assertIn(sh[0]["roman"]["img"], roman.OPENERS)        # home first
            self.assertIn("NASA", sh[0]["credit"])
            self.assertTrue(all(s["insert"] for s in sh[:-1]))
            self.assertFalse(sh[-1]["insert"])                           # only the reveal counts for novelty
            self.assertEqual(gate.entry_for(p, [], "x")["assets"], [sh[-1]["asset"]])
            self.assertTrue(all(s["beats"] * P >= 0.4 for s in sh))      # never more than 2.5 cuts a second
            self.assertGreaterEqual(sh[-1]["beats"] * P, 6.0)            # the reveal breathes
            self.assertTrue(20 <= p["total_beats"] * P + p["T0"] <= 22.5, p["total_beats"] * P)
            self.assertEqual(sum(s["beats"] for s in sh), p["total_beats"])
            self.assertEqual(p["hook_beats"], sh[0]["beats"] + sh[1]["beats"])   # the hook stays over the first cut
            self.assertGreaterEqual(p["hook_beats"] * P, 2.6)            # long enough to read
            self.assertLessEqual(sh[0]["beats"] * P, 2.5)                # the first cut comes early
            self.assertTrue(p["music_fx"])
            for a, b in zip(sh[1:-1], sh[2:-1]):
                self.assertNotEqual(a["asset"], b["asset"])             # a cut always changes image
            self.assertNotIn(sh[-1]["asset"], [s["asset"] for s in sh[1:-1]])

    def test_opener_hooks_pass_the_lint(self):
        import hook_lint
        for o in roman.OPENERS.values():
            for h in o["hooks"]:
                self.assertEqual(hook_lint.lint_hook(h, max_words=gate.HOOK_MAX_WORDS, specifics=gate.HOOK_SPECIFICS), [], h)
                self.assertLessEqual(len(textwrap.wrap(h.upper(), 20)), 2, h)   # plan_roman drops longer ones

    def test_enough_hooks_for_every_upload(self):
        # every post is a montage and a hook is barred for gate.NO_REPEAT_HOOK posts: each opener needs a pool well above that
        for o in roman.OPENERS.values():
            self.assertGreaterEqual(len(set(o["hooks"])), gate.NO_REPEAT_HOOK + 5)

    def test_normal_pool_has_no_dreamy_tracks(self):
        self.assertFalse(any(t.get("ethereal") for t in music.usable(music.pool())))


class Share(unittest.TestCase):
    def test_every_upload_is_a_montage(self):
        with mock.patch.dict("os.environ", {"ROMAN_SHARE": ""}):
            self.assertEqual(compose.roman_share(date(2026, 12, 11)), 1.0)
            self.assertEqual(compose.roman_share(date(2027, 6, 1)), 1.0)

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

    def test_montages_may_share_frames_but_not_with_other_formats(self):
        a = plan(7500, {f"roman_{k}": (0 if k == "orion" else 9) for k in roman.IMAGES})
        b = plan(7501, {f"roman_{k}": (0 if k == "carina" else 9) for k in roman.IMAGES})
        h = [(i * 0x9E3779B97F4A7C15) % 2 ** 64 for i in range(1, 7)]
        prev = gate.entry_for(a, h, "prev")
        self.assertFalse([r for r in gate.novelty(b, h, [prev]) if "matching frames" in r])   # same Earth opener: fine
        self.assertTrue([r for r in gate.novelty(b, h, [dict(prev, template="classic")]) if "matching frames" in r])


if __name__ == "__main__":
    unittest.main()
