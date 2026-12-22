"""TikTok sounds: how one is chosen, and that a post carrying one goes out through Zernio with a silent file."""
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import numpy as np

import analytics
import ci_run
import tiktok_sounds as ts
import zernio
from spacepipe import compose, render

NOW = datetime(2026, 12, 22, 9, tzinfo=timezone.utc)
REF = {k: dict(mid=1.0, spread=0.1) for k in ts.FEATURES}


def sound(i, name="slow sky", far=0.0, countries=("GB",), seen=NOW, dur=60.0, **m):
    base = {k: 1.0 + 0.1 * far for k in ts.FEATURES}
    return dict(id=str(i), name=name, artist="someone", genres=[], url="http://x/" + str(i), countries=list(countries),
                seen=seen.isoformat(), m=dict(base, dur=dur, env=[0.3] * 40 + [1.0] * 80, P=0.5, T0=0.7, R=0.4, loud=-12.0, **m))


def chart_track(name="Slow Sky", secs=60, clip="1"):
    return {"id": "9" + clip, "name": name, "artist": "A", "genres": [], "clip": {"id": clip, "durationSec": secs, "previewUrl": "http://x"}}


class Labels(unittest.TestCase):
    def test_adverts_holidays_rude_titles_and_short_clips_are_out(self):
        self.assertTrue(ts.allowed(chart_track()))
        for bad in ("Happy Corporate Advertising", "Jingle Bells", "Cafe Jazz", "puta vida", "Kids Playtime"):
            self.assertFalse(ts.allowed(chart_track(bad)), bad)
        self.assertFalse(ts.allowed(chart_track(secs=12)))

    def test_one_country_failing_does_not_lose_the_rest(self):
        def get(cc):
            if cc == "GB":
                raise RuntimeError("down")
            return [chart_track()]
        got = ts.charts(get, ("GB", "IE", "US"), log=lambda *_: None)
        self.assertEqual(got["1"]["countries"], ["IE", "US"])


class Trending(unittest.TestCase):
    def test_home_chart_places_count_most_and_every_country_is_remembered_once(self):
        top_uk, low_uk, top_far = ts.trend({"GB": 1}), ts.trend({"GB": 90}), ts.trend({"VN": 1})
        self.assertGreater(top_uk, top_far)
        self.assertGreater(top_far, low_uk)
        self.assertEqual((ts.trend({}), ts.trend({c: 1 for c in ts.COUNTRIES})), (0.0, 1.0))
        got = ts.charts(lambda cc: [{**chart_track(), "rank": 7}, {**chart_track(), "rank": 9}], ("GB", "US"), log=lambda *_: None)
        self.assertEqual(got["1"]["ranks"], {"GB": 7, "US": 7})
        self.assertEqual(got["1"]["countries"], ["GB", "US"])

    def test_the_higher_charting_sound_wins_but_only_if_it_fits(self):
        plan = {"P": 0.5, "T0": 0.6, "total_beats": 40, "shots": [{"beats": 30}, {"beats": 10}], "hook": "", "texts": []}
        S = {"1": {**sound(1), "trend": 0.1}, "2": {**sound(2), "trend": 0.9}, "3": {**sound(3, far=5), "trend": 1.0}}
        with mock.patch.object(ts, "_read", return_value={}):
            self.assertEqual([s["id"] for _, s in ts.ranked(S, plan, REF, now=NOW)], ["2", "1"])


class Listening(unittest.TestCase):
    def clicks(self, per, first, secs=40):
        rng = np.random.default_rng(1)
        y = 0.002 * rng.standard_normal(int(secs * ts.SR)).astype(np.float32)
        hit = rng.standard_normal(600) * np.exp(-np.arange(600) / 120)
        for t in np.arange(first, secs - 0.1, per):
            i = int(t * ts.SR)
            y[i:i + 600] += hit.astype(np.float32)
        return y

    def test_the_beat_is_found_with_its_phase(self):
        for per, first in ((0.5, 0.2), (0.44, 0.3), (0.6, 0.05)):
            m = ts.describe(self.clicks(per, first))
            self.assertAlmostEqual(m["P"], per, delta=0.002)
            off = (m["T0"] - first) % per
            self.assertLess(min(off, per - off), 0.05, (per, m))
            self.assertGreater(m["R"], ts.STEADY)

    def test_a_drone_has_no_steady_beat_and_a_calmer_reading(self):
        t = np.arange(int(40 * ts.SR)) / ts.SR
        drone = (0.2 * np.sin(2 * np.pi * 110 * t) * (1 + 0.3 * np.sin(2 * np.pi * t / 17))).astype(np.float32)
        d, c = ts.describe(drone), ts.describe(self.clicks(0.5, 0.2))
        self.assertLess(d["R"], ts.STEADY)
        self.assertLess(d["bright"], c["bright"])


class Choice(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        for p in (mock.patch.object(ts, "BAD", Path(self.dir.name) / "bad.json"), mock.patch.object(ts, "fetch"),
                  mock.patch.object(ts.subprocess, "run")):
            p.start()
            self.addCleanup(p.stop)
        self.plan = compose.plan(5, "roman")

    def replan(self, track):
        with mock.patch("sound_sync.envelope", return_value=np.array([0.3] * 80 + [1.0] * 160)):
            return compose.plan(5, "roman", track)

    def pick(self, sounds, heard=("", "english"), **kw):
        kw.setdefault("listen", lambda path: heard)
        return ts.pick(self.plan, self.replan, sounds, self.dir.name, ref=REF, log=lambda *_: None, now=NOW, **kw)

    def test_the_closest_sound_wins_and_another_kind_of_music_never_does(self):
        got = self.pick({"1": sound(1, far=1.5), "2": sound(2, far=0.1)})
        self.assertEqual(got["music"]["sound_id"], "2")
        with self.assertRaises(ts.NoSound):
            self.pick({"1": sound(1, far=9)})

    def test_recent_stale_refused_and_short_sounds_are_skipped(self):
        ts.mark_bad(3, "refused")
        s = {"1": sound(1), "2": sound(2, seen=NOW - timedelta(days=5)), "3": sound(3), "4": sound(4, dur=20.0), "5": sound(5, far=1.0)}
        self.assertEqual(self.pick(s, skip=["1"])["music"]["sound_id"], "5")

    def test_rude_or_uncheckable_words_rule_a_sound_out_for_good(self):
        heard = iter([("oh shit yeah", "english"), ("", "")])
        got = self.pick({"1": sound(1), "2": sound(2, far=1.2)}, listen=lambda p: next(heard))
        self.assertEqual(got["music"]["sound_id"], "2")
        self.assertIn("1", json.loads(ts.BAD.read_text(encoding="utf-8")))
        self.assertTrue(ts.word_problem("uno dos tres cuatro cinco seis siete", "spanish"))
        self.assertIsNone(ts.word_problem("thank you for watching", "welsh"))      # what Whisper hears in instrumentals

    def test_no_word_check_means_no_sound(self):
        with mock.patch.dict("os.environ", {"GROQ_API_KEY": ""}), self.assertRaises(ts.NoSound):
            self.pick({"1": sound(1)}, listen=ts.words)

    def test_the_edit_keeps_its_story_and_follows_the_new_beat(self):
        got = self.pick({"1": dict(sound(1), m=dict(sound(1)["m"], P=0.6, T0=0.9))})
        self.assertEqual((got["P"], got["T0"]), (0.6, 0.9))
        self.assertEqual(got["hook"], self.plan["hook"])
        self.assertEqual(got["shots"][-1]["asset"], self.plan["shots"][-1]["asset"])
        self.assertIsNone(got["music_fx"])
        self.assertNotIn("Music:", render.caption_text(got))
        length, reveal = ts.timing(got)
        self.assertTrue(19.5 <= length <= 22.5, length)
        self.assertLess(reveal, length - 5)

    def test_every_beat_length_makes_a_valid_edit(self):
        for per in (0.41, 0.46, 0.52, 0.58, 0.62):
            for seed in range(4):
                tr = ts.as_track(dict(sound(1), m=dict(sound(1)["m"], P=per)), "x.audio")
                with mock.patch("sound_sync.envelope", return_value=np.ones(240)):
                    length, _ = ts.timing(compose.plan(seed, "roman", tr))
                self.assertTrue(19.5 <= length <= 22.5, (per, length))

    def test_mood_follows_the_words(self):
        self.assertGreater(ts.mood(dict(hook="We are so small", texts=[])), 0)
        self.assertLess(ts.mood(dict(hook="Hold on to the people you love", texts=[])), 0)

    def test_settings_use_milliseconds_and_mute_the_file(self):
        s = ts.settings(dict(sound_id="77", start=12.5), 21.04)
        self.assertEqual(s, {"musicSoundInfo": {"musicSoundId": "77", "musicSoundVolume": 100, "musicSoundStart": 12500,
                                                "musicSoundEnd": 33540}, "videoOriginalSoundVolume": 0})


class UnderTheNarrator(Choice):
    """Size ladders: the same choice, but instrumental, even, and under a voice that is uploaded on its own."""
    def setUp(self):
        super().setUp()
        self.plan = compose.plan(5, "sizes")

    def replan(self, track):
        with mock.patch("sound_sync.envelope", return_value=np.array([0.6] * 80 + [1.0] * 160)):
            return compose.plan(5, "sizes", track)

    def test_the_edit_keeps_its_story_and_follows_the_new_beat(self):
        got = self.pick({"1": dict(sound(1), m=dict(sound(1)["m"], P=0.6, T0=0.9))})
        self.assertEqual((got["P"], got["T0"]), (0.6, 0.9))
        self.assertEqual(got["shots"][0]["sizes"]["ladder"], self.plan["shots"][0]["sizes"]["ladder"])
        self.assertEqual(got["hook"], self.plan["hook"])
        length, reveal = ts.timing(got)
        self.assertAlmostEqual(reveal, got["shots"][0]["sizes"]["stages"][-1][1], delta=0.01)      # the last, biggest object
        self.assertTrue(28 <= length <= 32, length)

    def test_singing_is_skipped_but_stays_good_for_montages(self):
        heard = iter([("hold me close under the stars tonight", "english"), ("", "")])
        got = self.pick({"1": sound(1), "2": sound(2, far=1.2)}, listen=lambda p: next(heard))
        self.assertEqual(got["music"]["sound_id"], "2")
        self.assertFalse(ts.BAD.exists())

    def test_a_sound_that_swells_over_the_voice_is_skipped(self):
        loud = dict(sound(1), m=dict(sound(1)["m"], env=[0.1] * 119 + [1.0]))
        with mock.patch.object(ts, "part_level", side_effect=[(-12.0, 12.0), (-12.0, 2.0)]):
            self.assertEqual(self.pick({"1": loud, "2": sound(2, far=1.2)})["music"]["sound_id"], "2")

    def test_the_level_of_the_part_that_plays(self):
        m = dict(loud=-12.0, env=[0.5] * 40 + [1.0] * 40)
        quiet, loud = ts.part_level(m, 0, 20), ts.part_level(m, 20, 20)
        self.assertAlmostEqual(loud[0] - quiet[0], 6.0, delta=0.1)
        self.assertAlmostEqual(quiet[1], 0, delta=0.01)
        self.assertGreater(ts.part_level(m, 10, 20)[1], 1.5)

    def test_the_sound_plays_under_the_voice_and_the_voice_is_heard(self):
        plan = dict(self.plan, music=dict(sound_id="7", start=3.0), sound_db=-12.0,
                    narration=dict(file="n.wav", cues=[dict(t0=0.3, t1=2.0, text="Earth.")]))
        with mock.patch.object(ts, "voice_copy", return_value="v.mp4"), mock.patch.object(ts, "voice_db", return_value=-14.0):
            f, s = ts.upload_copy("video.mp4", plan, "out.mp4")
            self.assertAlmostEqual(ts.under_gain(plan), 10 ** (-12 / 20), delta=1e-6)
        self.assertEqual((f, s["videoOriginalSoundVolume"], s["musicSoundInfo"]["musicSoundVolume"]), ("v.mp4", 100, 25))
        with mock.patch.object(ts, "silent_copy", return_value="q.mp4"):           # the voice failed: the sound plays on its own
            f, s = ts.upload_copy("video.mp4", dict(plan, narration=dict(file=None, cues=[])), "out.mp4")
        self.assertEqual((f, s["videoOriginalSoundVolume"], s["musicSoundInfo"]["musicSoundVolume"]), ("q.mp4", 0, 100))

    def test_our_own_mix_is_steady_under_a_tiktok_sound_and_dips_under_our_own_music(self):
        p = dict(music=dict(start=3.0), narration=dict(cues=[dict(t0=1.0, t1=2.0, text="x")]))
        self.assertIn("clip(", render.narration_mix(p, 1, 2, 10.0))
        self.assertIn("volume='0.2500'", render.narration_mix(dict(p, sound_gain=0.25), 1, 2, 10.0))

    test_every_beat_length_makes_a_valid_edit = None      # montage lengths, covered above


class Posting(unittest.TestCase):
    def test_nothing_changes_until_the_account_is_connected(self):
        with mock.patch.object(zernio, "on", return_value=False):
            self.assertIsNone(ci_run.sounds_account({}))
        accounts = [{"platform": "tiktok", "username": "perc.cruncher", "_id": "other"}]
        with mock.patch.object(zernio, "on", return_value=True), mock.patch.object(zernio, "_tiktoks", return_value=accounts):
            self.assertIsNone(ci_run.sounds_account({}))
            accounts.append({"platform": "tiktok", "username": "mcfiddler.bob", "_id": "me"})
            self.assertEqual(ci_run.sounds_account({}), "me")
            with mock.patch.dict("os.environ", {"TIKTOK_SOUNDS": "0"}):
                self.assertIsNone(ci_run.sounds_account({}))

    def test_two_failures_in_three_switch_sounds_off(self):
        posted = {str(i): dict(via="zernio", due=f"2026-12-2{i}T12:00:00Z", status=s) for i, s in enumerate(("sent", "error", "error"))}
        with mock.patch.object(zernio, "on", return_value=True), mock.patch.object(zernio, "target_account", return_value="me"):
            self.assertIsNone(ci_run.sounds_account(posted))
            posted["2"]["status"] = "sent"
            self.assertEqual(ci_run.sounds_account(posted), "me")

    def test_only_montages_and_size_ladders_get_a_sound(self):
        with mock.patch.object(ts, "refresh", return_value={}), mock.patch.object(ts, "pick", side_effect=ts.NoSound("none")) as pick:
            choose = ci_run.sound_chooser("me", [])
            other = dict(template="top7")
            self.assertIs(choose(other, None), other)
            pick.assert_not_called()
            for plan in (dict(template="roman"), dict(template="sizes")):
                self.assertIs(choose(plan, None), plan)       # no fitting sound: the bot's own music
            self.assertEqual(pick.call_count, 2)

    def test_trouble_with_sounds_never_stops_the_run(self):
        with mock.patch.object(ts, "refresh", side_effect=RuntimeError("charts down")):
            self.assertIsNone(ci_run.sound_chooser("me", []))
        with mock.patch.object(ts, "refresh", return_value={}), mock.patch.object(ts, "pick", side_effect=KeyError("m")):
            roman = dict(template="roman")
            self.assertIs(ci_run.sound_chooser("me", [])(roman, None), roman)

    def test_a_failed_upload_never_shows_its_signed_link(self):
        pre = dict(uploadUrl="https://store.example/v?signature=SECRET", publicUrl="https://p")
        err = zernio.requests.ConnectionError("Max retries: https://store.example/v?signature=SECRET")
        with mock.patch.object(zernio, "call", return_value=pre), mock.patch.object(zernio.requests, "put", side_effect=err):
            with self.assertRaises(zernio.ZernioError) as got:
                zernio.upload(__file__)
        self.assertEqual(str(got.exception), "upload: ConnectionError")

    def test_a_zernio_outage_still_counts_its_queue(self):
        posted = {"a": dict(post="z1", via="zernio", status="scheduled", due="2026-12-22T17:00:00Z"),
                  "b": dict(post="z0", via="zernio", status="sent", due="2026-12-22T17:00:00Z"),
                  "c": dict(post="b1", status="scheduled", due="2026-12-22T18:00:00Z")}
        with mock.patch.object(zernio, "pending_posts", side_effect=zernio.ZernioError("down")):
            self.assertEqual([p["id"] for p in ci_run.zernio_pending(posted, "me", NOW)], ["z1"])
        self.assertEqual([p["id"] for p in ci_run.zernio_pending(posted, None, NOW)], ["z1"])

    def test_titles_with_the_wrong_mood_are_never_ranked(self):
        plan = compose.plan(5, "roman")
        names = ("Suspense, horror, piano", "Epic War", "Breaking News", "Psalm 25 - Instrumental", "slow sky")
        got = ts.ranked({str(i): sound(i, n) for i, n in enumerate(names)}, plan, REF, now=NOW)
        self.assertEqual([s["name"] for _, s in got], ["slow sky"])

    def test_only_this_accounts_posts_count(self):
        posts = [{"_id": "a", "status": "scheduled", "scheduledFor": "2026-12-22T17:00:00Z", "platforms": [{"accountId": {"_id": "me"}}]},
                 {"_id": "b", "status": "scheduled", "scheduledFor": "2026-12-22T18:00:00Z", "platforms": [{"accountId": "giftok"}]},
                 {"_id": "c", "status": "published", "scheduledFor": "2026-12-22T08:00:00Z", "platforms": [{"accountId": "me"}]}]
        with mock.patch.object(zernio, "call", return_value={"posts": posts}):
            self.assertEqual([p["id"] for p in zernio.pending_posts("me", NOW)], ["a"])

    def test_the_post_carries_the_sound_and_the_account(self):
        sent = {}
        def call(method, path, **kw):
            sent.update(kw["json"])
            return {"post": {"_id": "p1"}}
        with mock.patch.object(zernio, "upload", return_value="http://v"), mock.patch.object(zernio, "call", side_effect=call):
            got = zernio.schedule("me", "x.mp4", "cap", NOW, ts.settings(dict(sound_id="77", start=0), 21))
        self.assertEqual(got, {"id": "p1"})
        self.assertEqual(sent["tiktokSettings"]["musicSoundInfo"]["musicSoundId"], "77")
        self.assertEqual(sent["platforms"][0]["accountId"], "me")
        self.assertEqual(sent["scheduledFor"], "2026-12-22T09:00:00Z")

    def test_a_refused_sound_is_reported_once_and_never_used_again(self):
        posted = {"e1": dict(post="z1", via="zernio", sound="77", due="2026-12-21T12:00:00Z", status="scheduled"),
                  "e2": dict(post="b1", due="2026-12-21T17:00:00Z", status="scheduled")}
        z = {"z1": dict(status="error", error=dict(message="music not available"))}
        b = {"b1": dict(status="sent", sentAt="2026-12-21T17:01:00Z", externalLink="http://t")}
        events = []
        with mock.patch.object(zernio, "post_statuses", return_value=z), mock.patch.object(ci_run.publish, "post_statuses", return_value=b), \
                mock.patch.object(ts, "mark_bad") as bad:
            self.assertTrue(ci_run.reconcile(posted, NOW, emit=lambda *a, **k: events.append(a)))
        bad.assert_called_once()
        self.assertEqual((posted["e1"]["status"], posted["e2"]["status"]), ("error", "sent"))
        self.assertEqual(sorted(e[0] for e in events), ["post_failed", "posted"])

    def test_a_zernio_outage_does_not_hide_buffers_answers(self):
        due = [("e1", dict(post="z1", via="zernio")), ("e2", dict(post="b1"))]
        with mock.patch.object(zernio, "post_statuses", side_effect=zernio.ZernioError("down")), \
                mock.patch.object(ci_run.publish, "post_statuses", return_value={"b1": {"status": "sent"}}):
            self.assertEqual(ci_run.statuses(due), {"b1": {"status": "sent"}})

    def test_views_are_split_by_sound(self):
        sent = [dict(id="z1", sentAt="2026-12-18T12:00:00+00:00", metrics=dict(views=900))]
        got = analytics.rows(sent, {"e1": dict(post="z1")}, [dict(id="e1", template="roman", sound="77")], NOW)
        self.assertEqual((got[0]["tiktok_sound"], got[0]["views"]), ("77", 900))

    def test_the_uploaded_file_is_silent(self):
        from tests.test_gate import make_video
        import gate
        folder = make_video("moving", name="snd", dur=3) if "dur" in make_video.__code__.co_varnames else make_video("moving", name="snd")
        out = ts.silent_copy(folder / "video.mp4", folder / "quiet.mp4")
        y = ts.decode(out)
        self.assertGreater(len(y), 0)
        self.assertLess(float(np.abs(y).max()), 1e-4)
        self.assertAlmostEqual(gate._duration(out), gate._duration(folder / "video.mp4"), delta=0.2)


if __name__ == "__main__":
    unittest.main()
