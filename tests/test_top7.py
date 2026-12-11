"""Top 7 list (tracker test 'space-top7', pre-registered 783b3f0, built in the autopilot review 2026-12-03): a 61-64 s ranked
list of 7 real places, a promise title held from frame 0 to the end, #7 down to #1 (farthest last), one narrator line each."""
import collections
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import gate  # noqa: E402
from spacepipe import compose, facts, narrate, qc, render  # noqa: E402

NO_HISTORY = {"usage": {}, "edits": []}


def plan(seed, template=None):
    with mock.patch.object(compose, "history", return_value=NO_HISTORY):
        return compose.plan(seed, template)


def t_end(p):
    return p["T0"] + p["total_beats"] * p["P"]


class Top7(unittest.TestCase):
    def test_a_minute_or_more_of_seven_distinct_places_nearest_first(self):
        for seed in range(8):
            p = plan(seed, "top7")
            self.assertEqual(p["template"], "top7")
            self.assertTrue(61.0 <= t_end(p) <= 64.0, (seed, t_end(p)))
            self.assertEqual(len(p["shots"]), 7)
            self.assertEqual(sum(s["beats"] for s in p["shots"]), p["total_beats"])
            self.assertEqual(len({s["name"] for s in p["shots"]}), 7, seed)
            d = [compose.ly_value(s["dist_ly"]) for s in p["shots"]]
            self.assertEqual(d, sorted(d), seed)
            self.assertEqual(gate.text_lint(p), [], p["hook"])
            self.assertGreaterEqual(p["music"]["dur"], t_end(p) + 2)

    def test_every_top7_hook_lints_clean(self):
        for h in facts.TOP7_HOOKS:
            for tags in facts.TOP7_HASHTAGS:
                self.assertEqual(gate.text_lint(dict(hook=h, hashtags=tags)), [], h)

    def test_the_promise_title_is_held_from_frame_0_to_the_end(self):
        p = plan(4, "top7")
        title = [t for t in p["texts"] if t["text"] == p["held_title"]]
        self.assertEqual(len(title), 1)
        self.assertEqual((title[0]["k0"], title[0]["k1"]), (0, p["total_beats"]))
        self.assertIn(p["held_title"], facts.TOP7_TITLES)
        layers = render.text_layers(p)
        self.assertFalse(any(x["hook"] for x in layers))          # no separate burned-in hook over the held title
        self.assertTrue(any(x["text"] in p["held_title"] for x in layers))

    def test_numbers_count_down_from_7_to_1_and_show_true_distances(self):
        p = plan(9, "top7")
        labels = [t["text"] for t in p["texts"] if t["text"].startswith("#")]
        self.assertEqual(labels, [f"#{n}" for n in range(7, 0, -1)])
        shown = " ".join(t["text"] for t in p["texts"])
        for s in p["shots"]:
            self.assertIn(facts.ly_text(s["dist_ly"]), shown, s["asset"])
        # never a bare catalogue number as the big name: those go small, under the distance
        for t in p["texts"]:
            if t["font"] == "impact" and compose._CATALOG_NAME.fullmatch(t["text"]):
                self.fail(f"catalogue number as a headline: {t['text']}")

    def test_items_end_before_the_credit_card(self):
        p = plan(2, "top7")
        last_item = max(t["k1"] for t in p["texts"] if t["text"] != p["held_title"])
        self.assertLessEqual(last_item, p["total_beats"] - render.CARD_BEATS)

    def test_the_narrator_says_one_line_per_item_in_order(self):
        p = plan(5, "top7")
        cues = narrate.script(p)
        self.assertEqual(len(cues), 7)
        self.assertTrue(cues[0]["options"][0].startswith("Seven real places"))
        for c, n in zip(cues, range(7, 0, -1)):
            self.assertIn(f"umber {narrate._ONES[n]}", c["options"][-1])
        self.assertEqual([c["t0"] for c in cues], sorted(c["t0"] for c in cues))

    @mock.patch.object(compose, "SIZES_SHARE", 0)   # the sizes test (space-sizes) has its own tests
    @mock.patch.object(compose, "ROMAN_SHARE", 0)   # the Roman format has its own tests
    def test_about_a_third_of_posts_and_other_seeds_keep_their_plan(self):
        kinds = collections.Counter(plan(s)["template"] for s in range(5000, 5150))
        self.assertTrue(35 <= kinds["top7"] <= 65, kinds)
        self.assertTrue(35 <= kinds["flash"] <= 70, kinds)        # flash keeps its third
        with mock.patch.object(compose, "TOP7_SHARE", 0):
            before = {s: plan(s)["template"] for s in range(5000, 5040)}
        after = {s: plan(s)["template"] for s in range(5000, 5040)}
        self.assertTrue(all(after[s] == before[s] for s in after if after[s] != "top7"))

    def test_qc_allows_the_longer_length_only_for_top7(self):
        self.assertGreaterEqual(qc.max_seconds({"template": "top7"}), 64)
        self.assertEqual(qc.max_seconds({"template": "classic"}), 60)
        self.assertEqual(compose.FAMILY["top7"], "top7")

    def test_clean_screen_test_is_closed_full_text_is_the_default(self):
        self.assertEqual(compose.CLEAN_SHARE, 0)


if __name__ == "__main__":
    unittest.main()
