"""Real TikTok sounds for the Roman montages and the narrated size ladders, chosen to fit each video (Max, 21 Dec 2026: "chose from tiktok sounds
... using the method that we use for the giftok account ... create logic to pick an audio that will fit the video").

The only approved way for an app to attach a TikTok sound is Zernio's musicSoundInfo, and it only takes tracks from TikTok's
Commercial Music Library charts (100 per country, no search). About 45 country charts together hold about 2,000. TikTok
licenses those for posts on TikTok, so the sound is ATTACHED by TikTok at posting time and never left in the uploaded file.

How a sound is chosen (score):
  1. allowed()   label data: long enough, no advert/stock/holiday/rude titles
  2. describe()  what it really sounds like: brightness, bass, how busy it is, its loudness over time, its beat
  3. likeness()  how close that is to REFERENCE, the dreamy slowed tracks Max chose for these edits
  4. build       the section whose rise lands on the video's big reveal (sound_sync), on this video's own timing
  5. mood        a tender closing line wants a calmer sound, an awe line a bigger one
  6. trend       of the sounds that fit, the ones highest on the charts now win, UK and US charts first
  7. words       Whisper listens to the exact section: rude words are out, and so are vocals it cannot check
The edit is then cut to the chosen sound's beat (compose.plan(..., sound=)).

Under a narrator (size ladders) the sound must also be instrumental and never swell over the voice: TikTok plays it at one
steady level, so it cannot dip for each line as our own mix does. The upload then carries the narrator alone, and TikTok
adds the sound UNDER_DB below them.

Measurements are kept in library/tiktok_sounds.json, so a run only measures sounds that are new on the charts.
"""
import json
import math
import os
import random
import re
import subprocess
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import requests

ROOT = Path(__file__).resolve().parent
LIB = ROOT / "library"
CACHE = LIB / "tiktok_sounds.json"        # {"at", "sounds": {clip id: label data + "m" measurements}} (committed by the workflow)
BAD = LIB / "bad_sounds.json"             # {clip id: why}: refused by TikTok, or with words we do not want
REFERENCE = LIB / "sound_reference.json"  # the dreamy pool measured the same way (make_reference)
HOME = ("GB", "IE", "US", "CA", "AU")     # charts closest to the audience
COUNTRIES = HOME + tuple("NZ DE FR NL BE SE NO DK FI PL ES PT IT BR MX AR CO CL ZA NG KE JP KR TR AE SA EG ID MY PH "
                         "TH VN SG AT CH CZ RO GR HU UA".split())
CHART_MAX_AGE_H = 20      # Zernio allows 60 calls a minute for all the bots together: read the charts once a day
KEEP_DAYS = 10            # a sound that left every chart is dropped after this
FRESH_DAYS = 3            # TikTok only takes charting sounds, so only ones seen this recently are offered
RECENT_GAP = 30           # a sound never repeats within this many posts (10 days at 3 a day)
MAX_CHECKS = 8            # sounds listened to per edit
MAX_LIKENESS = 1.4        # calibrated on 1,322 chart sounds, 21 Dec 2026: ~80 pass; past this come funk, war drums and quirky stock. Further than this from the reference is another kind of music: the bot's own track is better
MIN_CLIP_S = 24
UNDER_DB = -10.0          # a sound's level against the narrator: our own mix sat 8 to 12 dB under each spoken line (measured 22 Dec 2026)
VOLUME = (3, 60)          # TikTok's 0-100 slider under a narrator, taken as a plain multiplier
VOICE_LUFS, VOICE_PEAK = -15, -4.5       # the uploaded narrator: room for the sound TikTok adds on top (at -14/-1.5 the two together clipped)
MAX_SWELL_DB = 7.0        # under a narrator: the loudest moment against the average of the part that plays
MAX_WORDS = 6             # under a narrator: more heard than this is singing (Whisper mishears a word or two in plain instrumentals)
TREND_W = 1.5             # chart position against fit, among sounds that passed MAX_LIKENESS (22 Dec 2026: lifts the top picks from 0.10 to 0.43)
STEADY = 0.12             # beat() steadiness from which cuts follow the sound's own beat (tests/test_tiktok_sounds.py)
SR = 22050
LAG_S = 0.065             # a hit shows up in describe() this long before it is heard (it enters the end of the analysis window first)
LICENCE = "tiktok-cml"
GROQ_STT = "https://api.groq.com/openai/v1/audio/transcriptions"
# adverts, stock beds, study music, children's and holiday tracks: they share genres with the good ones
STOCK = re.compile(r"advertis|corporate|commercial|vlog|tutorial|podcast|ukulele|happy|funny|comed|kids|child|nursery|baby shark|"
                   r"birthday|wedding|cooking|coffee|cafe|jazz|bossa|christmas|santa|jingle|xmas|holiday|snowman|noel|navidad|"
                   r"halloween|new year|ramadan|\beid\b|islam|quran|nasheed|worship|gospel|jesus|christ\b|vacuum|asmr|"
                   r"white noise|rain sounds?|frequency|\bhz\b|meditation|yoga|\bspa\b|\(\d{5,}\)|sound effect|\bsfx\b|beatbox", re.I)
# right loudness and tone, wrong story for a space video: menace, news, battle, and prayers and hymns (not ours to use as a backing)
MOOD_OFF = re.compile(r"horror|suspen[sc]e|scary|haunt|creepy|thriller|tension|military|soldier|\bwar\b|battle|\bnews\b|motivation|promo(si|tion)|funk|"
                      r"allegation|scandal|crime|psalm|hymn|glorify|\bgod\b|\blord\b|altar|divine|cristo|deus|louvor|sacra|redenç|bismillah|allah|"
                      r"الله|الحمد|رعب|\bnatal\b|'tis the season|winter wonderland|star wars|spider-?man|ホラー|怪し|怖|サスペンス", re.I)
RUDE = re.compile(r"put(a|aria)\b|drug|dealing|sugar daddy|\*\*|\bsh[!i]t|bitch|\bh[o0]e|\bgun|glock|\bkill|\bsex|cocaine|\bcrack\b|"
                  r"\bweed\b|\bmafia\b|smoke|suicid|\bdie\b|murder|fuck|nigg", re.I)
BANNED = re.compile(r"\b(perc\w*|xan\w*|molly|coke|crack|weed|codeine|glock|shoot\w*|kill\w*|gun\w*|suicid\w*|nigg\w*|bitch\w*|hoes?|"
                    r"fuck\w*|pussy|dick|sex\w*|shit\w*|cocaine|smoke|slut|naked)\b", re.I)
# titles people use for this mood; a nudge only, the measurements decide
VIBE = re.compile(r"slowed|reverb|ambient|cinematic|ethereal|dream|\bspace\b|cosmic|galax|\bstars?\b|\bsky\b|moon|universe|infinit|"
                  r"float|interstellar|orbit|piano|atmospher|nostalg|memor|emotion|etern|heaven|aurora|night", re.I)
TENDER = re.compile(r"\blove\b|hold on|everyone|someone|each other|\bhome\b|same sky|beautiful|\bmum\b|\bdad\b|born|lived", re.I)
AWE = re.compile(r"\bbig\b|small|tiny|made of|just started|look what|out there|one picture|billion|million|universe|light.?year", re.I)


class NoSound(RuntimeError):
    """No attachable TikTok sound fits: the edit keeps the bot's own music."""


def _read(path, default):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return default


def _age_days(iso, now):
    return (now - datetime.fromisoformat(iso)).total_seconds() / 86400


def mark_bad(sound_id, why):
    """Remember a sound TikTok refused (or that failed the word check), so it is never tried again."""
    bad = _read(BAD, {})
    bad[str(sound_id)] = str(why)[:120]
    BAD.write_text(json.dumps(bad, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


# --------------------------------------------------------------- the charts --

def allowed(t):
    """Label data only: is this sound worth listening to?"""
    clip, name = t.get("clip") or {}, f"{t.get('name', '')} {t.get('artist', '')}"
    return bool(clip.get("id") and clip.get("previewUrl") and (clip.get("durationSec") or 0) >= MIN_CLIP_S
                and not STOCK.search(name) and not RUDE.search(name))


def trend(ranks, home=HOME, total=len(COUNTRIES)):
    """0..1, how strongly a sound is trending now, from its place on each country's chart ({country: 1..100}): mostly its best
    place where the audience is, then its best place anywhere and how many countries it charts in."""
    if not ranks:
        return 0.0
    up = {c: (101 - min(100, max(1, r))) / 100 for c, r in ranks.items()}
    return round(0.6 * max((v for c, v in up.items() if c in home), default=0) + 0.25 * max(up.values()) + 0.15 * len(up) / total, 3)


def charts(get, countries=COUNTRIES, log=print):
    """{clip id: track + the countries it charts in}. get(country) -> that chart's tracks."""
    def one(cc):
        try:
            return cc, get(cc)
        except Exception as e:                # one country failing must not lose the others
            return cc, e
    out, failed = {}, []
    with ThreadPoolExecutor(5) as ex:
        for cc, tracks in ex.map(one, countries):
            if isinstance(tracks, Exception):
                failed.append(cc)
                continue
            for i, t in enumerate(tracks, 1):
                key = str((t.get("clip") or {}).get("id") or t["id"])
                s = out.setdefault(key, dict(t, countries=[], ranks={}))
                if cc not in s["ranks"]:
                    s["countries"].append(cc)
                    s["ranks"][cc] = t.get("rank") or i
    if failed:
        log(f"[sound] charts not read: {', '.join(failed)}")
    return out


# --------------------------------------------------------------- listening --

def decode(path, seconds=90):
    from spacepipe.lib import FFMPEG
    raw = subprocess.run([str(FFMPEG), "-loglevel", "error", "-i", str(path), "-t", str(seconds), "-ac", "1", "-ar", str(SR),
                          "-f", "f32le", "-"], check=True, capture_output=True, timeout=60).stdout
    return np.frombuffer(raw, np.float32)


def describe(y):
    """What a sound is like, from its samples (plain numpy: well under a second each on a GitHub runner).
    env = loudness per half second (0..1); P, T0, R = beat length, first beat, how steady the beat is (0..1)."""
    n, hop = 2048, 512
    if len(y) < SR * 10:
        raise ValueError("under 10 s of audio")
    frames = np.lib.stride_tricks.sliding_window_view(y, n)[::hop]
    S = np.abs(np.fft.rfft(frames * np.hanning(n).astype(np.float32), axis=1)).astype(np.float32)
    f = np.fft.rfftfreq(n, 1 / SR)
    P = S ** 2
    tot = float(P.sum()) + 1e-12
    db = np.log1p(100 * S / (S.max() + 1e-9))
    flux = np.maximum(np.diff(db, axis=0), 0).mean(1)            # how much new sound arrives at each moment
    fps = SR / hop
    rms = np.sqrt((frames ** 2).mean(1))
    half = SR / 2 / hop                                          # frames per half second (not a whole number)
    env = np.array([rms[int(i * half):int((i + 1) * half)].mean() for i in range(int(len(rms) / half))])
    env = env / (env.max() + 1e-9)
    per, t0, steady = beat(flux, fps)
    return dict(dur=round(len(y) / SR, 1), loud=round(float(20 * np.log10(np.sqrt((y ** 2).mean()) + 1e-9)), 1),
                bright=round(math.log2(float((P @ f).sum()) / tot + 1), 2),              # centre of the sound, in octaves
                bass=round(float(P[:, f < 150].sum()) / tot, 3),
                sharp=round(math.log10(float(P[:, f > 5000].sum()) / tot + 1e-5), 2),    # hiss, cymbals, harsh synths
                busy=round(float(flux.mean() / (db.mean() + 1e-9)), 3),                  # drums and fast playing
                punch=round(float(np.percentile(flux, 98) / (np.median(flux) + 1e-6)), 2),
                move=round(float(env.std()), 3), env=[round(float(x), 2) for x in env], P=per, T0=t0, R=steady)


def beat(flux, fps):
    """(beat length, first beat, steadiness): the 0.41-0.62 s grid the note starts agree with most."""
    x = flux - flux.mean()
    t = (np.arange(len(x)) + 1) / fps + LAG_S
    pers = np.arange(0.41, 0.6201, 0.001)
    z = np.exp(-2j * np.pi * t[None, :] / pers[:, None]) @ x / (np.abs(x).sum() + 1e-9)
    i = int(np.argmax(np.abs(z)))
    per = float(pers[i])
    t0 = float((-np.angle(z[i]) % (2 * np.pi)) / (2 * np.pi) * per)
    while t0 < 0.6:
        t0 += per
    return round(per, 4), round(t0, 3), round(float(abs(z[i])), 3)


def fetch(url, path):
    r = requests.get(url, timeout=25)
    r.raise_for_status()
    Path(path).write_bytes(r.content)
    return path


def measure(url):
    """describe() of a sound's preview (the exact clip TikTok plays), or None when it cannot be read."""
    try:
        with tempfile.TemporaryDirectory() as d:
            return describe(decode(fetch(url, Path(d) / "s.audio")))
    except (requests.RequestException, subprocess.SubprocessError, ValueError, OSError):
        return None


def refresh(get, seconds=240, workers=None, log=print, now=None):
    """Read the charts (once a day) and measure the sounds that are new. Returns {clip id: sound}."""
    now = now or datetime.now(timezone.utc)
    data = _read(CACHE, {"at": None, "sounds": {}})
    sounds = data["sounds"]
    if not data["at"] or _age_days(data["at"], now) * 24 >= CHART_MAX_AGE_H:
        found = charts(get, log=log)
        if found:
            stamp = now.isoformat(timespec="minutes")
            for k, t in found.items():
                if allowed(t):
                    sounds.setdefault(k, {}).update(id=k, name=t["name"], artist=t["artist"], genres=t.get("genres") or [],
                                                    url=t["clip"]["previewUrl"], countries=t["countries"], trend=trend(t["ranks"]), seen=stamp)
            data["sounds"] = sounds = {k: s for k, s in sounds.items() if _age_days(s["seen"], now) <= KEEP_DAYS}
            if len({c for t in found.values() for c in t["countries"]}) >= len(COUNTRIES) / 2:   # mostly failed: ask again next run
                data["at"] = stamp
    todo = [s for s in sounds.values() if "m" not in s]
    todo.sort(key=lambda s: -(2 * bool(set(s["countries"]) & set(HOME)) + bool(VIBE.search(f"{s['name']} {s['artist']}"))))
    start, step = time.monotonic(), 4 * (workers or os.cpu_count() or 2)
    if todo:
        with ProcessPoolExecutor(workers) as ex:
            for i in range(0, len(todo), step):
                if time.monotonic() - start > seconds:
                    break
                part = todo[i:i + step]
                for s, m in zip(part, ex.map(measure, [s["url"] for s in part])):
                    s["m"] = m
    CACHE.write_text(_dump(data), encoding="utf-8")
    log(f"[sound] {len(sounds)} chart sounds, {sum(bool(s.get('m')) for s in sounds.values())} measured, "
        f"{sum('m' not in s for s in sounds.values())} left for next time")
    return sounds


def _dump(data):
    """One sound per line, so the daily commit only touches the lines that changed."""
    body = ",\n".join(f"{json.dumps(k)}: {json.dumps(v, ensure_ascii=False, separators=(',', ':'))}"
                      for k, v in sorted(data["sounds"].items()))
    return '{"at": ' + json.dumps(data["at"]) + ', "sounds": {\n' + body + "\n}}\n"


# --------------------------------------------------------------- the choice --

FEATURES = {"bright": 1.0, "bass": 0.5, "sharp": 1.0, "busy": 1.5, "punch": 1.0, "move": 0.5}   # weight of each in likeness()


def make_reference(files):
    """The middle and spread of each measurement over the tracks Max already chose for this mood."""
    ms = [describe(decode(f)) for f in files]
    ref = {}
    for k in FEATURES:
        v = np.array([m[k] for m in ms])
        ref[k] = dict(mid=round(float(np.median(v)), 3), spread=round(max(float(v.std()), 0.15 * abs(float(np.median(v))), 0.02), 3))
    return ref


def likeness(m, ref):
    """0 = just like the reference tracks, 1 = about as far as they are from each other, 3+ = another kind of music."""
    d = [w * ((m[k] - ref[k]["mid"]) / ref[k]["spread"]) ** 2 for k, w in FEATURES.items()]
    return math.sqrt(sum(d) / sum(FEATURES.values()))


def mood(plan):
    """-1 tender .. +1 awe, from the words on the video."""
    text = " ".join([plan.get("hook") or ""] + [t["text"] for t in plan.get("texts", [])])
    a, b = len(AWE.findall(text)), len(TENDER.findall(text))
    return (a - b) / (a + b) if a + b else 0.0


def timing(plan):
    """(length, moment of the reveal) of the edit in seconds: the reveal is where its last, longest shot starts, or the beat
    the plan names (a size ladder is one shot whose last stage is the reveal)."""
    P, T0 = plan["P"], plan["T0"]
    end = plan["total_beats"]
    return T0 + end * P, T0 + plan.get("reveal_k", end - plan["shots"][-1]["beats"]) * P


def part_level(m, start, length):
    """(RMS dB, how far its loudest half second is above that) of the part of a sound that plays."""
    env = np.asarray(m["env"], float)
    part = env[int(start * 2):int(math.ceil((start + length) * 2))]
    rms = lambda x: math.sqrt(float(np.mean(x ** 2))) + 1e-9
    return m["loud"] + 20 * math.log10(rms(part) / rms(env)), 20 * math.log10((float(part.max()) + 1e-9) / rms(part))


def build(m, length, reveal):
    """How well the sound's best section rises into the reveal (about -0.5 .. 1)."""
    import sound_sync
    best = sound_sync.best_starts(np.repeat(np.asarray(m["env"], float), 2), length + 1, reveal, top=1)   # half seconds -> its 0.25 s
    return best[0][1] if best else None


def score(s, plan, ref):
    """Higher fits better; None = cannot be used on this video."""
    m = s.get("m")
    if not m:
        return None
    length, reveal = timing(plan)
    if m["dur"] < length + 2.5:
        return None
    far = likeness(m, ref)
    if far > MAX_LIKENESS:
        return None
    rise = build(m, length, reveal)
    if rise is None:
        return None
    lively = (m["busy"] - ref["busy"]["mid"]) / ref["busy"]["spread"]
    return (-far + 1.2 * rise + 0.25 * mood(plan) * max(-2.0, min(2.0, lively))
            + TREND_W * s.get("trend", 0) + 0.15 * bool(VIBE.search(f"{s['name']} {s['artist']}")))


def ranked(sounds, plan, ref, skip=(), now=None):
    """[(score, sound)] best first, without sounds that are stale, refused or used recently."""
    now = now or datetime.now(timezone.utc)
    skip = set(map(str, skip)) | set(_read(BAD, {}))
    out = []
    for k, s in sounds.items():
        if k in skip or MOOD_OFF.search(f"{s['name']} {s['artist']}") or _age_days(s["seen"], now) > FRESH_DAYS:
            continue
        v = score(s, plan, ref)
        if v is not None:
            out.append((v, s))
    return sorted(out, key=lambda x: (-x[0], x[1]["id"]))


def recent_ids(gate_log):
    return [e["sound"] for e in gate_log if e.get("sound")][-RECENT_GAP:]


def words(path):
    """(text, language) heard by Groq Whisper. Raises NoSound when it cannot listen: an unchecked sound is never used."""
    key = os.environ.get("GROQ_API_KEY", "")
    if not key:
        raise NoSound("no GROQ_API_KEY, so the words cannot be checked")
    for attempt in range(3):
        try:
            with open(path, "rb") as fh:
                r = requests.post(GROQ_STT, headers={"Authorization": f"Bearer {key}"}, files={"file": ("s.m4a", fh)},
                                  data={"model": "whisper-large-v3-turbo", "response_format": "verbose_json", "temperature": "0"}, timeout=120)
        except requests.RequestException:
            continue
        if r.status_code == 429:
            time.sleep(20 * (attempt + 1))
            continue
        if r.ok:
            j = r.json()
            return j.get("text", ""), j.get("language", "")
        break
    raise NoSound("Whisper could not check the words")


def word_problem(text, language):
    """Why a section's words rule it out, or None. Whisper hears a few words in plain instrumentals, so those pass."""
    bad = BANNED.findall(text) + re.findall(r"\w*\*{2,}\w*", text)
    if bad:
        return f"banned words {bad[:3]}"
    if len(re.findall(r"\w+", text)) > 6 and (language or "").lower() not in ("english", "en"):
        return f"vocals in {language or 'an unknown language'} cannot be checked"
    return None


def as_track(s, path):
    """The chosen sound in the shape compose expects of a music track."""
    m = s["m"]
    steady = m["R"] >= STEADY
    return dict(file=str(Path(path).resolve()), title=f"{s['artist']} - {s['name']}", dur=m["dur"], R=m["R"],
                mode="beat" if steady else "ambient", P=m["P"] if steady else 0.5, T0=m["T0"] if steady else 0.6,
                credit="", sound_id=s["id"], licence=LICENCE)


def pick(plan, replan, sounds, workdir, skip=(), ref=None, log=print, listen=None, now=None):
    """The same edit cut to the best-fitting sound. replan(track) -> plan. The words are checked on the exact section the new
    plan plays, because a different beat moves the start. Raises NoSound."""
    from spacepipe.lib import FFMPEG
    ref = ref or _read(REFERENCE, None)
    if not ref:
        raise NoSound("no sound_reference.json")
    order = ranked(sounds, plan, ref, skip, now)
    log(f"[sound] {len(order)} of {len(sounds)} sounds fit this edit (mood {mood(plan):+.1f})")
    narrated = bool(plan.get("narrate"))
    top = order[:MAX_CHECKS * (2 if narrated else 1)]      # many are songs, and a narrated edit needs an instrumental
    # near-equal fits take turns, so one chart topper is not on every edit the day it arrives
    rng = random.Random(f"{plan['seed']}/sound")
    top.sort(key=lambda x: -(x[0] + rng.uniform(0, 0.25)))
    os.makedirs(workdir, exist_ok=True)
    for v, s in top:
        name = f"{s['artist']} - {s['name']}"
        raw, cut = Path(workdir) / f"cml_{s['id']}.audio", Path(workdir) / f"cml_{s['id']}.m4a"
        try:
            fetch(s["url"], raw)
            new = replan(as_track(s, raw))
            tr, (length, _) = new["music"], timing(new)
            new["sound_db"], swell = part_level(s["m"], tr["start"], length)
            if narrated and swell > MAX_SWELL_DB:
                log(f"[sound] skip {name}: swells {swell:.0f} dB, over the narrator")
                continue
            subprocess.run([str(FFMPEG), "-y", "-loglevel", "error", "-ss", f"{tr['start']:.3f}", "-t", f"{length:.2f}", "-i", str(raw), "-vn",
                            "-ac", "1", "-ar", "16000", "-b:a", "48k", str(cut)], check=True, capture_output=True, timeout=60)
        except (requests.RequestException, subprocess.SubprocessError, OSError, AssertionError, ValueError) as e:
            log(f"[sound] skip {name}: {type(e).__name__}")
            continue
        text, language = (listen or words)(cut)
        why = word_problem(text, language)
        if why:
            log(f"[sound] skip {name}: {why}")
            mark_bad(s["id"], f"{name}: {why}")
            continue
        if narrated and len(re.findall(r"\w+", text)) > MAX_WORDS:
            log(f"[sound] skip {name}: singing under the narrator")        # still fine for a montage, so not marked bad
            continue
        log(f"[sound] {name} (fit {v:.2f}, {tr['mode']}, from {tr['start']:.1f}s, charts {','.join(s['countries'][:5])})")
        return new
    raise NoSound(f"none of {len(top)} fitting sounds passed the checks")


def silent_copy(video, out):
    """The edit with a silent audio track: what gets uploaded. The sound itself may only come from TikTok's own copy."""
    from spacepipe.lib import FFMPEG
    subprocess.run([str(FFMPEG), "-y", "-loglevel", "error", "-i", str(video), "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-map", "0:v",
                    "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "64k", "-shortest", "-movflags", "+faststart", str(out)],
                   check=True, capture_output=True, timeout=180)
    return Path(out)


def spoken(plan):
    """[(start, end)] of the narrator's lines, empty when the edit has no voice."""
    return [(c["t0"], c["t1"]) for c in (plan.get("narration") or {}).get("cues") or []]


def voice_db(path, spans):
    """RMS of the spoken parts only: the pauses would make the narrator look quieter than they are."""
    y = decode(path)
    return float(20 * np.log10(np.sqrt(np.mean(np.concatenate([y[int(a * SR):int(b * SR)] for a, b in spans]) ** 2)) + 1e-9))


def under_gain(plan):
    """What to multiply the sound by in our own mix so it sits UNDER_DB below the narrator: the gate then hears what viewers will."""
    return 10 ** ((voice_db(plan["narration"]["file"], spoken(plan)) + UNDER_DB - plan["sound_db"]) / 20)


def voice_copy(video, plan, out):
    """The approved pictures with the narrator alone: what gets uploaded. Same de-esser as narration_mix()."""
    import audio_norm
    from spacepipe import render
    from spacepipe.lib import FFMPEG
    raw = Path(out).with_suffix(".voice.mp4")
    subprocess.run([str(FFMPEG), "-y", "-loglevel", "error", "-i", str(video), "-i", plan["narration"]["file"], "-map", "0:v", "-map", "1:a",
                    "-af", f"aresample=48000,{render.DEESS},apad", "-ac", "2", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                    "-t", f"{timing(plan)[0]:.2f}", str(raw)], check=True, capture_output=True, timeout=180)
    try:
        audio_norm.normalize(str(raw), str(out), target=VOICE_LUFS, tp=VOICE_PEAK, keep_video=True, ffmpeg=FFMPEG, log=print)
    finally:
        raw.unlink(missing_ok=True)
    return Path(out)


def upload_copy(video, plan, out):
    """(file to upload, tiktokSettings) of a finished edit: the narrator alone with the sound under them, or silence with the
    sound on its own."""
    length, _ = timing(plan)
    if not spoken(plan):
        return silent_copy(video, out), settings(plan["music"], length)
    copy = voice_copy(video, plan, out)
    vol = 100 * 10 ** ((voice_db(copy, spoken(plan)) + UNDER_DB - plan["sound_db"]) / 20)
    vol = int(round(min(VOLUME[1], max(VOLUME[0], vol))))
    s = settings(plan["music"], length)
    s["musicSoundInfo"]["musicSoundVolume"] = vol
    return copy, dict(s, videoOriginalSoundVolume=100)


def settings(track, seconds):
    """The tiktokSettings that attach the sound; the uploaded file's own (silent) audio is off."""
    ms = int(round(float(track.get("start") or 0) * 1000))
    return {"musicSoundInfo": {"musicSoundId": track["sound_id"], "musicSoundVolume": 100, "musicSoundStart": ms,
                               "musicSoundEnd": ms + int(round(seconds * 1000))},
            "videoOriginalSoundVolume": 0}
