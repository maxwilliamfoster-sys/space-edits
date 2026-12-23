# Space Edits experiments (pre-registered)

One main test at a time. Write the test here before it starts; judge it only by its own rule.

## Done: space-clean (clean screen, 2026-11-19; judged: no difference, see TRACKER)
- Variable: CLEAN_SHARE=0.5 in spacepipe/compose.py. Clean edits drop the top hook and the small lines.
- Control: full-text edits. Primary metric: views at 72 h (support: average watch seconds).
- Min 10 videos per arm past 72 h, max 30. Arm = gate_log/analytics `clean`.
- 2026-11-28 check: 8 clean and 7 full-text videos past 72 h. Not judged yet.

## Stopped, not judged: space-top7, a 61-second ranked list (registered 2026-11-28)
- 2026-12-13: stopped early, not judged. Max switched every upload to the Roman montage on 11 Dec, so the
  top7 arm ended with only 3 videos past 72 h (589, 568, 630 views; median 589 vs 652 for the 14-day mix).
  Too few to call either way.
- Why: views have sat at 555-890 (median ~700) for 4 weeks with 4 tests in a row and no winner (stage 3).
  Viewers watch about 3 s of 10-30 s edits. Competitor evidence (2026-11-28):
  - @astronomy_hq: its best recent post (394K views, 17 Oct 2026, account median ~14.5K) is a 61 s numbered
    list. A title stating the promise stays on screen the whole video, and each item has a numbered label
    with a known name ("1. The Big Bang", "5. Whirlpool Galaxy M51"), ~8 s per item.
  - @astroospace (7.2M followers): its biggest space edits are exactly 1:00 long (95.2M, 9.3M, 4.4M views).
  - TikTok's Creator Rewards only pays on videos of 1 minute or more, and every edit we make is shorter.
- Variable: format. About a third of new posts are "top7" (replacing the same share of other formats):
  - 61-63 s, 7 named objects from the existing library (TARGET_NAMES first, then single catalogue names,
    said in plain English: "a galaxy 30 million light-years away", never a bare "NGC 1309").
  - A promise title held on screen from 0 s to the end, e.g. "7 REAL PLACES THAT LOOK FAKE",
    "7 THINGS FARTHER AWAY THAN YOU THINK", ranked so #1 is the biggest or farthest.
  - A numbered label per item (#7 down to #1) and the narrator says one line per item.
  - Open on the subject already moving (never on near-black sky); no closing card before the credits.
  - Keeps everything proven or locked: narrator on (Max's call), credits, wrapped lines, 3 posts a day.
- Control: all other formats in the same weeks. Primary metric: views at 72 h. Support: average watch
  seconds, shares, follows if Buffer gives them.
- Min 10 top7 videos past 72 h, max 30 (about 2-3 weeks at a third of 3 a day).
- Win rule: top7 median views at least 20% above the other formats' median over the same dates.
  Otherwise it goes under "Didn't work here".
- Starts only after space-clean is judged (never during it: the clean arms depend on the text layout).
- Not copied: no rival footage, sounds, titles or lists. Only the structure (promise title, numbered items,
  ~60 s) is borrowed. Footage stays NASA/ESA with credits.

## Queued after that
- Mission edits (rockets, astronauts, Moon landings) from NASA public-domain footage on a third of posts
  (@nsn.astro, @astro_asteria). Needs a footage source checked as free to use first.

## Running: space-roman (Roman telescope format, since 2026-12-11, 0dfb3cc; judged from 2026-12-14)
- What: deep zooms through the 6 first-light images of NASA's Roman Space Telescope (released 2026-12-07),
  music only, 16 CC BY Kevin MacLeod tracks re-processed slowed + reverb (music/ethereal). Max's call, 2026-12-11.
- Share: was 0.7 then 0.34; Max made it 1.0 (every upload) on 2026-12-11 (211e59d). Sizes stays off (SIZES_SHARE 0).
- Read: template 'roman' in 'Which video format wins' (median views at 72 h vs the other formats); it also changes the
  narrator share (roman edits have no narrator), so read the narrator question with roman edits left out.
- 2026-12-13 re-registration (every upload is Roman now, so there is no same-dates control):
  before/after. Arm = Roman posts sent from 2026-12-14 (after 6596cc7 unstuck the reveal picker and f9eb1d0
  fixed the small closer, so the arm is uniform). Baseline = the pre-Roman 14-day median, 652 views (n=42,
  range 347-762). Metric: views at 72 h+. Min 10 Roman videos past 72 h, max 30.
- Win rule: Roman median at least 20% above 652 (so 783+). Under 652 = didn't work; in between = no difference.
  Whatever the result, the format stays Max's call: the review only reports it.
- 2026-12-23 (autopilot): not judged yet. Since the 15-17 Dec TikTok dip is left out, only 6 Roman posts from
  18 Dec are past 72 h (median ~730 vs 652; needs 10). Confounds since then: the opener changed on 21 Dec
  (8f1e5c0), size ladders took about 1 post in 4 from 21 Dec (d237759, so "Sizes stays off" above is out of
  date), and TikTok sounds replaced our music on most Roman posts from 22 Dec (c622cdb). Judge it at the
  next review on posts from 18 Dec with the 21-22 Dec changes marked.

## Queued first: space-skyview, "the sky from Earth" (autopilot review 2026-12-23; stage 4 rethink)
- Why: stuck at stage 4 (6 weeks without a new high, 6 tests in a row with no winner, likes median 0).
  Every test so far changed how we show a telescope picture. This one changes the promise: what YOU would
  see from the ground. Fresh breakout @space.landingg (470K followers, active daily) posts 62 s videos of
  a real night scene from the ground with a space event growing in the sky ("If the Milky Way's black hole
  turned into a quasar" 65K; "April 13, 2029: Asteroid Apophis flies past Earth" 176K), with small
  dated captions and ambient sound, no voice.
- What (our own build, nothing of theirs): a real ground-level night-sky time-lapse from ESO's public
  video archive (CC BY 4.0, credit on screen; no identifiable people, no ESO logo), with a real object
  drawn into the sky at its true apparent size or brightness: Apophis on 13 Apr 2029, Andromeda as big as
  it really is, Saturn at the Moon's distance, Betelgeuse going supernova. Facts from NASA/JPL/ESA only;
  "what if" ones say so on screen. Kept from what we have: named real targets, sizes and distances, the
  TikTok sound route. Length about 30-62 s (1 min+ reaches TikTok's payout length).
- Variable: format. About 1 post in 3 is skyview, the rest the current default. Seeded arm, logged.
- Metric: views at 72 h (average watch and likes as support). Min 10 per arm, max 30. Win: skyview
  median 20% above the other formats posted on the same dates.
- Starts only after space-roman and space-sizes are judged, so no third format joins two open ones.
  Build on a side branch with a never-posted sample render and a kit check first.

## Queued after space-skyview: space-60fps (autopilot review 2026-12-13)
- Why: the fastest-growing space account found today, @astromaroo (1.1M followers, +561K in weeks), posts
  ultra-smooth "120/360 FPS" space edits of 7-19 s; its "360 FPS" posts got 101.9M and 141.7M views.
  Our renders are 30 fps.
- Variable: frame rate. Half of Roman edits render at 60 fps (FPS in render.py/roman.py) with a
  smoothness tag in the caption; the other half stay 30 fps. Arm decided by seed, logged in gate_log.
- First check after one 60 fps post: `yt-dlp -F` the posted video to confirm TikTok kept 60 fps. If it
  re-encodes to 30, cancel the test (nothing to measure).
- Metric: views at 72 h. Min 10 per arm, max 30. Win: 60 fps median +20% over the 30 fps median.
- Not copied: no rival footage, music or captions; only the frame-rate idea is borrowed.

## Backlog (after that)
- Two-beat contrast premise hook ("X WITH ... :" then "X WITH ... :"), seen on @_astroouniverse_ (167K).
- Extreme-object subjects (black holes, pulsars) from NASA public footage, seen on @_astroouniverse_ (3.5M).
