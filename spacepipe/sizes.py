"""The "sizes" format: original rendered size-comparison animation (research report, Dec 2026: the zoom edits stall at
~3.4 s average watch; a scale jump from a familiar object holds people longer).

Objects stand side by side on a starfield. Each stage the camera pulls back so the next, bigger object fills the frame
next to the one before. Everything is drawn here with numpy + PIL and piped to ffmpeg: no stock footage, no watermark.
Sizes are NASA/ESA figures (mean diameters; stars in solar radii).

Preview stills:  py -m spacepipe.sizes giants 1 6 12      (ladder, then times in seconds; PNGs in out/sizes_preview/)
"""
import hashlib
import json
import math
import subprocess
import sys

import numpy as np
from PIL import Image, ImageDraw

from .lib import FFMPEG, ROOT

RW, RH, FPS = 720, 1280, 30   # drawn at 720x1280, scaled to 1080x1920 by ffmpeg (lanczos)
OW, OH = 1080, 1920
CY = 620                      # row centre in render px (930 of 1920: between the hook band and the name line)
VERSION = 1                   # bump when the look changes, so cached renders are redrawn
CACHE = ROOT / "out/pipe_cache"
SUN = 1392700000.0            # metres
TEX_W, TEX_H = 1024, 512


def _o(name, m, kind, look, line, say, h=None, lay=1.0, aspect=1.0):
    return dict(name=name, m=float(m), h=float(h or m), kind=kind, look=look, line=line, say=say, lay=lay, aspect=aspect)


# m = width in metres, h = height (default m). line = on-screen size line, say = narration (numbers in words).
OBJECTS = {
    "pitch": _o("A FOOTBALL PITCH", 105, "flat", "pitch", "105 METRES LONG", "A football pitch. About a hundred metres.", h=68),
    "dimorphos": _o("DIMORPHOS", 151, "rock", "rock", "ABOUT 150 METRES ACROSS", "Dimorphos. NASA crashed a spacecraft into it."),
    "apophis": _o("APOPHIS", 340, "rock", "rock", "ABOUT 340 METRES", "Apophis. It skims past Earth in twenty twenty-nine.", aspect=1.5),
    "bennu": _o("BENNU", 490, "rock", "dark", "ABOUT 490 METRES", "Bennu. NASA brought a piece of it home."),
    "everest": _o("MOUNT EVEREST", 24000, "flat", "everest", "8,849 METRES HIGH", "Mount Everest. Almost nine kilometres high.", h=8849),
    "impactor": _o("THE DINOSAUR ASTEROID", 10000, "rock", "rock", "ABOUT 10 KM ACROSS", "The asteroid that ended the dinosaurs."),
    "deimos": _o("DEIMOS", 12400, "rock", "rock", "MARS'S SMALL MOON, 12 KM", "Deimos, the smaller moon of Mars."),
    "phobos": _o("PHOBOS", 22500, "rock", "rock", "MARS'S BIGGER MOON, 22 KM", "Phobos, Mars's bigger moon.", aspect=1.25),
    "london": _o("ALL OF LONDON", 50000, "flat", "london", "ABOUT 50 KM ACROSS", "All of London. About fifty kilometres."),
    "vesta": _o("VESTA", 525000, "rock", "rock", "525 KM ACROSS", "Vesta. Five hundred kilometres across.", aspect=1.1),
    "ceres": _o("CERES", 939400, "sphere", "ceres", "940 KM ACROSS", "Ceres, the biggest thing in the asteroid belt."),
    "pluto": _o("PLUTO", 2376600, "sphere", "pluto", "2,377 KM ACROSS", "Pluto. Smaller than our Moon."),
    "moon": _o("OUR MOON", 3474800, "sphere", "moon", "3,474 KM ACROSS", "Our Moon."),
    "mercury": _o("MERCURY", 4879400, "sphere", "mercury", "4,879 KM ACROSS", "Mercury. Barely bigger than the Moon."),
    "mars": _o("MARS", 6779000, "sphere", "mars", "6,779 KM ACROSS", "Mars. Half the width of Earth."),
    "earth": _o("EARTH", 12742000, "sphere", "earth", "12,742 KM ACROSS", "Earth. Nearly thirteen thousand kilometres."),
    "uranus": _o("URANUS", 50724000, "sphere", "uranus", "4 EARTHS WIDE", "Uranus. Four Earths wide."),
    "neptune": _o("NEPTUNE", 49244000, "sphere", "neptune", "ALMOST 4 EARTHS WIDE", "Neptune. Almost four Earths wide."),
    "saturn": _o("SATURN", 116460000, "ringed", "saturn", "9 EARTHS WIDE", "Saturn. Nine Earths wide.", lay=2.3),
    "jupiter": _o("JUPITER", 139820000, "sphere", "jupiter", "11 EARTHS WIDE", "Jupiter. Eleven Earths wide."),
    "sun": _o("THE SUN", SUN, "star", "sun", "109 EARTHS WIDE", "The Sun. A hundred and nine Earths wide."),
    "sirius": _o("SIRIUS", 1.711 * SUN, "star", "sirius", "ABOUT 1.7 SUNS WIDE", "Sirius, the brightest star in our sky."),
    "pollux": _o("POLLUX", 8.8 * SUN, "star", "pollux", "ABOUT 9 SUNS WIDE", "Pollux. About nine Suns wide."),
    "arcturus": _o("ARCTURUS", 25.4 * SUN, "star", "arcturus", "ABOUT 25 SUNS WIDE", "Arcturus. About twenty-five Suns."),
    "rigel": _o("RIGEL", 78.9 * SUN, "star", "rigel", "ABOUT 79 SUNS WIDE", "Rigel. Nearly eighty Suns wide."),
    "antares": _o("ANTARES", 680 * SUN, "star", "antares", "ABOUT 680 SUNS WIDE", "Antares. Big enough to swallow Mars's orbit."),
}

# Each ladder climbs in size. Hooks: <= 7 words with a concrete specific (gate.HOOK_SPECIFICS); closers checked by hand:
# 22.5 km / 105 m = 214; 12,742 / 50 = 255; Sun/Earth volume 1.3 million; Jupiter/Earth volume ~1,321; 939 km / 8.849 km = 106;
# 50 km / 105 m = 476; 12,742 / 939 = 13.6.
LADDERS = {
    "rocks": dict(stages=["pitch", "dimorphos", "apophis", "bennu", "everest", "impactor", "phobos"],
                  hooks=["From a football pitch to Phobos", "These asteroids next to Mount Everest", "NASA's asteroids at real size"],
                  closer="PHOBOS IS 200+ PITCHES WIDE", tags=["#space", "#sizecomparison", "#asteroid"]),
    "dwarfs": dict(stages=["london", "vesta", "ceres", "pluto", "moon", "mercury", "earth"],
                   hooks=["The smallest worlds out there vs London", "Pluto is smaller than our Moon", "Start at London, end at Earth"],
                   closer="EARTH IS 255 LONDONS WIDE", tags=["#space", "#sizecomparison", "#planets"]),
    "giants": dict(stages=["earth", "neptune", "saturn", "jupiter", "sun"],
                   hooks=["Earth vs the biggest things nearby", "Earth is tiny next to the Sun", "Even Jupiter is small next to this"],
                   closer="1.3 MILLION EARTHS FIT IN THE SUN", tags=["#space", "#sizecomparison", "#planets"]),
    "planets": dict(stages=["moon", "mars", "earth", "uranus", "jupiter"],
                    hooks=["The Moon next to the giant planets", "How many Earths wide is Jupiter?", "Mars is only half of Earth"],
                    closer="1,300 EARTHS FIT INSIDE JUPITER", tags=["#space", "#sizecomparison", "#planets"]),
    "stars": dict(stages=["earth", "sun", "sirius", "pollux", "arcturus", "rigel", "antares"],
                  hooks=["The Sun is a small star", "Our Sun next to the giant stars", "Antares would swallow Mars's orbit"],
                  closer="OUR SUN IS A DOT NEXT TO ANTARES", tags=["#space", "#sizecomparison", "#stars"]),
    "small": dict(stages=["everest", "impactor", "deimos", "phobos", "london", "vesta", "ceres"],
                  hooks=["Mount Everest vs the moons of Mars", "From Everest to the biggest asteroid", "Dinosaur asteroid vs Everest"],
                  closer="CERES IS 106 EVERESTS WIDE", tags=["#space", "#sizecomparison", "#asteroid"]),
    "home": dict(stages=["pitch", "bennu", "everest", "deimos", "phobos", "london"],
                 hooks=["From a pitch to all of London", "A football pitch next to Bennu", "Mars's moons are smaller than London"],
                 closer="LONDON IS 476 PITCHES ACROSS", tags=["#space", "#sizecomparison", "#london"]),
    "worlds": dict(stages=["ceres", "pluto", "moon", "mercury", "mars", "earth"],
                   hooks=["The Moon is bigger than Pluto", "From Ceres to Earth in 30 seconds", "Mercury is barely bigger than our Moon"],
                   closer="13 CERES FIT ACROSS EARTH", tags=["#space", "#sizecomparison", "#planets"]),
}


# ------------------------------------------------------------------------------------------------------------ noise --

def _rng(*key):
    return np.random.default_rng(int(hashlib.md5("/".join(map(str, key)).encode()).hexdigest()[:8], 16))


def _fbm(rng, w=TEX_W, h=TEX_H, octaves=6, base=4, wrap=True):
    """Fractal value noise in 0..1, seamless left-right when wrap (for equirect textures)."""
    out = np.zeros((h, w), np.float32)
    amp, tot = 1.0, 0.0
    for o in range(octaves):
        gw, gh = base * 2 ** o, max(2, base * 2 ** o // 2)
        g = rng.random((gh, gw)).astype(np.float32)
        if wrap:
            big = Image.fromarray(np.tile(g, (1, 3)), "F").resize((3 * w, h), Image.BICUBIC)
            layer = np.asarray(big)[:, w:2 * w]
        else:
            layer = np.asarray(Image.fromarray(g, "F").resize((w, h), Image.BICUBIC))
        out += amp * layer
        tot += amp
        amp *= 0.5
    out /= tot
    lo, hi = np.percentile(out, 1), np.percentile(out, 99)
    return np.clip((out - lo) / (hi - lo + 1e-6), 0, 1)


def _lat(h=TEX_H):
    return np.linspace(90, -90, h, dtype=np.float32)[:, None] * np.ones((1, TEX_W), np.float32)


def _mix(a, b, t):
    t = np.asarray(t, np.float32)[..., None]
    return np.asarray(a, np.float32) * (1 - t) + np.asarray(b, np.float32) * t


def _craters(img, rng, n, rmin, rmax, dark=0.75, rim=1.12):
    """Darkened bowls with bright rims drawn into a float RGB texture (in place)."""
    h, w = img.shape[:2]
    mask = Image.new("L", (w, h), 128)
    d = ImageDraw.Draw(mask)
    for _ in range(n):
        r = rmin * (rmax / rmin) ** rng.random()
        x, y = rng.random() * w, h * (0.08 + 0.84 * rng.random())
        d.ellipse([x - r * 1.12, y - r * 1.12, x + r * 1.12, y + r * 1.12], fill=int(128 * rim))
        d.ellipse([x - r, y - r, x + r, y + r], fill=int(128 * dark))
    m = np.asarray(mask, np.float32) / 128
    img *= m[..., None]
    return img


_TEX = {}


def texture(look):
    """Equirect float RGB texture (TEX_H x TEX_W x 3) for a look, cached."""
    if look in _TEX:
        return _TEX[look]
    r = _rng("tex", look)
    n, n2, lat = _fbm(r), _fbm(r, base=8), _lat()
    if look == "earth":
        land = np.clip((n - 0.56) * 12, 0, 1)
        col = _mix(_mix([0.03, 0.12, 0.34], [0.06, 0.24, 0.50], n2), _mix([0.16, 0.33, 0.11], [0.50, 0.42, 0.25], n2), land)
        ice = np.clip((np.abs(lat) - 66 + 10 * n2) / 6, 0, 1)
        col = _mix(col, [0.93, 0.95, 0.97], ice)
        cl = np.clip((_fbm(r, base=6) - 0.55) * 3.5, 0, 0.9)
        col = _mix(col, [0.97, 0.97, 0.98], cl)
    elif look in ("moon", "mercury", "ceres"):
        base = {"moon": [0.60, 0.59, 0.57], "mercury": [0.58, 0.53, 0.48], "ceres": [0.42, 0.41, 0.40]}[look]
        col = _mix(np.asarray(base) * 0.8, np.asarray(base) * 1.15, n2)
        if look == "moon":
            col = _mix(col, [0.27, 0.27, 0.27], np.clip((n - 0.62) * 6, 0, 0.85))   # maria
        col = _craters(col, r, 160 if look != "moon" else 110, 3, 40)
        if look == "ceres":
            x, y = int(0.3 * TEX_W), int(0.42 * TEX_H)
            yy, xx = np.mgrid[0:TEX_H, 0:TEX_W]
            spot = np.clip(1.5 - (((xx - x) / 5) ** 2 + ((yy - y) / 3.5) ** 2), 0, 1)
            col = _mix(col, [0.95, 0.95, 0.93], spot)                                 # Occator's bright spot
    elif look == "mars":
        col = _mix([0.70, 0.36, 0.18], [0.52, 0.25, 0.13], n2)
        col = _mix(col, [0.30, 0.17, 0.11], np.clip((n - 0.6) * 5, 0, 0.8))
        col = _mix(col, [0.95, 0.93, 0.90], np.clip((np.abs(lat) - 74 + 6 * n2) / 4, 0, 1))
        col = _craters(col, r, 40, 2, 14, dark=0.85, rim=1.06)
    elif look in ("jupiter", "saturn"):
        wob = (n2 - 0.5) * (10 if look == "jupiter" else 4)
        y = lat + wob
        f = 0.17 if look == "jupiter" else 0.11
        band = 0.5 + 0.5 * np.sin(np.radians(y) * 1 / f * 1.0) * np.cos(np.radians(y) * 0.5)
        if look == "jupiter":
            col = _mix([0.86, 0.80, 0.68], [0.62, 0.42, 0.28], band)
            yy, xx = np.mgrid[0:TEX_H, 0:TEX_W]
            spot = ((xx - 0.62 * TEX_W) / 34) ** 2 + ((yy - 0.62 * TEX_H) / 18) ** 2
            col = _mix(col, [0.78, 0.36, 0.22], np.clip(1.6 - spot, 0, 1))
        else:
            col = _mix([0.90, 0.82, 0.62], [0.76, 0.66, 0.46], band * 0.7)
        col *= (0.92 + 0.16 * n)[..., None]
    elif look == "uranus":
        col = _mix([0.62, 0.86, 0.88], [0.55, 0.80, 0.84], 0.5 + 0.5 * np.sin(np.radians(lat) * 6) * 0.3 + 0.2 * n2)
    elif look == "neptune":
        col = _mix([0.22, 0.38, 0.86], [0.30, 0.50, 0.92], 0.5 + 0.4 * np.sin(np.radians(lat + 8 * n2) * 7))
        yy, xx = np.mgrid[0:TEX_H, 0:TEX_W]
        col = _mix(col, [0.10, 0.18, 0.50], np.clip(1.5 - (((xx - 0.4 * TEX_W) / 30) ** 2 + ((yy - 0.66 * TEX_H) / 14) ** 2), 0, 1))
    elif look == "pluto":
        col = _mix([0.72, 0.62, 0.52], [0.55, 0.42, 0.33], n2)
        band = np.clip(1 - np.abs(lat + 8) / 22, 0, 1) * np.clip((n - 0.35) * 3, 0, 1)
        col = _mix(col, [0.32, 0.19, 0.14], band)
        yy, xx = np.mgrid[0:TEX_H, 0:TEX_W]
        hx, hy = (xx - 0.5 * TEX_W) / 70, (yy - 0.47 * TEX_H) / 60   # Tombaugh Regio, the "heart"
        heart = (hx ** 2 + (hy + 0.5 * np.sqrt(np.abs(hx))) ** 2) < 1.0   # lobes up (texture y runs down)
        col = _mix(col, [0.96, 0.92, 0.86], heart * 0.9)
    elif look in ("rock", "dark"):
        b = 0.20 if look == "dark" else 0.42
        col = _mix([b * 0.8, b * 0.75, b * 0.7], [b * 1.25, b * 1.15, b * 1.0], n2)
        col *= (0.8 + 0.4 * n)[..., None]
        col = _craters(col, r, 70, 4, 50, dark=0.7, rim=1.15)
    else:   # stars
        tint = dict(sun=[1.0, 0.86, 0.55], sirius=[0.82, 0.89, 1.0], pollux=[1.0, 0.74, 0.44], arcturus=[1.0, 0.64, 0.33],
                    rigel=[0.72, 0.82, 1.0], antares=[1.0, 0.40, 0.18])[look]
        gran = _fbm(r, base=48, octaves=3)
        col = np.asarray(tint, np.float32) * (0.82 + 0.3 * gran)[..., None]
    col = np.clip(np.asarray(col, np.float32), 0, 1.2)
    _TEX[look] = col
    return col


# --------------------------------------------------------------------------------------------------------- sprites --

SPRITE_W = 1400
_SPR = {}


def sprite(look, m, h):
    """Flat RGBA float sprite (top-down pitch, Everest silhouette, London from above), SPRITE_W wide, cached."""
    key = (look, m, h)
    if key in _SPR:
        return _SPR[key]
    W, H = SPRITE_W, max(8, int(round(SPRITE_W * h / m)))
    r = _rng("spr", look)
    if look == "pitch":
        im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        s = W / 105.0
        for i in range(14):
            c = (46, 128, 48, 255) if i % 2 else (58, 146, 56, 255)
            d.rectangle([i * W / 14, 0, (i + 1) * W / 14, H], fill=c)
        lw, wc = max(3, int(0.12 * s)), (240, 245, 240, 255)
        d.rectangle([2, 2, W - 3, H - 3], outline=wc, width=lw)
        d.line([W / 2, 0, W / 2, H], fill=wc, width=lw)
        cr = 9.15 * s
        d.ellipse([W / 2 - cr, H / 2 - cr, W / 2 + cr, H / 2 + cr], outline=wc, width=lw)
        for side in (0, 1):
            for dep, wid in ((16.5, 40.3), (5.5, 18.3)):
                x0 = 0 if side == 0 else W - dep * s
                d.rectangle([x0, H / 2 - wid * s / 2, x0 + dep * s, H / 2 + wid * s / 2], outline=wc, width=lw)
            px = 11 * s if side == 0 else W - 11 * s
            d.ellipse([px - lw, H / 2 - lw, px + lw, H / 2 + lw], fill=wc)
        a = np.asarray(im, np.float32) / 255
    elif look == "everest":
        x = np.linspace(0, 1, W, dtype=np.float32)
        ridge = np.clip(1 - np.abs(x - 0.5) * 2.1, 0, 1) ** 1.25
        rough = _fbm(r, W, 1, octaves=6, base=6, wrap=False)[0]
        top = np.clip(ridge * (0.82 + 0.25 * rough), 0, 1)                 # fraction of height, peak ~1
        top = top / top.max()
        yy = 1 - (np.arange(H, dtype=np.float32)[:, None] + 0.5) / H       # 0 bottom .. 1 top
        inside = np.clip((top[None, :] - yy) * H, 0, 1)
        lit = np.where(x < 0.5, 1.0, 0.62)[None, :] * np.ones((H, 1), np.float32)
        tex = _fbm(r, W, H, octaves=5, base=10, wrap=False)
        rock = np.stack([0.34 + 0.12 * tex, 0.31 + 0.1 * tex, 0.29 + 0.08 * tex], -1)
        snow_line = 0.5 + 0.12 * tex
        snow = np.clip((yy - snow_line) * 12, 0, 1)
        col = _mix(rock, [0.93, 0.95, 0.98], snow) * lit[..., None]
        a = np.concatenate([col, inside[..., None]], -1)
    else:   # london: the city from above at night
        im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        R = W / 2
        d.ellipse([0, 0, W - 1, H - 1], fill=(14, 20, 38, 255))
        n = 9000
        rr = R * 0.97 * np.sqrt(r.random(n)) ** 1.6
        th = r.random(n) * 2 * np.pi
        for x, y, b in zip(R + rr * np.cos(th), R + rr * np.sin(th), r.random(n)):
            c = (255, int(170 + 70 * b), int(90 + 60 * b), int(110 + 145 * b))
            d.ellipse([x - 2.2, y - 2.2, x + 2.2, y + 2.2], fill=c)
        xs = np.linspace(0.05, 0.95, 60) * W                                    # the Thames, west to east
        ys = R + 0.06 * W * np.sin(xs / W * 9) + 0.03 * W * np.sin(xs / W * 23)
        d.line(list(zip(xs, ys)), fill=(20, 60, 110, 255), width=int(0.012 * W), joint="curve")
        d.ellipse([0.08 * W, 0.08 * W, 0.92 * W, 0.92 * W], outline=(255, 150, 60, 200), width=int(0.004 * W))   # the M25
        a = np.asarray(im, np.float32) / 255
        yy, xx = np.mgrid[0:H, 0:W]
        a[..., 3] *= np.clip((R - np.hypot(xx - R + 0.5, yy - R + 0.5)) / 2, 0, 1)
    a = np.ascontiguousarray(a, np.float32)   # PIL 'F' reads raw float32: a float64 array would come out as noise
    _SPR[key] = a
    return a


# ---------------------------------------------------------------------------------------------------------- drawing --

LIGHT = np.array([-0.45, -0.35, 0.82], np.float32)
LIGHT /= np.linalg.norm(LIGHT)


def _rock_edge(key):
    r = _rng("edge", key)
    return [(k, 0.22 / k ** 1.1 * r.random(), r.random() * 6.283) for k in range(2, 7)]


def draw_body(cv, key, cx, cy, R, alpha=1.0, rot=0.0):
    """Draw a sphere/rock/ringed planet/star of on-screen radius R (px) centred at (cx, cy) into canvas cv (in place)."""
    o = OBJECTS[key]
    tex = texture(o["look"])
    if R < 1.0:
        _dot(cv, cx, cy, R, tex.reshape(-1, 3).mean(0) * (1.6 if o["kind"] == "star" else 1.0), alpha, o["kind"] == "star")
        return
    reach = 2.35 if o["kind"] == "ringed" else 1.9 if o["kind"] == "star" else 1.45 * max(1.0, o["aspect"])
    x0, x1 = max(0, int(cx - R * reach) - 1), min(RW, int(cx + R * reach) + 2)
    y0, y1 = max(0, int(cy - R * reach) - 1), min(RH, int(cy + R * reach) + 2)
    if x0 >= x1 or y0 >= y1:
        return
    nx = ((np.arange(x0, x1, dtype=np.float32) + 0.5 - cx) / R)[None, :]
    ny = ((np.arange(y0, y1, dtype=np.float32) + 0.5 - cy) / R)[:, None]
    nx, ny = np.broadcast_to(nx, (y1 - y0, x1 - x0)), np.broadcast_to(ny, (y1 - y0, x1 - x0))
    sub = cv[y0:y1, x0:x1]
    if o["kind"] == "ringed":
        _rings(sub, nx, ny, R, alpha, back=True)
    sx, sy = nx / o["aspect"], ny
    if o["kind"] == "rock":
        phi = np.arctan2(sy, sx)
        e = 1.0 + sum(a * np.sin(k * phi + p) for k, a, p in _rock_edge(key))
        sx, sy = sx / e, sy / e
    rr = np.sqrt(sx * sx + sy * sy)
    a = np.clip((1 - rr) * R * min(1.0, 1 / o["aspect"]), 0, 1) * alpha
    nz = np.sqrt(np.clip(1 - rr * rr, 0, 1))
    lon = np.arctan2(sx, np.maximum(nz, 1e-4)) + rot
    lat = np.arcsin(np.clip(-sy, -1, 1))
    u = ((lon / (2 * np.pi)) % 1.0 * TEX_W).astype(np.int32) % TEX_W
    v = np.clip(((0.5 - lat / np.pi) * TEX_H).astype(np.int32), 0, TEX_H - 1)
    col = tex[v, u]
    if o["kind"] == "star":
        col = col * (1 - 0.55 * (1 - nz))[..., None] + 0.25 * nz[..., None] ** 4
        g = np.clip(rr - 1, 0, None)
        glow = (np.exp(-g * 6) * 0.55)[..., None] * tex.reshape(-1, 3).mean(0) * alpha   # under the disc too, so the edge has no dark seam
        sub += glow
    else:
        diff = np.clip(sx * LIGHT[0] + sy * LIGHT[1] + nz * LIGHT[2], 0, 1)
        col = col * (0.05 + 0.95 * diff ** 0.8)[..., None]
        if o["look"] == "earth":
            col = col + np.array([0.25, 0.45, 1.0], np.float32) * (0.45 * (1 - nz) ** 3 * (0.2 + diff))[..., None]
    sub *= (1 - a)[..., None]
    sub += col * a[..., None]
    if o["kind"] == "ringed":
        _rings(sub, nx, ny, R, alpha, back=False)


def _rings(sub, nx, ny, R, alpha, back):
    """Saturn's rings, tilted (minor/major 0.3): the far half before the planet is drawn, the near half after."""
    rho = np.sqrt(nx * nx + (ny / 0.3) ** 2)
    half = (ny < 0) if back else (ny >= 0)
    dens = np.where((rho > 1.24) & (rho < 1.52), 0.28, 0.0)
    dens = np.where((rho >= 1.52) & (rho < 1.95), 0.88, dens)
    dens = np.where((rho >= 2.03) & (rho < 2.27), 0.66, dens)
    dens = dens * (0.85 + 0.15 * np.sin(rho * 60)) * half
    edge = np.clip(np.minimum(rho - 1.24, 2.27 - rho) * R, 0, 1)
    a = np.clip(dens * edge * alpha, 0, 1)
    col = np.array([0.86, 0.79, 0.63], np.float32) * (0.75 + 0.25 * np.clip(-nx * 0.5 + 0.6, 0, 1))[..., None]
    sub *= (1 - a)[..., None]
    sub += col * a[..., None]


def _dot(cv, cx, cy, R, col, alpha, star):
    """Sub-pixel object: a soft dot whose strength follows its size (stars always show as a point of light)."""
    s = max(0.0, min(1.0, 2 * R)) if not star else max(0.6, min(1.0, 2 * R))
    s *= alpha
    if s <= 0.01:
        return
    x0, y0 = int(cx) - 2, int(cy) - 2
    if x0 < 0 or y0 < 0 or x0 + 5 > RW or y0 + 5 > RH:
        return
    yy, xx = np.mgrid[0:5, 0:5]
    g = np.exp(-(((xx + x0 + 0.5 - cx) ** 2 + (yy + y0 + 0.5 - cy) ** 2) / 1.1)) * s
    sub = cv[y0:y0 + 5, x0:x0 + 5]
    sub *= (1 - g)[..., None]
    sub += np.asarray(col, np.float32) * g[..., None]


def draw_flat(cv, key, left, cy, wpx, alpha=1.0):
    """Draw a flat sprite whose left edge is at screen x `left`, wpx px wide, centred on cy."""
    o = OBJECTS[key]
    spr = sprite(o["look"], o["m"], o["h"])
    hpx = wpx * o["h"] / o["m"]
    if wpx < 1.0:
        _dot(cv, left + wpx / 2, cy, wpx / 2, spr[..., :3].reshape(-1, 3).mean(0), alpha, False)
        return
    top = cy - hpx / 2
    x0, x1 = max(0, int(math.floor(left))), min(RW, int(math.ceil(left + wpx)))
    y0, y1 = max(0, int(math.floor(top))), min(RH, int(math.ceil(top + hpx)))
    if x0 >= x1 or y0 >= y1:
        return
    sh, sw = spr.shape[:2]
    box = (max(0.0, (x0 - left) / wpx * sw), max(0.0, (y0 - top) / hpx * sh),
           min(float(sw), (x1 - left) / wpx * sw), min(float(sh), (y1 - top) / hpx * sh))
    chans = [np.asarray(Image.fromarray(np.ascontiguousarray(spr[..., c]), "F").resize((x1 - x0, y1 - y0), Image.BILINEAR, box=box))
             for c in range(4)]
    rgb, a = np.stack(chans[:3], -1), np.clip(chans[3], 0, 1) * alpha
    sub = cv[y0:y1, x0:x1]
    sub *= (1 - a)[..., None]
    sub += rgb * a[..., None]


# ------------------------------------------------------------------------------------------------------- background --

def background(seed):
    """A per-seed starfield with a faint nebula wash, 1.3x the frame so the camera can drift across it."""
    r = _rng("bg", seed)
    bw, bh = int(RW * 1.3), int(RH * 1.3)
    n1, n2 = _fbm(r, bw // 2, bh // 2, octaves=5, base=3, wrap=False), _fbm(r, bw // 2, bh // 2, octaves=4, base=2, wrap=False)
    hues = r.choice([[0.35, 0.18, 0.55], [0.12, 0.25, 0.55], [0.5, 0.2, 0.35], [0.1, 0.35, 0.45]], 2)
    wash = (np.asarray(hues[0])[None, None] * (n1 ** 3)[..., None] + np.asarray(hues[1])[None, None] * (n2 ** 3)[..., None]) * 0.22
    wash = np.stack([np.asarray(Image.fromarray(np.ascontiguousarray(wash[..., c]).astype(np.float32), "F").resize((bw, bh), Image.BICUBIC))
                     for c in range(3)], -1)
    bg = 0.012 + wash
    n = 1800
    xs, ys = r.integers(0, bw, n), r.integers(0, bh, n)
    b = np.clip(r.pareto(2.2, n) * 0.18 + 0.06, 0, 1.2)
    tint = _mix([1.0, 0.9, 0.8], [0.8, 0.88, 1.0], r.random(n))
    np.add.at(bg, (ys, xs), tint * b[:, None])
    big = b > 0.55
    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        np.add.at(bg, (np.clip(ys[big] + dy, 0, bh - 1), np.clip(xs[big] + dx, 0, bw - 1)), tint[big] * (b[big] * 0.35)[:, None])
    return np.clip(bg, 0, 1.2).astype(np.float32)


# ----------------------------------------------------------------------------------------------------------- camera --

def layout(stages):
    """World x extents (metres) of each object: left edges, widths (layout width, e.g. Saturn with its rings), heights."""
    lefts, ws, hs, x = [], [], [], 0.0
    for key in stages:
        o = OBJECTS[key]
        w = o["m"] * o["lay"] * (o["aspect"] if o["kind"] == "rock" else 1.0)
        lefts.append(x)
        ws.append(w)
        hs.append(o["h"] * (0.75 if o["kind"] == "ringed" else 1.0))
        x += w * 1.15
    return lefts, ws, hs


def _views(stages):
    lefts, ws, hs = layout(stages)
    out = []
    for i in range(len(stages)):
        if i == 0:
            k = min(0.56 * RW / ws[0], 0.5 * RH / hs[0])
            c = lefts[0] + ws[0] / 2
        else:
            span = lefts[i] + ws[i] - lefts[i - 1]
            k = min(0.56 * RW / ws[i], 0.9 * RW / span, 0.5 * RH / hs[i])
            c = (lefts[i - 1] + lefts[i] + ws[i]) / 2
        out.append((k, c))
    return out


def _smooth(x):
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


PUSH = 0.04   # slow push-in while a stage holds


def camera(cfg, t):
    """(k px/metre, world x at screen centre, stage index, seconds into the stage) at time t."""
    starts, L = [s for _, s in cfg["stages"]], cfg["L"]
    views = cfg["_views"]
    i = max(j for j, s in enumerate(starts) if s <= t + 1e-9)
    end = starts[i + 1] if i + 1 < len(starts) else L
    dur, into = end - starts[i], t - starts[i]
    T = 0.0 if i == 0 else min(1.0, 0.4 * dur)
    k_i, c_i = views[i]
    if into < T:
        ka, ca = views[i - 1][0] * (1 + PUSH), views[i - 1][1]
        s = _smooth(into / T)
        k = math.exp(math.log(ka) + (math.log(k_i) - math.log(ka)) * s)
        f = s if abs(k_i / ka - 1) < 0.05 else (1 / k - 1 / ka) / (1 / k_i - 1 / ka)
        c = ca + (c_i - ca) * f
    else:
        k = k_i * (1 + PUSH * (into - T) / max(1e-6, dur - T))
        c = c_i
    return k, c, i, into


def draw_frame(cfg, t, bg):
    stages = [s for s, _ in cfg["stages"]]
    lefts, ws, _ = cfg["_layout"]
    k, c, i, into = camera(cfg, t)
    flip = -1.0 if cfg.get("flip") else 1.0
    k0, kl = cfg["_views"][0][0], cfg["_views"][-1][0]
    u = 0.0 if k0 == kl else min(1.0, max(0.0, math.log(k0 / k) / math.log(k0 / kl)))
    bh, bw = bg.shape[:2]
    ox = int((bw - RW) / 2 + 80 * math.sin(0.11 * t + cfg["bg"] % 7))
    oy = int((bh - RH) / 2 + 150 * (u - 0.5))
    cv = bg[oy:oy + RH, ox:ox + RW].copy()
    for j in range(i + 1):
        key = stages[j]
        o = OBJECTS[key]
        al = 1.0 if (j < i or j == 0) else min(1.0, into / 0.35)
        if al <= 0:
            continue
        x_mid = RW / 2 + flip * ((lefts[j] + ws[j] / 2) - c) * k
        if o["kind"] == "flat":
            wpx = o["m"] * k
            draw_flat(cv, key, x_mid - wpx / 2, CY, wpx, al)
        else:
            look = o["look"]
            rot = (2 * math.pi * FACE[look] - 0.3 if look in FACE else j) + 0.05 * t
            draw_body(cv, key, x_mid, CY, o["m"] * k / 2, al, rot=rot)
    return np.clip(cv, 0, 1)


# the texture u of a world's best-known feature (Pluto's heart, Jupiter's Great Red Spot...): turned to face the camera
FACE = {"pluto": 0.5, "jupiter": 0.62, "neptune": 0.4, "ceres": 0.3}


# ----------------------------------------------------------------------------------------------------------- render --

def _cfg(sz, L):
    cfg = dict(stages=[list(s) for s in sz["stages"]], L=float(L), bg=int(sz["bg"]), flip=bool(sz.get("flip")))
    stages = [s for s, _ in cfg["stages"]]
    cfg["_layout"], cfg["_views"] = layout(stages), _views(stages)
    return cfg


def signature(s):
    sz = s["sizes"]
    blob = dict(ladder=sz["ladder"], stages=sz["stages"], L=round(s["len"], 3), bg=sz["bg"], flip=bool(sz.get("flip")),
                v=VERSION, wh=[RW, RH, OW, OH, FPS], objs={k: OBJECTS[k] for k, _ in sz["stages"]})
    return hashlib.md5(json.dumps(blob, sort_keys=True).encode()).hexdigest()[:12]


def render_shot(s):
    """Render the shot's animation (cached by its plan) and point s['file'] at it."""
    CACHE.mkdir(parents=True, exist_ok=True)
    out = CACHE / f"sizes_{s['sizes']['ladder']}_{signature(s)}.mp4"
    s["file"] = str(out)
    if out.exists():
        return out
    cfg = _cfg(s["sizes"], s["len"])
    bg = background(cfg["bg"])
    tmp = out.with_suffix(".tmp.mp4")
    log = out.with_suffix(".log")
    with open(log, "wb") as err:
        pr = subprocess.Popen([FFMPEG, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{RW}x{RH}", "-r", str(FPS),
                               "-i", "-", "-vf", f"scale={OW}:{OH}:flags=lanczos,format=yuv420p", "-an", "-c:v", "libx264", "-crf", "12",
                               "-preset", "veryfast", str(tmp)], stdin=subprocess.PIPE, stderr=err, cwd=ROOT)
        try:
            for f in range(int(math.ceil(cfg["L"] * FPS))):
                pr.stdin.write((draw_frame(cfg, f / FPS, bg) * 255 + 0.5).astype(np.uint8).tobytes())
        finally:
            pr.stdin.close()
            code = pr.wait()
    if code != 0:
        raise RuntimeError(f"sizes render failed ({code}): {log.read_text(errors='replace')[-400:]}")
    log.unlink(missing_ok=True)
    tmp.replace(out)   # atomic: a killed render never leaves a truncated cache file
    return out


def stage_times(n, total, body, T0, P):
    """Stage start times: the body beats split evenly between n stages (stage 0 starts at frame 0)."""
    ks = [round(i * body / n) for i in range(n)] + [body]
    return ks, [0.0 if i == 0 else round(T0 + ks[i] * P, 3) for i in range(n)]


if __name__ == "__main__":
    ladder, times = sys.argv[1], [float(x) for x in sys.argv[2:]] or [1.0]
    st = LADDERS[ladder]["stages"]
    ks, starts = stage_times(len(st), 58, 50, 0.4, 0.5)
    cfg = _cfg(dict(ladder=ladder, stages=[[k, t] for k, t in zip(st, starts)], bg=1), 30.0)
    bg = background(1)
    d = ROOT / "out/sizes_preview"
    d.mkdir(parents=True, exist_ok=True)
    for t in times:
        im = Image.fromarray((draw_frame(cfg, t, bg) * 255 + 0.5).astype(np.uint8)).resize((OW, OH), Image.LANCZOS)
        im.save(d / f"{ladder}_{t:05.1f}.png")
        print(d / f"{ladder}_{t:05.1f}.png")
