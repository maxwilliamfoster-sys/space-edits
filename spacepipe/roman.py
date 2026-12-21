"""Roman Space Telescope first images (released 7 Dec 2026): slow, smooth camera moves over the giant stills.

There is no official zoom footage of these images, so each shot is rendered here: a 1080x1920 window glides over the image
(zooming in log space, panning in step with the zoom so the target slides in on a straight line), resampled per frame with
sub-pixel precision from a mip level that is 1-2x the output size (Lanczos, so the star fields do not shimmer).

Sources: STScI web copies (long side 8000 px, made by roman_prep.py from the STScI downloads), hosted as release assets of
this repo and cached in raw/roman/web/. Facts and distances are the STScI pages' own (stsci.edu/roman, 2026-12-07).
"""
import hashlib
import json
import math
import os
import subprocess
import threading
import urllib.request
from pathlib import Path

import numpy as np
from PIL import Image

from .lib import FFMPEG, ROOT

Image.MAX_IMAGE_PIXELS = None
VERSION = 1
OW, OH, FPS = 1080, 1920, 30
ASPECT = OW / OH
MAX_UPSCALE = 1.25          # deepest zoom: 1 source px may cover at most 1.25 output px (still sharp)
CACHE = ROOT / "out/pipe_cache"
SRC_DIR = ROOT / "raw/roman/web"
RELEASE = os.environ.get("ROMAN_RELEASE", "https://github.com/maxwilliamfoster-sys/space-edits/releases/download/roman-v1/")
CREDIT = "NASA, STScI, Caltech/IPAC (Roman Space Telescope)"
RELEASED = "2026-12-07"

# safe: the part of the image with data (x0, y0, x1, y1 as fractions; mosaics have black gaps at the edges).
# (checked by script: no pure-black pixels along any edge of these rects)
# poi: hand-picked from the contact sheets (fractions of width, height), each with a short on-screen label.
# name: on-screen title; dist/ly: distance from the release page; hook: how it reads inside a hook sentence
IMAGES = {
    "orion": dict(name="THE ORION NEBULA", dist="1,400", ly=1400, hook="the Orion Nebula", safe=(0.065, 0.09, 0.925, 0.905),
                  fact="ROMAN TOOK 11 HOURS. OLDER TELESCOPES: WEEKS",
                  poi=[(0.52, 0.50), (0.55, 0.36), (0.65, 0.21), (0.47, 0.63)]),
    "carina": dict(name="THE CARINA NEBULA", dist="7,600", ly=7600, hook="the Carina Nebula", safe=(0.0, 0.0, 1.0, 1.0),
                   fact="ONE BILLION PIXELS, SHOT IN 9 HOURS",
                   poi=[(0.47, 0.55), (0.21, 0.60), (0.74, 0.30), (0.55, 0.71), (0.82, 0.78)]),
    "galcen": dict(name="THE CENTRE OF OUR GALAXY", dist="26,000", ly=26000, hook="our galaxy's centre", safe=(0.0, 0.0, 1.0, 1.0),
                   fact="300 MILLION STARS IN ONE PICTURE",
                   poi=[(0.38, 0.63), (0.60, 0.34), (0.50, 0.50), (0.25, 0.75)]),
    "lmc": dict(name="THE LARGE MAGELLANIC CLOUD", dist="163,000", ly=163000, hook="the Magellanic Cloud", safe=(0.0, 0.0, 0.997, 1.0),
                fact="10 TO 15 MILLION STARS IN ONE SHOT",
                poi=[(0.40, 0.75), (0.70, 0.85), (0.53, 0.50), (0.30, 0.40)]),
    "fornax": dict(name="FORNAX A", dist="60 million", ly=6e7, hook="Fornax A", safe=(0.055, 0.17, 0.965, 0.79),
                   fact="A GIANT GALAXY AND ITS SPIRAL NEIGHBOUR",
                   poi=[(0.46, 0.44), (0.35, 0.38), (0.62, 0.40), (0.40, 0.62)]),
    "abell": dict(name="GALAXY CLUSTER ABELL 3128", dist="800 million", ly=8e8, hook="Abell 3128", safe=(0.025, 0.19, 0.975, 0.815),
                  fact="EVERY SMUDGE HERE IS A GALAXY",
                  poi=[(0.40, 0.54), (0.52, 0.31), (0.28, 0.48), (0.62, 0.62)]),
}


# The montage (Max, 2026-12-11: "more like this type of style ... evoke emotion"): it opens on home, then cuts out to Roman's
# universe. Public-domain NASA photos of Earth from images.nasa.gov, set on black 9:16 canvases by roman_prep.py earth and
# hosted with the Roman stills. focus: where Earth is (fractions of the canvas); the opener starts close on it and pulls back.
# Every upload is a montage now (Max, 2026-12-11), and a hook may not come back within gate.NO_REPEAT_HOOK (20) posts,
# so the pool has to stay well above 20. Lines fit either photo; each opener adds a few of its own.
# 2026-12-21: hooks about the viewer's own people ("All 8 billion of us live here" 8.1 s, "Everyone you love lives on Earth"
# 6.1 s, "Every first kiss happened on Earth" 5.4 s) held longer than facts about Earth or Apollo (median 4.1 v 3.4 s, p=0.09,
# 19 posts: a lean, not proof). The facts went out, more people came in. Keep well over gate.NO_REPEAT_HOOK (20) of them.
EARTH_HOOKS = [
    "Everyone you love lives on Earth", "Every love story happened on Earth", "Look how small Earth really is",
    "Every goodbye ever said, on Earth", "Every person you'll meet is on Earth", "Everyone who ever lived was on Earth",
    "Every first kiss happened on Earth", "Every memory you have is on Earth", "Every dream you've had began on Earth",
    "Your whole story is set on Earth", "All 8 billion of us live here", "Your mum, your mates: all on Earth",
    "Every war, every hug, all on Earth", "8 billion of us on one planet", "Someone on Earth is missing you",
    "Your best friend is on this Earth", "Your first love is still on Earth", "Your soulmate is somewhere on Earth",
    "Everyone who loves you is on Earth", "Someone on Earth loves you", "8 billion people. 1 tiny home.",
    "Every birthday you've had, on Earth", "Everyone you love, on 1 tiny dot", "Everyone you miss is on Earth",
    "You grew up on 1 tiny dot", "Every friend you've made is on Earth", "Every hug you've had was on Earth",
    "Everyone you'll ever love is on Earth",
]
OPENERS = {
    "earth_rise": dict(credit="Earthrise: NASA (Apollo 8, 1968)", safe=(0.0, 0.0, 1.0, 1.0), focus=(0.57, 0.72), wide=(0.5, 0.5),
                       hooks=EARTH_HOOKS),
    "earth_marble": dict(credit="The Blue Marble: NASA (Apollo 17, 1972)", safe=(0.0, 0.0, 1.0, 1.0), focus=(0.5, 0.52),
                         wide=(0.5, 0.5),
                         hooks=EARTH_HOOKS + ["Earth. Everyone you have ever known."]),
}


def info(key):
    return IMAGES.get(key) or OPENERS[key]


def src_path(key):
    return SRC_DIR / (f"roman_{key}.jpg" if key in IMAGES else f"{key}.jpg")


def ensure_image(key):
    """Local web copy of the image, downloaded from the release on first use (CI)."""
    p = src_path(key)
    if p.exists():
        return p
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".part")
    req = urllib.request.Request(RELEASE + p.name, headers={"User-Agent": "space-edits"})
    with urllib.request.urlopen(req, timeout=300) as r, open(tmp, "wb") as f:
        while chunk := r.read(1 << 20):
            f.write(chunk)
    tmp.replace(p)
    return p


_PYR, _PYR_LOCK, PYR_KEEP = {}, threading.Lock(), 7   # a montage touches 6 images; ~200 MB each at 8000 px


def pyramid(key):
    """[full, 1/2, 1/4, ...] down to ~1500 px tall. Cached (shots render in parallel threads, so built once under a lock)."""
    with _PYR_LOCK:
        if key not in _PYR:
            img = Image.open(ensure_image(key)).convert("RGB")
            levels = [img]
            while levels[-1].height > 3000:
                levels.append(levels[-1].reduce(2))
            while len(_PYR) >= PYR_KEEP:
                _PYR.pop(next(iter(_PYR)))
            _PYR[key] = levels
        return _PYR[key]


def limits(key, size):
    """(min_h, max_h) window heights in px of the full image: the deepest sharp zoom and the widest view inside `safe`."""
    W, H = size
    x0, y0, x1, y1 = info(key)["safe"]
    sw, sh = (x1 - x0) * W, (y1 - y0) * H
    return OH / MAX_UPSCALE, min(sh, sw / ASPECT)


def clamp_window(key, size, cx, cy, h):
    """Keep a window (centre in px, height in px) inside the safe rect."""
    W, H = size
    lo, hi = limits(key, size)
    h = min(max(h, lo), hi)
    w = h * ASPECT
    x0, y0, x1, y1 = info(key)["safe"]
    cx = min(max(cx, x0 * W + w / 2), x1 * W - w / 2)
    cy = min(max(cy, y0 * H + h / 2), y1 * H - h / 2)
    return cx, cy, h


def ease(t):
    """Smoothstep blended with linear: the move never fully stops, so a dissolve never shows a hold (and the gate never
    sees a frozen stretch), but it still settles gently."""
    t = min(max(t, 0.0), 1.0)
    return 0.4 * t + 0.6 * t * t * (3 - 2 * t)


def window_at(move, t):
    """move = dict(a=[fx, fy, z], b=[fx, fy, z]) in fractions of the image (z = window height / max height), 0 <= t <= 1."""
    (ax, ay, ah), (bx, by, bh) = move["a_px"], move["b_px"]
    e = ease(t)
    h = math.exp(math.log(ah) + (math.log(bh) - math.log(ah)) * e)
    # pan in step with the zoom (the target slides in on a straight line); a pure pan uses the eased time
    k = (ah - h) / (ah - bh) if abs(ah - bh) > 1e-6 * ah else e
    return ax + (bx - ax) * k, ay + (by - ay) * k, h


def resolve(key, move):
    """Fractions -> clamped pixel windows."""
    size = pyramid(key)[0].size
    W, H = size
    lo, hi = limits(key, size)
    out = dict(move)
    for end in ("a", "b"):
        fx, fy, z = move[end]
        out[end + "_px"] = clamp_window(key, size, fx * W, fy * H, lo + (hi - lo) * z if z <= 1 else hi)
    return out


_VIGNETTE = None


def vignette():
    global _VIGNETTE
    if _VIGNETTE is None:
        y, x = np.mgrid[0:OH, 0:OW].astype(np.float32)
        r = np.hypot((x - OW / 2) / (OW / 2), (y - OH / 2) / (OH / 2)) / math.sqrt(2)
        _VIGNETTE = (1.0 - 0.28 * np.clip((r - 0.45) / 0.55, 0, 1) ** 2)[..., None]
    return _VIGNETTE


def frame(key, cx, cy, h):
    """One 1080x1920 frame of the window (centre cx, cy, height h in full-image px)."""
    levels = pyramid(key)
    w = h * ASPECT
    lv = min(len(levels) - 1, max(0, int(math.floor(math.log2(max(1.0, h / OH))))))
    s = 1 / 2 ** lv
    im = levels[lv]
    box = ((cx - w / 2) * s, (cy - h / 2) * s, (cx + w / 2) * s, (cy + h / 2) * s)
    out = im.resize((OW, OH), Image.LANCZOS, box=box)
    return (np.asarray(out, dtype=np.float32) * vignette()).clip(0, 255).astype(np.uint8)


def signature(s):
    r = s["roman"]
    blob = dict(img=r["img"], moves=r["moves"], L=round(s["len"], 3), v=VERSION, wh=[OW, OH, FPS], up=MAX_UPSCALE,
                safe=info(r["img"])["safe"])
    return hashlib.md5(json.dumps(blob, sort_keys=True).encode()).hexdigest()[:12]


def render_shot(s):
    """Render one shot (cached by its plan) and point s['file'] at it. A shot may chain several moves (equal time each)."""
    CACHE.mkdir(parents=True, exist_ok=True)
    r = s["roman"]
    out = CACHE / f"roman_{r['img']}_{signature(s)}.mp4"
    s["file"] = str(out)
    if out.exists():
        return out
    moves = [resolve(r["img"], m) for m in r["moves"]]
    n = int(math.ceil(s["len"] * FPS))
    tmp = out.with_suffix(".tmp.mp4")
    log = out.with_suffix(".log")
    with open(log, "wb") as err:
        pr = subprocess.Popen([FFMPEG, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{OW}x{OH}",
                               "-r", str(FPS), "-i", "-", "-vf", "format=yuv420p", "-an", "-c:v", "libx264", "-crf", "13",
                               "-preset", "veryfast", str(tmp)], stdin=subprocess.PIPE, stderr=err, cwd=ROOT)
        try:
            for f in range(n):
                t = f / max(1, n - 1) * len(moves)
                i = min(int(t), len(moves) - 1)
                pr.stdin.write(frame(r["img"], *window_at(moves[i], t - i)).tobytes())
        finally:
            pr.stdin.close()
            code = pr.wait()
    if code != 0:
        raise RuntimeError(f"roman render failed ({code}): {log.read_text(errors='replace')[-400:]}")
    log.unlink(missing_ok=True)
    tmp.replace(out)
    return out


# ------------------------------------------------------------------ planning --

def moves_for(key, rng):
    """Three moves for one edit: open on a detail, drift, then the big reveal (or the reverse), never the same target twice.
    z: 0 = deepest sharp zoom, 1 = the widest view."""
    pois = list(IMAGES[key]["poi"])
    rng.shuffle(pois)
    p1, p2, p3 = pois[:3]
    jit = lambda: rng.uniform(-0.02, 0.02)
    mid = rng.uniform(0.18, 0.32)
    if rng.random() < 0.5:   # dive in, drift, pull back to everything
        return [dict(a=[0.5, 0.5, 1.0], b=[p1[0] + jit(), p1[1] + jit(), rng.uniform(0.0, 0.08)]),
                dict(a=[p2[0], p2[1], mid], b=[p3[0], p3[1], mid * 0.8]),
                dict(a=[p3[0] + jit(), p3[1] + jit(), 0.0], b=[0.5, 0.5, 1.0])]
    return [dict(a=[p1[0], p1[1], 0.0], b=[p1[0] + jit(), p1[1] + jit(), rng.uniform(0.35, 0.5)]),
            dict(a=[p2[0], p2[1], mid * 1.2], b=[p3[0], p3[1], mid]),
            dict(a=[0.5, 0.5, 1.0], b=[p3[0] + jit(), p3[1] + jit(), rng.uniform(0.0, 0.06)])]


# ------------------------------------------------------------------ montage --
# z: 0 = deepest sharp zoom, 1 = the widest view (as in moves_for)

def opener_move(key, rng):
    """Home: start close on Earth and pull back until it hangs small in the dark (the hook reads over the black above it)."""
    o = OPENERS[key]
    (fx, fy), (wx, wy) = o["focus"], o["wide"]
    return [dict(a=[fx, fy, rng.uniform(0.15, 0.3)], b=[wx, wy, 1.0])]


def cut_move(key, rng):
    """One quick insert: a detail of the image, drifting in or out a little (fast enough to feel alive in under a second)."""
    p = rng.choice(IMAGES[key]["poi"])
    z = rng.uniform(0.04, 0.4)
    dz = rng.uniform(0.1, 0.18) * (1 if rng.random() < 0.5 else -1)
    jit = lambda: rng.uniform(-0.03, 0.03)
    return [dict(a=[p[0] + jit(), p[1] + jit(), z], b=[p[0] + jit(), p[1] + jit(), min(1.0, max(0.0, z + dz))])]


def reveal_move(key, rng):
    """The payoff: from a detail all the way out to the whole image, slowly."""
    p = rng.choice(IMAGES[key]["poi"])
    return [dict(a=[p[0], p[1], rng.uniform(0.0, 0.12)], b=[0.5, 0.5, 1.0])]
