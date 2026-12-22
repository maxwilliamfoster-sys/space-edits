"""Plan one edit: pick template, assets (rotating by usage), windows, music, text. Returns a plain dict (JSON-serialisable)."""
import functools
import json
import os
import random
import re
import statistics
import textwrap
from datetime import date, datetime, timezone

from . import facts, music
from .lib import LIB, history, load_assets

# (slot, beats). Totals must be 60 beats. Slots only ever get bigger (SCALE_RANK): the caption promises "zoom out", so no
# Jupiter after the Sun and no other galaxy before our own. mw -> galaxy_zoom stay adjacent (one all-sky zoom serves both).
# 2026-11-02: viewers average 4-8 s, and the zoom-outs spent those seconds on near-still Earth (up to 10 beats, two shots), so
# Earth is now one 4-beat shot. The closing deep field is capped at about 10 s for the same reason.
TEMPLATES = {
    "classic": [("earth", 4), ("planet", 4), ("sun", 6), ("nebula", 6), ("mw", 8), ("galaxy_zoom", 10), ("deep", 22)],
    "tour":    [("earth", 4), ("planet", 6), ("nebula", 6), ("nebula", 6), ("mw", 8), ("galaxy_zoom", 10), ("deep", 20)],
    "deep":    [("earth", 4), ("sun", 6), ("nebula", 8), ("mw", 6), ("galaxy_zoom", 10), ("galaxy", 6), ("deep", 20)],
    "nebulae": [("earth", 4), ("nebula", 8), ("nebula", 6), ("mw", 6), ("galaxy_zoom", 10), ("galaxy", 6), ("deep", 20)],
}
SCALE_RANK = {"earth": 0, "planet": 1, "sun": 2, "nebula": 3, "mw": 4, "galaxy_zoom": 5, "galaxy": 5, "deep": 6}
IN_OUR_GALAXY_LY = 1e5      # a "nebula" slot comes before the Milky Way, so its clip must be inside it (MW is ~100,000 ly across)
OTHER_GALAXY_LY = 1e6       # the zoom after "OUR GALAXY" and the galaxy slots must end outside it (nearest big galaxies: ~2.5M ly)
DARK_Y = 8                  # probe frame mean luma (gate thumbnail scale) under this counts as dark; the gate's line is 6
MAX_DARK_FRAMES = 1         # of the 6 probe frames (library/luma_probe.json); more = the gate would likely call it near-black
SLOT_TIERS = {"earth": ["earth"], "sun": ["sun"], "planet": ["planet"], "nebula": ["nebula"], "galaxy": ["galaxy"],
              "mw": ["galaxy", "nebula"], "galaxy_zoom": ["galaxy", "nebula"], "deep": ["deep"]}
# eyeballed planet clips (id -> how to frame): box = planet on black background fitted full-width; src_in = allowed start range (s)
PLANET_CFG = {"weic2332a": dict(mode="box", rng=(21, 25)), "weic2214b": dict(mode="box", rng=(17, 25)), "heic2312b": dict(mode="box", rng=(0, 24)),
              "weic2606a": dict(mode="box", rng=(0, 10)), "heic1914b": dict(mode="crop", rng=(0, 25))}
CLOSER_BEATS = 8   # the last N beats carry the closing line and the credit card
# Formats beyond the zoom-out (Max, 2026-10-28: "every post says the same things with the same pictures"). Each is its own
# story, text pool, colour grade and transition, built from clips with a distance on their ESA page. FAMILY groups the four
# zoom-out templates, and gate.novelty never lets two edits in a row share a family.
FORMATS = {
    "timemachine": [10, 10, 10, 12, 18],    # 5 clips, nearest first: "N YEARS AGO" + what Earth was like then
    "guess":       [14, 14, 14, 18],        # 4 clips: "HOW FAR AWAY?" then the distance halfway through the shot
    "countdown":   [10, 10, 10, 10, 20],    # #5..#1 ranked by distance, farthest last
    "drift":       [20, 20, 20],            # 3 long calm shots, almost no text
}
# Named-target cut (2026-11-03 research: Cosmic Zoom opens on a named destination, typical video about 62,000 views). One clip,
# about 18 s. TARGET_SHARE 0 until the 2 Nov results are read on 9 Nov; then 0.5. At 0 it takes no draw, so seeds don't change.
# 2026-11-09: live at 0.5 on the owner's yes (review 2026-11-09). Set TARGET_SHARE=0 to stop it.
TARGET_SHARE = float(os.environ.get("TARGET_SHARE", "0.5"))
TARGET_SECONDS = 18
# Flash cut (2026-11-12): every post lands at 709-748 views and viewers stay about 4.5 s, so most of each 18-30 s edit goes
# unwatched and no post wins the next round of viewers. A flash is the named-target cut at 10 s with no closing line, ending
# in a dissolve back to its own first frame, so TikTok's replay looks seamless and replays add watch time. A third of posts
# (own rng, so other seeds keep their plans). The tracker's format test compares it with the others. FLASH_SHARE=0 stops it.
FLASH_SHARE = float(os.environ.get("FLASH_SHARE", "0.34"))
FLASH_SECONDS = 10
# Narrator (spacepipe/narrate.py). Started 2026-11-18 as a 50/50 test; the same day Max listened to the samples and chose it
# for every upload, so the default is 1 (every edit, drift included). The draw uses its own rng, so a seed keeps its shots,
# text and music whatever the share. NARRATION_SHARE=0.5 brings the test back, 0 turns the narrator off.
NARRATION_SHARE = float(os.environ.get("NARRATION_SHARE", "1"))
# Clean-screen A/B (autopilot review 2026-11-18, tracker test 'space-clean'): a 'clean' edit drops the top hook and the small
# sub-lines (render.text_layers) and keeps the big name/distance words and credits; the narrator says the rest. Own rng, so
# a seed keeps its plan. When decided: 1 = every edit clean, 0 = off.
# 2026-12-03 (autopilot review): decided, no clear winner (clean 652 vs full text 663 median views, n=16/15 past 72 h), so
# the full text (the control) is the default again. CLEAN_SHARE=0.5 brings the test back.
CLEAN_SHARE = float(os.environ.get("CLEAN_SHARE", "0"))
# Top 7 list (tracker test 'space-top7', pre-registered in EXPERIMENTS.md, built 2026-12-03): a 61-64 s ranked list of 7 real
# places with a promise title held from frame 0, #7 to #1 (farthest last), one narrator line each. TikTok's Creator Rewards
# only pays on videos of a minute or more, and every other edit is shorter. Drawn after flash with its own rng: 0.5 of the
# non-flash seeds = about a third of all posts, so flash keeps its third and other seeds keep their plans. 0 stops it.
TOP7_SHARE = float(os.environ.get("TOP7_SHARE", "0.5"))
# Sizes (2026-12-06, report 'Breaking the flat view ceiling', tracker test 'space-sizes'): an original rendered size ladder
# (spacepipe/sizes.py) that starts on something everyone knows (a football pitch, London, Earth) and climbs. Drawn first, with
# its own rng; the gate refuses two edits of one family in a row, so 0.9 gives close to every other post. Adopt if average
# watch reaches 5 s (vs 3.4 s) and 2 of 14 pass 2,100 views. SIZES_SHARE=0 stops it.
# On for some posts since 2026-12-21 (Max said yes to the sample); the rest stay Roman montages. 0.25 comes
# out as about 1 post in 4, never two in a row (simulated through the gate: tests/test_sizes.py Mix).
SIZES_SHARE = float(os.environ.get("SIZES_SHARE", "0.25"))
SIZES_SECONDS = 30
# Roman (2026-12-11, Max: "modernise the account with the new telescope's pictures, audio like the sublime space edits"):
# slow deep zooms rendered from the Nancy Grace Roman Space Telescope's first images (released 2026-12-07, spacepipe/roman.py),
# music only, over a slowed + reverb edit (spacepipe/ethereal.py). Drawn first with its own rng. Since the montage (Earth, then
# out) every post is one (the gate lets two follow each other when the hero image differs). ROMAN_SHARE=0 brings back the
# old formats; a number between 0 and 1 mixes them.
ROMAN_SECONDS = 21   # the montage: references ran 13-17 s, but QC wants 20 s+ (short edits still get watched to the end)
ROMAN_SHARE = None   # a number here (tests) or in the ROMAN_SHARE env var overrides the dates


def roman_share(today=None):
    if ROMAN_SHARE is not None:
        return ROMAN_SHARE
    if os.environ.get("ROMAN_SHARE"):
        return float(os.environ["ROMAN_SHARE"])
    # Max, 2026-12-11, after the montage sample: "i want this style to be mass produced for this account" - every upload
    return 1.0


# Nebulae were the weakest auto zoom (report, 6 Dec): left out of the random pick, still there for --template nebulae.
AUTO_ZOOM = [t for t in TEMPLATES if t != "nebulae"]
TOP7_SECONDS = 62.5
TOP7_N = 7
TARGET_NAMES = {   # the name people know, where the clip's own ESA page gives it
    **dict.fromkeys(["weic2427a", "weic2427b", "weic2427c"], "THE SOMBRERO GALAXY"),
    **dict.fromkeys(["weic2608c"], "THE WHIRLPOOL GALAXY"),
    **dict.fromkeys(["weic2517a", "weic2517c"], "THE BUTTERFLY NEBULA"),
    **dict.fromkeys(["weic2216c", "weic2216d", "weic2218a"], "THE PILLARS OF CREATION"),
    **dict.fromkeys(["weic2411b", "weic2411d"], "THE HORSEHEAD NEBULA"),
    **dict.fromkeys(["potm2506b", "potm2506c", "weic2410a"], "THE CIGAR GALAXY"),
    **dict.fromkeys(["potm2410a", "potm2410b", "potm2410c"], "THE PHANTOM GALAXY"),
    **dict.fromkeys(["potm2607a", "potm2607b"], "THE TREASURE CHEST NEBULA"),
    **dict.fromkeys(["weic2205b", "weic2205c"], "THE COSMIC CLIFFS"),
    **dict.fromkeys(["potm2303a", "potm2303b"], "THE COSMIC SEAHORSE"),
}
_CATALOG_NAME = re.compile(r"\b(NGC \d+|Messier \d+|M\d{1,3}|Arp \d+|Abell \w+|MACS ?\w+|Terzan \d+|Westerlund \d+|Pismis \d+|Lynds \d+)\b")
FAMILY = {**{t: "zoom" for t in TEMPLATES}, **{f: f for f in FORMATS}, "target": "target", "flash": "flash", "top7": "top7", "sizes": "sizes", "roman": "roman"}
FAMILIES = ["zoom", *FORMATS]
STYLE = {   # grade (render_shot) and the cut between shots (xfade); "zoom" keeps render.GRADE
    "zoom":        dict(grade=None, tin=["fade", 0.25]),
    "timemachine": dict(grade="eq=contrast=1.08:saturation=0.8:gamma=0.95,colorbalance=rs=0.06:gs=0.02:bs=-0.06,vignette=PI/5",
                        tin=["dissolve", 0.5]),
    "guess":       dict(grade="eq=contrast=1.08:saturation=1.2:gamma=0.97,vignette=PI/6", tin=["slideleft", 0.3]),
    "countdown":   dict(grade="eq=contrast=1.12:saturation=1.15:gamma=0.96,vignette=PI/5", tin=["circleopen", 0.35]),
    "drift":       dict(grade="eq=contrast=1.03:saturation=1.05:gamma=1.0,vignette=PI/4", tin=["dissolve", 1.2]),
}
GOLD = "0xFFD45A"


def ly_value(d):
    """'650' -> 650, '5,500' -> 5500, '30 million' -> 3e7, '6.3 billion' -> 6.3e9; None/unparseable -> None."""
    if not d:
        return None
    m = re.match(r"\s*([\d.,]+)\s*(million|billion)?", str(d), re.I)
    if not m:
        return None
    try:
        v = float(m.group(1).replace(",", ""))
    except ValueError:
        return None
    return v * {"million": 1e6, "billion": 1e9}.get((m.group(2) or "").lower(), 1)


def bright_enough(a):
    """False if the clip's luma probe says the upload gate would likely reject it as near-black. Unprobed clips pass."""
    ys = a.get("luma")
    return not ys or sum(y < DARK_Y for y in ys) <= MAX_DARK_FRAMES


def scale_ok(slot, a):
    """The on-screen distance must fit the slot's place in the zoom-out."""
    d = ly_value(a.get("dist_ly"))
    if slot == "nebula":
        return d is None or d < IN_OUR_GALAXY_LY
    if slot in ("mw", "galaxy_zoom"):   # the all-sky zoom's target is captioned after "OUR GALAXY"
        return (a["tier"] == "galaxy" and d is None) or (d is not None and d >= OTHER_GALAXY_LY)
    if slot == "galaxy":
        return d is None or d >= OTHER_GALAXY_LY
    return True


def pick_asset(slot, assets, used_ids, usage, rng):
    pool = [a for a in assets if a["tier"] in SLOT_TIERS[slot] and a["id"] not in used_ids and not a.get("unvetted")
            and bright_enough(a) and scale_ok(slot, a)]
    if slot in ("mw", "galaxy_zoom"):
        # one all-sky zoom serves both slots, so it must end on something we can caption truthfully
        pool = [a for a in pool if a.get("kind") == "zoom" and a.get("allsky") and (a["tier"] == "galaxy" or a.get("dist_ly"))]
    elif slot in ("nebula", "galaxy"):
        pool = [a for a in pool if a.get("kind") in ("pan", "transition")]
    elif slot == "deep":
        pool = [a for a in pool if a.get("kind") in ("pan", "zoom", "transition")]
    elif slot == "planet":
        pool = [a for a in pool if a["id"] in PLANET_CFG]
    if not pool:
        return None
    w = [1.0 / (1 + usage.get(a["id"], 0)) ** 2 for a in pool]
    return rng.choices(pool, weights=w)[0]


@functools.lru_cache(maxsize=None)
def _scan(path):
    with open(path) as f:
        return json.load(f)


def reel_window(a, need, rng):
    """Start time in a long NASA reel: avoids scene cuts/dissolves, dark seconds and manually skipped ranges."""
    dur = a["dur"]
    bad = [tuple(x) for x in a.get("skip", [])]
    ok = lambda s: True
    if a.get("scan"):
        sc = _scan(a["scan"])
        st = sc["stats"]
        ds = [x.get("d", 0) for x in st]
        for i, x in enumerate(st):
            med = statistics.median(ds[max(0, i - 15):i + 15] or [0])
            if x.get("d", 0) > max(25, 2.4 * med):
                bad.append((x["t"] - 2.0, x["t"] + 2.0))
        bad += [(c - 1.5, c + 1.5) for c in sc["cuts"]]
        ys = {int(x["t"]): x.get("y", 100) for x in st}
        thr = 40 if a["tier"] == "earth" else 12
        ok = lambda s: min(ys.get(int(s) + k, 100) for k in range(0, int(need) + 1)) >= thr and statistics.mean(ys.get(int(s) + k, 100) for k in range(0, int(need) + 1)) >= (55 if a["tier"] == "earth" else 12)
    cands = [s for s in range(6, int(dur - need - 3), 2) if not any(b0 < s + need and b1 > s for b0, b1 in bad) and ok(s)]
    if not cands:   # loosen scan/luma limits but still honour the manual skip ranges
        manual = [tuple(x) for x in a.get("skip", [])]
        cands = [s for s in range(6, max(7, int(dur - need - 3)), 2) if not any(b0 < s + need and b1 > s for b0, b1 in manual)]
        cands = cands or list(range(6, max(7, int(dur - need - 3)), 2))
    return rng.choice(cands)


def _track(rng, track, ethereal=False):
    tracks = music.usable(music.pool(), ethereal=ethereal)
    pick = rng.choice(tracks)   # always drawn so a seed gives the same shots with or without --track
    if isinstance(track, dict):  # a TikTok sound chosen for this edit (tiktok_sounds.pick): the cuts follow its beat
        return track
    # an explicit --track may come from the other pool (a Roman edit with a normal track, say)
    tr = next((t for t in tracks + music.usable(music.pool(), ethereal=not ethereal) if t["title"].lower() == track.lower()), None) if track else pick
    if tr is None:
        raise ValueError(f"unknown or unusable track {track!r}; usable: {[t['title'] for t in tracks]}")
    return tr


def plan(seed, template=None, track=None):
    p = _plan(seed, template, track)
    # a Roman edit is music only (Max, 2026-12-11); the draw still happens so other seeds keep their plans
    p["narrate"] = random.Random(f"{seed}/narrate").random() < NARRATION_SHARE and p["template"] != "roman"
    p["clean"] = random.Random(f"{seed}/clean").random() < CLEAN_SHARE
    return p


def _plan(seed, template=None, track=None):
    rng = random.Random(seed)
    assets = load_assets()
    usage = history()["usage"]
    if template:
        tname = template
    elif SIZES_SHARE and random.Random(f"{seed}/sizes").random() < SIZES_SHARE:
        tname = "sizes"
    elif random.Random(f"{seed}/roman").random() < roman_share():
        tname = "roman"
    elif FLASH_SHARE and random.Random(f"{seed}/flash").random() < FLASH_SHARE:
        tname = "flash"
    elif TOP7_SHARE and random.Random(f"{seed}/top7").random() < TOP7_SHARE:
        tname = "top7"
    elif TARGET_SHARE and rng.random() < TARGET_SHARE:
        tname = "target"
    else:
        fam = rng.choice(FAMILIES)
        tname = rng.choice(AUTO_ZOOM) if fam == "zoom" else fam
    if tname == "roman":
        return plan_roman(seed, track, rng, usage)
    if tname == "sizes":
        return plan_sizes(seed, track, rng)
    if tname == "target":
        return plan_target(seed, track, rng, assets, usage)
    if tname == "flash":
        return plan_target(seed, track, rng, assets, usage, seconds=FLASH_SECONDS, flash=True)
    if tname == "top7":
        return plan_top7(seed, track, rng, assets, usage)
    if tname in FORMATS:
        return plan_format(seed, tname, track, rng, assets, usage)
    slots = TEMPLATES[tname]
    assert sum(b for _, b in slots) == 60, tname
    tr = _track(rng, track)
    P, T0 = tr["P"], tr["T0"]
    shots, used, zoom_asset = [], set(), None
    for si, (slot, beats) in enumerate(slots):
        L = beats * P + 0.6 + (T0 if si == 0 else 0.0)   # shot 0 also covers the intro before the first beat
        a = zoom_asset if (slot == "galaxy_zoom" and zoom_asset is not None) else pick_asset(slot, assets, used, usage, rng)
        if a is None:
            raise RuntimeError(f"no asset for slot {slot}")
        if a["src"] != "nasa":
            used.add(a["id"])
        s = dict(slot=slot, asset=a["id"], beats=beats, tier=a["tier"], title=a["title"], credit=a["credit"], src=a["src"], path=a["path"],
                 url=a.get("url"), kind=a.get("kind"), len=round(L, 3), speed=1.0, mode="crop", z=[1.0, 1.06], fx=0.5, dur=a["dur"],
                 dist_ly=a.get("dist_ly"))
        if a["src"] == "nasa":
            for _ in range(8):   # long reels may repeat within an edit, but never overlapping windows
                s["src_in"] = reel_window(a, L, rng)
                if all(o["asset"] != a["id"] or abs(o["src_in"] - s["src_in"]) > L + 1 for o in shots):
                    break
            else:
                raise RuntimeError(f"no free window in {a['id']} for slot {slot}")
            if slot == "earth" and rng.random() < 0.5:
                s["z"] = [1.0, 1.1]
        elif slot == "mw":
            s.update(speed=3.0, src_in=0.0, fx="auto@3", z=[1.0, 1.0])
            zoom_asset = a
        elif slot == "galaxy_zoom":
            s.update(src_in=round(0.4 * a["dur"], 2), speed=round(max(1.0, (0.4 * a["dur"]) / L), 2), fx=0.5, z=[1.0, 1.0])
        elif slot == "planet":
            cfg = PLANET_CFG[a["id"]]
            s.update(mode=cfg["mode"], src_in=round(rng.uniform(*cfg["rng"]), 2), box=[720, 380, 2400, 1350], z=[1.0, 1.08])
        else:
            s.update(src_in=round(rng.uniform(0, max(0.0, a["dur"] - L - 0.5)), 2),
                     speed=1.0 if a["dur"] >= L + 1 else round((a["dur"] - 0.5) / L, 2), fx="auto@mid")
            if slot == "deep":
                s["z"] = [1.0, 1.12]
        s["tin"] = ["fadeblack", 0.6] if si == len(slots) - 1 else ["fade", 0.25]
        shots.append(s)
    texts, k = [], 0
    for si, (slot, beats) in enumerate(slots):
        a = next(x for x in assets if x["id"] == shots[si]["asset"])
        head, sub = facts.lines_for(slot, a, rng)
        k_end = min(k + beats, 60 - CLOSER_BEATS)
        if head and k < k_end:
            texts.append(dict(text=head, k0=k, k1=k_end, size=96 if len(head) < 15 else 74 if len(head) < 24 else 62, y="y1", font="impact"))
            texts.append(dict(text=sub, k0=k, k1=k_end, size=42 if len(sub) < 30 else 36, y="y2", font="arial"))
        k += beats
    closer = rng.choice(facts.CLOSERS)
    texts.append(dict(text=closer, k0=60 - CLOSER_BEATS, k1=60, size=60 if len(closer) <= 30 else 48, y=560, font="impact"))
    # music from its best section: the build lands on the deep-field reveal (start of the last deep shot). Own rng, so adding
    # this did not change which shots/texts a seed gives.
    k_deep = sum(b for _, b in slots[:max(i for i, (sl, _) in enumerate(slots) if sl == "deep")])
    tr = dict(tr, start=music.pick_start(tr, T0 + 60 * P, T0 + k_deep * P, random.Random(f"{seed}/music")))
    return dict(seed=seed, template=tname, music=tr, shots=shots, texts=texts, hook=rng.choice(facts.HOOKS),
                hashtags=rng.choice(facts.HASHTAGS), P=P, T0=T0)


# ------------------------------------------------------------------ other formats --

def dist_pool(assets, used):
    """ESA clips that can carry an on-screen distance: vetted, bright enough, moving, at least 200 light-years away."""
    return [a for a in assets if a["src"] != "nasa" and a["tier"] not in ("earth", "sun", "planet") and not a.get("unvetted")
            and a["id"] not in used and bright_enough(a) and a.get("kind") in ("pan", "transition", "zoom")
            and (ly_value(a.get("dist_ly")) or 0) >= 200]


def _pick_spread(pool, n, usage, rng):
    """n distinct clips from as many different eras (facts.ERAS) as possible, weighted towards the least used."""
    by_era = {}
    for a in pool:
        by_era.setdefault(facts.era_index(ly_value(a["dist_ly"])), []).append(a)
    eras = list(by_era)
    rng.shuffle(eras)
    out = []
    while len(out) < n and any(by_era.values()):
        for e in eras:
            if len(out) < n and by_era[e]:
                cands = by_era[e]
                a = rng.choices(cands, weights=[1.0 / (1 + usage.get(c["id"], 0)) ** 2 for c in cands])[0]
                cands.remove(a)
                out.append(a)
    if len(out) < n:
        raise RuntimeError(f"only {len(out)} clips with a distance for {n} shots")
    return out


def _clip_shot(a, slot, beats, L, rng, style, last):
    s = dict(slot=slot, asset=a["id"], beats=beats, tier=a["tier"], title=a["title"], credit=a["credit"], src=a["src"], path=a["path"],
             url=a.get("url"), kind=a.get("kind"), len=round(L, 3), speed=1.0, mode="crop", z=[1.0, 1.08], fx="auto@mid", dur=a["dur"],
             dist_ly=a.get("dist_ly"), src_in=round(rng.uniform(0, max(0.0, a["dur"] - L - 0.5)), 2))
    if a["dur"] < L + 1:
        s["speed"] = round((a["dur"] - 0.5) / L, 2)
    if style["grade"]:
        s["grade"] = style["grade"]
    s["tin"] = ["fadeblack", 0.6] if last else list(style["tin"])
    return s


def _size(head, big=96):
    return big if len(head) < 15 else 74 if len(head) < 24 else 62


def target_name(a):
    """The on-screen name of a clip's subject: from TARGET_NAMES, else the one catalogue name in its title. Else None."""
    if a["id"] in TARGET_NAMES:
        return TARGET_NAMES[a["id"]]
    found = set(_CATALOG_NAME.findall(a["title"]))
    return found.pop() if len(found) == 1 and "pullout" not in a["title"].lower() else None


def hook_name(name):
    """How a target reads in a sentence: "the Pillars of Creation", but never "Ngc 3507"."""
    if name not in TARGET_NAMES.values():
        return name
    return name.title().replace("The ", "the ").replace(" Of ", " of ")


def plan_target(seed, track, rng, assets, usage, seconds=TARGET_SECONDS, flash=False):
    """One named place: the name from frame 0, then its distance. A zoom plays whole, sped up, so it reaches the target.
    flash: the 10 s looping version (no closing line; render dissolves the end into the first frame)."""
    tr = _track(rng, track)
    P, T0 = tr["P"], tr["T0"]
    total = round((seconds - T0) / P)
    pool = [a for a in dist_pool(assets, set()) if target_name(a)]
    zooms = [a for a in pool if a.get("kind") == "zoom"]
    a = _pick_spread(zooms if zooms and rng.random() < 0.5 else pool, 1, usage, rng)[0]
    style = dict(grade=None, tin=["fade", 0.25])
    L = total * P + 0.6 + T0
    shot = _clip_shot(a, "target", total, L, rng, style, True)
    if a.get("kind") == "zoom" and a["dur"] > L + 1:
        shot.update(src_in=0.0, speed=round((a["dur"] - 0.5) / L, 2), fx=0.5, z=[1.0, 1.0])
    name, d = target_name(a), facts.ly_text(a["dist_ly"])
    mid, k_end = total // 2, (total if flash else total - CLOSER_BEATS)
    head = f"{d} LIGHT-YEARS"
    texts = [dict(text=name.upper(), k0=0, k1=mid, size=_size(name), y="y1", font="impact"),
             dict(text="REAL TELESCOPE FOOTAGE", k0=0, k1=mid, size=40, y="y2", font="arial"),
             dict(text=head, k0=mid, k1=k_end, size=_size(head), y="y1", font="impact", color=GOLD),
             dict(text="THIS LIGHT LEFT " + facts.era_line(ly_value(a["dist_ly"])), k0=mid, k1=k_end, size=36, y="y2", font="arial")]
    closer = rng.choice(facts.TARGET_CLOSERS)
    if not flash:
        texts.append(dict(text=closer, k0=k_end, k1=total, size=60 if len(closer) <= 30 else 48, y=560, font="impact"))
    tr = dict(tr, start=music.pick_start(tr, T0 + total * P, T0 + mid * P, random.Random(f"{seed}/music")))
    return dict(seed=seed, template="flash" if flash else "target", loop=flash, music=tr, shots=[shot], texts=texts,
                total_beats=total,
                hook=rng.choice(facts.TARGET_HOOKS).format(name=hook_name(name)),
                hashtags=rng.choice(facts.TARGET_HASHTAGS), P=P, T0=T0)


def plan_sizes(seed, track, rng):
    """A rendered size ladder (spacepipe/sizes.py): one stage per object on the beat, its name and size under it, then the closer."""
    from . import sizes
    tr = _track(rng, track)
    P, T0 = tr["P"], tr["T0"]
    total = round((SIZES_SECONDS - T0) / P)
    ladder = rng.choice(sorted(sizes.LADDERS))
    lad = sizes.LADDERS[ladder]
    keys = lad["stages"]
    body = total - CLOSER_BEATS
    ks, starts = sizes.stage_times(len(keys), total, body, T0, P)
    L = total * P + 0.6 + T0
    shot = dict(slot="sizes", asset=f"sizes_{ladder}", beats=total, tier="rendered", title=f"Size ladder: {ladder}",
                credit="Original animation; sizes from NASA/ESA figures", src="rendered", path="", url=None, kind="rendered",
                len=L, speed=1.0, mode="crop", z=[1.0, 1.0], fx=0.5, dur=L, dist_ly=None, src_in=0.0, tin=["fade", 0.25],
                grade=None, sizes=dict(ladder=ladder, stages=[[k, s] for k, s in zip(keys, starts)], bg=random.Random(f"{seed}/bg").randrange(100000),
                                       flip=rng.random() < 0.5))
    texts = []
    for i, key in enumerate(keys):
        o = sizes.OBJECTS[key]
        k0, k1 = (0 if i == 0 else ks[i] + 2), ks[i + 1]
        texts += [dict(text=o["name"], k0=k0, k1=k1, size=_size(o["name"], 84), y=1330, font="impact"),
                  dict(text=o["line"], k0=k0, k1=k1, size=46, y=1440, font="arial", color=GOLD)]
    closer = lad["closer"]
    texts.append(dict(text=closer, k0=body, k1=total, size=60 if len(closer) <= 30 else 48, y=560, font="impact", color=GOLD))
    tr = dict(tr, start=music.pick_start(tr, T0 + total * P, T0 + ks[-2] * P, random.Random(f"{seed}/music")))
    return dict(seed=seed, template="sizes", loop=False, music=tr, shots=[shot], texts=texts, total_beats=total, reveal_k=ks[-2],
                hook=rng.choice(lad["hooks"]), hashtags=list(lad["tags"]), P=P, T0=T0)


def _shot_roman(asset, key, moves, beats, L, credit, title, tin, insert):
    return dict(slot="roman" if not insert else "cut", asset=asset, beats=beats, tier="rendered", title=title, credit=credit,
                src="rendered", path="", url=None, kind="rendered", len=L, speed=1.0, mode="crop", z=[1.0, 1.0], fx=0.5, dur=L,
                dist_ly="", src_in=0.0, tin=tin, grade=None, insert=insert, roman=dict(img=key, moves=moves))


def _gate_log():
    p = LIB / "gate_log.json"
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else []
    except (OSError, ValueError):
        return []


def _recent_reveals():
    """Roman images in the gate log's last NO_REPEAT_ROMAN entries: gate.novelty refuses those as the reveal."""
    try:
        import gate   # top-level module; imported late because gate imports compose
        n = gate.NO_REPEAT_ROMAN
    except ImportError:
        n = 3
    return {a for e in _gate_log()[-n:] for a in e.get("assets", []) if a.startswith("roman_")}


def plan_roman(seed, track, rng, usage):
    """The Roman montage (Max, 2026-12-11, from two reference edits: "evoke emotion"). Home first: a NASA photo of Earth
    pulling back under an emotional hook. Then out into Roman's first images: cuts on the beat (~1 s, then a burst of ~0.5 s
    cuts, never faster than 2.5 a second), and a breath into one slow reveal of a whole image, the least-shown one, with one
    line, the image's name and a closer. Music only, from the dreamy pool, warmed and thickened (ROMAN_MUSIC_FX).
    Only the reveal image counts for gate.novelty: the opener and the cuts are marked insert=True."""
    from . import roman
    tr = _track(rng, track, ethereal=True)
    P, T0 = tr["P"], tr["T0"]
    total = round((ROMAN_SECONDS - T0) / P)
    keys = sorted(roman.IMAGES)
    # the least-shown image is the reveal, but never one the gate would refuse: on 12 Dec 2026 the least-shown image was
    # also the last reveal, so every seed drew it and gate.novelty refused all 20 (no upload that evening)
    recent = _recent_reveals()
    fresh = [k for k in keys if f"roman_{k}" not in recent] or keys
    low = min(usage.get(f"roman_{k}", 0) for k in fresh)
    key = rng.choice([k for k in fresh if usage.get(f"roman_{k}", 0) == low])
    im = roman.IMAGES[key]
    beats = lambda sec: max(1, round(sec / P))
    ob, cb, bb = max(3, beats(ROMAN_OPENER_S)), beats(1.0), beats(0.5)
    if bb * P < 0.4:
        bb = 2 * bb
    others = [k for k in keys if k != key]
    rng.shuffle(others)
    others = others[:ROMAN_CUT_IMAGES]
    cuts = [cb] * 6 + [bb] * 6
    hb = total - ob - sum(cuts)
    closer_b = beats(3.5)
    assert hb >= closer_b + beats(3.0), (P, total, hb)
    ok = rng.choice(sorted(roman.OPENERS))
    op = roman.OPENERS[ok]
    shots = [_shot_roman(ok, ok, roman.opener_move(ok, rng), ob, ob * P + 0.6 + T0, op["credit"], "Earth", ["fade", 0.25], True)]
    prev = None
    for i, b in enumerate(cuts):
        k = rng.choice([o for o in others if o != prev])
        prev = k
        tin = ["fade", 0.5] if i == 0 else ["fade", 0.08]   # out of home softly, then hard on the beat
        shots.append(_shot_roman(f"roman_{k}", k, roman.cut_move(k, rng), b, b * P + 0.6, roman.CREDIT,
                                 f"Roman Space Telescope: {roman.IMAGES[k]['name'].title()}", tin, True))
    shots.append(_shot_roman(f"roman_{key}", key, roman.reveal_move(key, rng), hb, hb * P + 0.6, roman.CREDIT,
                             f"Roman Space Telescope: {im['name'].title()}", ["fade", 0.6], False))
    k_rev = total - hb
    body = total - closer_b
    line = rng.choice(ROMAN_REVEALS)
    texts = [dict(text=line, k0=k_rev, k1=body, size=_size(line, 72), y=1330, font="impact"),
             # a long name wraps to two lines: a comma reads right there, a '·' would start line 2 (sample 2026-12-13)
             dict(text=f"{im['name']}{' ·' if len(im['name']) <= 18 else ','} NASA'S ROMAN TELESCOPE", k0=k_rev, k1=body,
                  size=34, y=1430, font="arial", color=GOLD)]
    closer = rng.choice(ROMAN_CLOSERS)
    # the payoff line: hook-sized in the hook's band (review 2026-12-13: 48 px was hard to read and sat on the credit card)
    texts.append(dict(text=closer, k0=body, k1=total, size=ROMAN_CLOSER_SIZE, y=ROMAN_CLOSER_Y, font="impact"))
    hooks = [h for h in op["hooks"] if len(h.split()) <= 7 and len(textwrap.wrap(h.upper(), 20)) <= 2]
    tr = dict(tr, start=music.pick_start(tr, T0 + total * P, T0 + k_rev * P, random.Random(f"{seed}/music")))
    return dict(seed=seed, template="roman", loop=False, music=tr, shots=shots, texts=texts, total_beats=total,
                hook=rng.choice(hooks), hook_beats=ob + cb,
                music_fx=None if tr.get("sound_id") else ROMAN_MUSIC_FX,   # TikTok plays its own copy of a sound, so nothing can be added to it
                hashtags=list(rng.choice(ROMAN_HASHTAGS)),
                P=P, T0=T0)


# Home, under the hook. 2.8 s until 2026-12-21: people leave at about 3.9 s, and over 79 edits the ones with more cuts were
# watched longer (rho +0.56), so the first cut now comes at 2 s, two more follow, and the hook stays over the first of them.
ROMAN_OPENER_S = 2.0
ROMAN_CLOSER_SIZE = 72   # wraps to two lines (render.fit_lines) when long
ROMAN_CLOSER_Y = 440     # top of the closer: two lines end ~600, clear of the credit card at y 700
ROMAN_CUT_IMAGES = 4  # other Roman images in the cuts (with the reveal and Earth: 6 stills in memory at once)
# warmer and denser, like the slowed edits of the niche: a little more low end, gently compressed (slow attack, so nothing
# turns sharp), the top softened. The linear two-pass loudnorm runs after.
ROMAN_MUSIC_FX = "bass=g=4:f=90:w=0.8,acompressor=threshold=-20dB:ratio=2.5:attack=40:release=600:makeup=1.5,lowpass=f=11000"
ROMAN_REVEALS = ["AND THIS IS WHAT'S OUT THERE", "NOW LOOK WHAT'S OUT THERE", "THIS IS WHAT SURROUNDS US",
                 "AND THE UNIVERSE LOOKS LIKE THIS", "THIS IS OUR NEIGHBOURHOOD", "AND THIS IS ALL AROUND US",
                 "NOW LOOK HOW BIG IT GETS", "AND THIS IS JUST ONE PICTURE", "THIS IS WHERE WE FLOAT"]
ROMAN_CLOSERS = ["WE ARE SO SMALL. AND IT'S BEAUTIFUL.", "YOU ARE MADE OF THIS", "SEND THIS TO SOMEONE YOU'D LOOK UP WITH",
                 "AND WE'VE ONLY JUST STARTED LOOKING", "HOLD ON TO THE PEOPLE YOU LOVE", "LOOK UP TONIGHT",
                 "WE'RE ALL UNDER THE SAME SKY", "TELL SOMEONE YOU LOVE THEM", "ALL OF THIS, AND WE FOUND EACH OTHER"]
ROMAN_HASHTAGS = [["#space", "#nasa", "#romanspacetelescope", "#astronomy"], ["#universe", "#nasa", "#roman", "#cosmos"],
                  ["#space", "#telescope", "#nasa", "#galaxy"]]


def plan_format(seed, tname, track, rng, assets, usage):
    beats_list = FORMATS[tname]
    assert sum(beats_list) == 60, tname
    style = STYLE[tname]
    tr = _track(rng, track)
    P, T0 = tr["P"], tr["T0"]
    n = len(beats_list)
    pool = dist_pool(assets, set())
    if tname == "drift":
        pool = [a for a in pool if a.get("kind") == "pan"] or pool
    clips = _pick_spread(pool, n, usage, rng)
    if tname in ("timemachine", "countdown"):
        clips.sort(key=lambda a: ly_value(a["dist_ly"]))
    shots = []
    for i, (a, beats) in enumerate(zip(clips, beats_list)):
        L = beats * P + 0.6 + (T0 if i == 0 else 0.0)
        shots.append(_clip_shot(a, tname, beats, L, rng, style, i == n - 1))
    texts, k = [], 0
    for i, (a, beats) in enumerate(zip(clips, beats_list)):
        k0, k1 = k, min(k + beats, 60 - CLOSER_BEATS)
        k += beats
        if k0 >= k1:
            continue
        d = facts.ly_text(a["dist_ly"])
        years = ly_value(a["dist_ly"])
        if tname == "timemachine":
            head = f"{d} YEARS AGO"
            if i == 0:
                texts.append(dict(text="THIS LIGHT LEFT", k0=k0, k1=k1, size=54, y=900, font="arial"))
            texts.append(dict(text=head, k0=k0, k1=k1, size=_size(head), y="y1", font="impact"))
            texts.append(dict(text=facts.era_line(years), k0=k0, k1=k1, size=42, y="y2", font="arial", color=GOLD))
        elif tname == "guess":
            mid = k0 + max(2, (k1 - k0) // 2)
            head = f"{d} LIGHT-YEARS"
            texts.append(dict(text="HOW FAR AWAY IS THIS?", k0=k0, k1=mid, size=74, y="y1", font="impact"))
            texts.append(dict(text=f"GUESS {i + 1} OF {n}", k0=k0, k1=mid, size=40, y="y2", font="arial"))
            texts.append(dict(text=head, k0=mid, k1=k1, size=_size(head), y="y1", font="impact", color=GOLD))
            texts.append(dict(text="THIS LIGHT LEFT " + facts.era_line(years), k0=mid, k1=k1, size=36, y="y2", font="arial"))
        elif tname == "countdown":
            texts.append(dict(text=f"#{n - i}", k0=k0, k1=k1, size=170, y=930, font="impact", color=GOLD))
            texts.append(dict(text=f"{d} LIGHT-YEARS AWAY", k0=k0, k1=k1, size=46, y=1150, font="arial"))
        elif tname == "drift" and i in (0, n - 1):
            head, sub = ("REAL FOOTAGE", "FROM SPACE TELESCOPES") if i == 0 else ("THIS ONE", f"{d} LIGHT-YEARS AWAY")
            texts.append(dict(text=head, k0=k0, k1=k1, size=74, y="y1", font="impact"))
            texts.append(dict(text=sub, k0=k0, k1=k1, size=40, y="y2", font="arial"))
    closer = rng.choice(facts.FORMAT_CLOSERS[tname])
    texts.append(dict(text=closer, k0=60 - CLOSER_BEATS, k1=60, size=60 if len(closer) <= 30 else 48, y=560, font="impact"))
    k_last = 60 - beats_list[-1]   # the music's build lands on the last shot
    tr = dict(tr, start=music.pick_start(tr, T0 + 60 * P, T0 + k_last * P, random.Random(f"{seed}/music")))
    return dict(seed=seed, template=tname, music=tr, shots=shots, texts=texts, hook=rng.choice(facts.FORMAT_HOOKS[tname]),
                hashtags=rng.choice(facts.FORMAT_HASHTAGS[tname]), P=P, T0=T0)


def _one_per_name(pool, usage, rng):
    """One clip per on-screen name (some places have 2-3 clips), the least used first, ties broken by rng."""
    pool = sorted(pool, key=lambda a: (usage.get(a["id"], 0), rng.random()))
    seen, out = set(), []
    for a in pool:
        if target_name(a) not in seen:
            seen.add(target_name(a))
            out.append(a)
    return out


def plan_top7(seed, track, rng, assets, usage):
    """Seven real places ranked by distance: the nearest is #7, the farthest #1. A known name (TARGET_NAMES) is the headline
    with its distance under it; a place known only by a catalogue number shows its distance as the headline and the number
    small underneath, and the narrator never reads the number out. Up to 4 known names per list, so they rotate."""
    tracks = [t for t in music.usable(music.pool()) if t["dur"] >= TOP7_SECONDS + 4]
    pick = rng.choice(tracks)
    tr = next((t for t in tracks if t["title"].lower() == track.lower()), pick) if track else pick
    P, T0 = tr["P"], tr["T0"]
    total = round((TOP7_SECONDS - T0) / P)
    pool = _one_per_name([a for a in dist_pool(assets, set()) if target_name(a)], usage, rng)
    known = [a for a in pool if a["id"] in TARGET_NAMES]
    other = [a for a in pool if a["id"] not in TARGET_NAMES]
    k = min(4, len(known))
    clips = (_pick_spread(known, k, usage, rng) if k else []) + _pick_spread(other, TOP7_N - k, usage, rng)
    clips.sort(key=lambda a: ly_value(a["dist_ly"]))
    per = total // TOP7_N
    beats_list = [per] * (TOP7_N - 1) + [total - per * (TOP7_N - 1)]
    style = dict(grade=STYLE["countdown"]["grade"], tin=list(STYLE["countdown"]["tin"]))
    title = rng.choice(facts.TOP7_TITLES)
    texts = [dict(text=title, k0=0, k1=total, size=64, y=392, font="impact")]
    shots, k0 = [], 0
    card_k = total - 5   # render.CARD_BEATS: the credit card has the last beats to itself (under the held title)
    for i, (a, beats) in enumerate(zip(clips, beats_list)):
        L = beats * P + 0.6 + (T0 if i == 0 else 0.0)
        s = _clip_shot(a, "top7", beats, L, rng, style, i == TOP7_N - 1)
        s["name"] = target_name(a)
        shots.append(s)
        k1 = min(k0 + beats, card_k)
        d = facts.ly_text(a["dist_ly"])
        texts.append(dict(text=f"#{TOP7_N - i}", k0=k0, k1=k1, size=150, y=880, font="impact", color=GOLD))
        if a["id"] in TARGET_NAMES:
            texts.append(dict(text=s["name"], k0=k0, k1=k1, size=_size(s["name"], 84), y=1070, font="impact"))
            texts.append(dict(text=f"{d} LIGHT-YEARS AWAY", k0=k0, k1=k1, size=42, y=1250, font="arial", color=GOLD))
        else:
            head = f"{d} LIGHT-YEARS AWAY"
            texts.append(dict(text=head, k0=k0, k1=k1, size=_size(head, 84), y=1070, font="impact", color=GOLD))
            texts.append(dict(text=s["name"], k0=k0, k1=k1, size=40, y=1250, font="arial"))
        k0 += beats
    k_last = total - beats_list[-1]   # the music's build lands on #1
    tr = dict(tr, start=music.pick_start(tr, T0 + total * P, T0 + k_last * P, random.Random(f"{seed}/music")))
    return dict(seed=seed, template="top7", music=tr, shots=shots, texts=texts, total_beats=total, held_title=title,
                hook=rng.choice(facts.TOP7_HOOKS), hashtags=rng.choice(facts.TOP7_HASHTAGS), P=P, T0=T0)
