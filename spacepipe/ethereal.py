"""Build the 'ethereal' music pool: calm CC BY tracks by Kevin MacLeod, re-made as slowed + reverb edits (the dreamy sound of
the TikTok space niche, without using anyone's copyrighted song).

Each source: first CLIP_S seconds -> slowed to SPEED (pitch drops with it, like the classic 'slowed' edits) -> soft lowpass ->
a long synthetic hall reverb (decaying stereo noise impulse, convolved with afir) mixed under the dry signal -> fades.
Output: music/ethereal/eth_<Stem>.mp3. CC BY 4.0 allows adaptations with credit and a note of the change; music.usable() adds
'(slowed + reverb edit)' to these credits.

Run locally once (outputs are committed):  py -m spacepipe.ethereal
"""
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np

from .lib import FFMPEG, FFPROBE, ROOT

OUT = ROOT / "music/ethereal"
SPEED = 0.85
CLIP_S = 150          # source seconds kept (-> ~176 s after slowing)
RT60 = 4.2            # reverb tail length (s)
PREDELAY = 0.035
WET, DRY = 0.55, 0.75
SOURCES = {   # stem -> source file (raw/music_dl = incompetech downloads, not committed; music/pool = committed)
    "Frozen_Star": "raw/music_dl/Frozen_Star.mp3",
    "Infinite_Perspective": "raw/music_dl/Infinite_Perspective.mp3",
    "Ethereal_Relaxation": "raw/music_dl/Ethereal_Relaxation.mp3",
    "Floating_Cities": "raw/music_dl/Floating_Cities.mp3",
    "Meditation_Impromptu_02": "raw/music_dl/Meditation_Impromptu_02.mp3",
    "Dreamer": "raw/music_dl/Dreamer.mp3",
    "Peace_of_Mind": "raw/music_dl/Peace_of_Mind.mp3",
    "Clean_Soul": "raw/music_dl/Clean_Soul.mp3",
    "Bathed_in_the_Light": "raw/music_dl/Bathed_in_the_Light.mp3",
    "Healing": "raw/music_dl/Healing.mp3",
    "Fluidscape": "raw/music_dl/Fluidscape.mp3",
    "Dreamy_Flashback": "raw/music_dl/Dreamy_Flashback.mp3",
    "Dreams_Become_Real": "music/pool/Dreams_Become_Real.mp3",
    "Eternal_Hope": "music/pool/Eternal_Hope.mp3",
    "Windswept": "music/pool/Windswept.mp3",
    "Echoes_of_Time_v2": "music/pool/Echoes_of_Time_v2.mp3",
}


def impulse(path, sr=44100, seed=7):
    """Stereo hall impulse: pre-delay, then decorrelated noise with an exponential decay that also darkens over time."""
    rng = np.random.default_rng(seed)
    n = int(sr * (RT60 + PREDELAY))
    t = np.arange(n) / sr
    out = np.zeros((n, 2))
    for c in range(2):
        x = rng.standard_normal(n)
        # darken the tail: a one-pole lowpass whose smoothing grows with time (bright early reflections, soft late tail)
        a = np.clip(0.15 + 0.8 * t / RT60, 0, 0.95)
        y = np.empty(n)
        acc = 0.0
        for i in range(n):
            acc = a[i] * acc + (1 - a[i]) * x[i]
            y[i] = acc
        out[:, c] = y * np.exp(-6.9 * t / RT60)
    out[t < PREDELAY] = 0
    out /= np.abs(out).max()
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((out * 32000).astype("<i2").tobytes())
    return path


def rate(f):
    r = subprocess.run([FFPROBE, "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=sample_rate", "-of", "csv=p=0",
                        str(f)], capture_output=True, text=True)
    return int(r.stdout.strip())


def build(stem, src, ir):
    sr = rate(src)
    out = OUT / f"eth_{stem}.mp3"
    L = CLIP_S / SPEED
    fc = (f"[0:a]atrim=0:{CLIP_S},aformat=channel_layouts=stereo,asetrate={sr}*{SPEED},aresample=44100,"
          f"lowpass=f=9500:p=1,asplit[d][r];[r][1:a]afir=dry=0:wet=1:irnorm=1[w];"
          f"[d]volume={DRY}[dd];[w]volume={WET},apad=pad_dur={RT60}[ww];"
          f"[dd][ww]amix=inputs=2:normalize=0:duration=first,"
          # level every edit to one gentle, even bed (quiet piano passages lifted, so the gate's 2 s silence rule and the
          # final -14 LUFS linear loudnorm both have an easy job)
          f"acompressor=threshold=0.05:ratio=2.5:attack=80:release=1200,loudnorm=I=-16:TP=-1.5:LRA=6,aresample=44100,"
          f"afade=t=in:d=1.5,afade=t=out:st={L - 4:.2f}:d=4[o]")
    subprocess.run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-i", str(src), "-i", str(ir), "-filter_complex", fc,
                    "-map", "[o]", "-ar", "44100", "-c:a", "libmp3lame", "-b:a", "160k", str(out)], check=True)
    return out


def main(only=None):
    OUT.mkdir(parents=True, exist_ok=True)
    ir = impulse(OUT.parent / "_hall_ir.wav")
    try:
        for stem, rel in SOURCES.items():
            if only and stem not in only:
                continue
            src = ROOT / rel
            if not src.exists():
                print("missing", rel)
                continue
            print("built", build(stem, src, ir).name, flush=True)
    finally:
        ir.unlink(missing_ok=True)


if __name__ == "__main__":
    main(set(sys.argv[1:]) or None)
