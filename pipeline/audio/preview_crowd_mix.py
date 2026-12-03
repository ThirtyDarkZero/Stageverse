"""Listen before you build: a stereo preview of the crowd under the real show, mixed the way the stadium plays it.

  python pipeline/audio/preview_crowd_mix.py --songs-dir "<folder with the song WAVs>" --out preview.wav
         [--setlist content/choreo/arizona_rae/setlist.json] [--clips walkin,open,changeover,finale,concourse]

Uses the same cue list as Unreal (unreal/Scripts/sv_crowd_sound.py) and the same playback volumes
(crowd_sounds.json): the 4 show emitters are panned round the listener (front-left, front-right, behind, the floor in
front), the bowl chatter sits under everything, the music plays from the PA in front. The listener is in a lower-bowl
seat. Clips:
  walkin      20 s of the house before the show
  open        the lights go down and the first song starts (first 35 s)
  changeover  the breakdown clap-along, the pyro WOAH, the end of song 1, the roar, and song 2 starting
  finale      the last chorus, the end of the show and the ovation
  concourse   20 s on the concourse (no show)
Song files are matched to the setlist by the song's name.
"""
import argparse
import os
import re
import subprocess
import sys
import wave

import numpy as np
from scipy import signal

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(REPO, "unreal/Scripts"))
import sv_crowd_sound as cs  # noqa: E402

SR = 48000
# emitter -> (left gain, right gain, delay ms, low-pass Hz): front-left low, front-right low, upper behind, floor ahead
PAN = [(0.95, 0.35, 3.0, 16000), (0.35, 0.95, 5.0, 16000), (0.6, 0.6, 12.0, 9000), (0.7, 0.7, 8.0, 12000)]
MUSIC_DB = -2.0       # the PA, relative to the WAV


def read_wav(path):
    with wave.open(path) as w:
        sr, ch, sw = w.getframerate(), w.getnchannels(), w.getsampwidth()
        raw = w.readframes(w.getnframes())
    if sw == 2:
        x = np.frombuffer(raw, "<i2").astype(np.float32) / 32768
    elif sw == 3:
        b = np.frombuffer(raw, np.uint8).reshape(-1, 3)
        x = ((b[:, 0].astype(np.int32) | (b[:, 1].astype(np.int32) << 8) | (b[:, 2].astype(np.int32) << 16)) << 8 >> 8)
        x = x.astype(np.float32) / 8388608
    else:
        x = np.frombuffer(raw, "<i4").astype(np.float32) / 2147483648
    x = x.reshape(-1, ch)
    if ch == 1:
        x = np.repeat(x, 2, axis=1)
    if sr != SR:
        x = signal.resample_poly(x, SR, sr, axis=0).astype(np.float32)
    return x[:, :2]


def find_song(folder, name):
    key = re.sub(r"[^a-z]", "", name.lower().split("(")[0])
    for f in os.listdir(folder):
        if f.lower().endswith(".wav") and re.sub(r"[^a-z]", "", f.lower()).startswith(key[:10]):
            return os.path.join(folder, f)
    raise FileNotFoundError(f"no WAV for {name} in {folder}")


def render(t0_ms, t1_ms, songs, songs_dir, man, by_kind, crowd=True, music=True, walla=True):
    n = int((t1_ms - t0_ms) / 1000 * SR)
    out = np.zeros((n, 2), np.float32)
    src = cs.SRC
    cache = {}

    def snd(name):
        if name not in cache:
            e = man["sounds"][name]
            x = read_wav(os.path.join(src, e["file"]))[:, 0] * float(e["volume"])
            cache[name] = x
        return cache[name]

    def put(x, at_ms, gl, gr, delay_ms=0.0, loop=False):
        i0 = int((at_ms + delay_ms - t0_ms) / 1000 * SR)
        if loop:
            k = np.arange(n) - i0
            v = x[np.mod(k, len(x))]
            out[:, 0] += v * gl
            out[:, 1] += v * gr
            return
        a, b = max(0, i0), min(n, i0 + len(x))
        if b <= a:
            return
        seg = x[a - i0:b - i0]
        out[a:b, 0] += seg * gl
        out[a:b, 1] += seg * gr

    if music:
        g = 10 ** (MUSIC_DB / 20)
        for plan, off in songs:
            x = read_wav(find_song(songs_dir, plan["song"]))
            i0 = int((off - t0_ms) / 1000 * SR)
            a, b = max(0, i0), min(n, i0 + len(x))
            if b > a:
                out[a:b] += x[a - i0:b - i0] * g
    if walla:   # the two nearest chatter blocks (they are attenuated a little at seat distance)
        w = by_kind.get("walla_bowl", [])
        for j, (gl, gr) in enumerate(((0.8, 0.45), (0.45, 0.8))):
            if j < len(w):
                put(snd(w[j]["name"]), t0_ms - 7000 * j, gl * 0.7, gr * 0.7, loop=True)
    if crowd:
        plan, _ = cs.emitter_plan(songs, by_kind, 4)
        for i, rows in enumerate(plan):
            gl, gr, dly, lp = PAN[i]
            for kind, a, b, name, _ in rows:
                if b < t0_ms or a > t1_ms:
                    continue
                x = snd(name)[: int((b - a) / 1000 * SR)]
                if lp < 16000:
                    x = signal.sosfilt(signal.butter(2, lp / (SR / 2), output="sos"), x)
                put(x, a, gl, gr, dly)
    return out


CLIPS = {"walkin": None, "open": None, "changeover": None, "finale": None, "concourse": None}


def clip_ranges(songs):
    beds, events, claps, end = cs.cue_list(songs)
    s1_end = songs[0][1] + songs[0][0]["sections"][-1]["endMs"]
    clap0 = claps[0][0] if claps else s1_end - 40000
    return {"open": (0, 35000), "changeover": (clap0 - 4000, songs[1][1] + 22000 if len(songs) > 1 else s1_end + 15000),
            "finale": (end - 30000, end + 32000)}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--setlist", default=os.path.join(REPO, "content/choreo/arizona_rae/setlist.json"))
    ap.add_argument("--songs-dir", required=True)
    ap.add_argument("--out", required=True, help=".wav; a .m4a / .mp3 next to it too when ffmpeg is present")
    ap.add_argument("--clips", default="walkin,open,changeover,finale,concourse")
    a = ap.parse_args()
    songs, title = cs.songs_from_setlist(a.setlist)
    man, by_kind = cs.library()
    rng = clip_ranges(songs)
    parts, notes, t = [], [], 0.0
    gap = np.zeros((int(1.2 * SR), 2), np.float32)
    for c in [x.strip() for x in a.clips.split(",") if x.strip()]:
        if c == "walkin":
            y = render(-60000, -40000, songs, a.songs_dir, man, by_kind, crowd=False, music=False)
        elif c == "concourse":
            w = by_kind.get("walla_concourse", [])
            y = np.zeros((20 * SR, 2), np.float32)
            for j, (gl, gr) in enumerate(((0.9, 0.5), (0.5, 0.9))):
                x = read_wav(os.path.join(cs.SRC, man["sounds"][w[j]["name"]]["file"]))[:, 0] * man["sounds"][w[j]["name"]]["volume"]
                x = np.resize(x[j * 5 * SR:], 20 * SR)
                y[:, 0] += x * gl
                y[:, 1] += x * gr
            # the bowl through the walls: the opening of the show, muffled
            far = render(0, 20000, songs, a.songs_dir, man, by_kind, walla=False)
            far = signal.sosfilt(signal.butter(2, 700 / (SR / 2), output="sos"), far, axis=0) * 0.18
            y += far.astype(np.float32)
        else:
            y = render(*rng[c], songs, a.songs_dir, man, by_kind)
        fade = int(0.4 * SR)
        y[:fade] *= np.linspace(0, 1, fade)[:, None]
        y[-fade:] *= np.linspace(1, 0, fade)[:, None]
        notes.append(f"{t:6.1f}s  {c}")
        parts += [y, gap]
        t += (len(y) + len(gap)) / SR
    mix = np.concatenate(parts)
    pk = np.max(np.abs(mix))
    if pk > 0.98:
        mix *= 0.98 / pk
    pcm = (mix * 32767).astype("<i2")
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with wave.open(a.out, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    print("\n".join(notes))
    base = os.path.splitext(a.out)[0]
    try:
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", a.out, "-c:a", "aac", "-b:a", "192k", base + ".m4a"],
                       check=True)
        print(f"-> {base}.m4a")
    except Exception as exc:
        print(f"(no m4a: {exc})")
    print(f"-> {a.out}")


if __name__ == "__main__":
    main()
