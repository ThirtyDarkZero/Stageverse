"""Analyse a song into analysis/beats.json (schema/beats.v1.schema.json): tempo, beats, bar downbeats,
phrase-aligned sections with labels and energy, and a loudness envelope.

A lightweight CPU stand-in for the GPU analysis stage (librosa). Sections are found on 8-bar phrase
boundaries (how pop records and choreographers count), then labelled from loudness and repetition:
the loudest repeated material is the chorus, quiet edges are intro/outro, the lift before a chorus is a
prechorus, a quiet late section is a bridge/breakdown.

    python pipeline/tools/analyze_song.py --audio song.wav --out beats.json [--report report.txt]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import librosa
import numpy as np


def analyse(path: Path, sr: int = 22050, hint: float | None = None) -> dict:
    y, sr = librosa.load(str(path), sr=sr, mono=True)
    dur = len(y) / sr
    onset = librosa.onset.onset_strength(y=y, sr=sr)
    tempo, beat_frames = librosa.beat.beat_track(onset_envelope=onset, sr=sr, tightness=120)
    tempo = float(np.atleast_1d(tempo)[0])
    if hint:  # the producer's own tempo (often in the file name): track the beat near it
        tempo2, beat_frames = librosa.beat.beat_track(onset_envelope=onset, sr=sr, bpm=hint, tightness=400)
        tempo = hint
    elif tempo < 80:  # pop/dance records: count the faster pulse
        tempo *= 2
        tempo2, beat_frames = librosa.beat.beat_track(onset_envelope=onset, sr=sr, bpm=tempo, tightness=200)
    beat_t = librosa.frames_to_time(beat_frames, sr=sr)
    # tempo from a straight-line fit through all beats (beat times are quantised to ~23 ms frames, so a median
    # interval is biased; the fit is not)
    bpm = float(60.0 / np.polyfit(np.arange(len(beat_t)), beat_t, 1)[0])

    # downbeat phase: the beat position (0-3) whose beats carry the most low-end onset
    low = librosa.onset.onset_strength(y=y, sr=sr, fmax=200)
    strength = low[np.clip(beat_frames, 0, len(low) - 1)]
    phase = int(np.argmax([strength[p::4].mean() for p in range(4)]))
    downbeats = beat_t[phase::4]

    # loudness
    rms = librosa.feature.rms(y=y, hop_length=512)[0]
    rms_t = librosa.frames_to_time(np.arange(len(rms)), sr=sr, hop_length=512)
    db = librosa.amplitude_to_db(rms, ref=np.max)
    loud = np.clip((db + 40) / 40, 0, 1)

    # phrase boundaries every 8 bars (32 beats) from the first downbeat, then merge phrases that sound alike
    phrase_starts = list(downbeats[::8])
    if phrase_starts[0] > 0.5:
        phrase_starts = [0.0] + phrase_starts
    bounds = phrase_starts + [dur]
    chroma = librosa.feature.chroma_cqt(y=y, sr=sr)
    mfcc = librosa.feature.mfcc(y=y, sr=sr, n_mfcc=13)
    ft = librosa.frames_to_time(np.arange(chroma.shape[1]), sr=sr)
    phrases = []
    for s, e in zip(bounds[:-1], bounds[1:]):
        if e - s < 2:
            continue
        m = (ft >= s) & (ft < e)
        r = (rms_t >= s) & (rms_t < e)
        vec = np.concatenate([chroma[:, m].mean(1), mfcc[1:, m].mean(1) / 50])
        phrases.append({"start": s, "end": e, "energy": float(loud[r].mean()), "vec": vec})
    E = np.array([p["energy"] for p in phrases])
    en = (E - E.min()) / max(E.max() - E.min(), 1e-6)
    V = np.stack([p["vec"] for p in phrases])
    V = (V - V.mean(0)) / (V.std(0) + 1e-6)
    sim = V @ V.T / V.shape[1]
    n = len(phrases)
    labels = ["verse"] * n
    for i in range(n):
        repeated = sum(1 for j in range(n) if j != i and sim[i, j] > 0.5)
        if en[i] > 0.72 and repeated >= 1:
            labels[i] = "chorus"
        elif en[i] > 0.8:
            labels[i] = "chorus"
    if en[0] < 0.6:
        labels[0] = "intro"
    if en[-1] < 0.6 or phrases[-1]["end"] - phrases[-1]["start"] < 8:
        labels[-1] = "outro"
    for i in range(1, n - 1):
        if labels[i] == "verse" and labels[i + 1] == "chorus" and en[i] > en[i - 1] + 0.05:
            labels[i] = "prechorus"
        if labels[i] == "verse" and i > n * 0.55 and en[i] < 0.45 and "chorus" in labels[:i]:
            labels[i] = "bridge"
    # merge neighbours with the same label
    sections = []
    for p, lab, e in zip(phrases, labels, en):
        if sections and sections[-1]["label"] == lab:
            s = sections[-1]
            s["endMs"] = int(p["end"] * 1000)
            s["_e"].append(e)
        else:
            sections.append({"label": lab, "startMs": int(p["start"] * 1000), "endMs": int(p["end"] * 1000), "_e": [e]})
    for s in sections:
        s["energy"] = round(float(np.mean(s.pop("_e"))), 3)
    sections[0]["startMs"] = 0
    sections[-1]["endMs"] = int(dur * 1000)

    hop = 50
    env_t = np.arange(0, dur, hop / 1000)
    env = np.interp(env_t, rms_t, loud)
    return {
        "schemaVersion": 1,
        "analyzer": f"stageverse analyze_song (librosa {librosa.__version__})",
        "bpm": round(bpm, 2),
        "beats": [int(t * 1000) for t in beat_t],
        "downbeats": [int(t * 1000) for t in downbeats],
        "sections": sections,
        "energy": {"hopMs": hop, "values": [round(float(v), 3) for v in env]},
    }


def report(doc: dict) -> str:
    lines = [f"BPM {doc['bpm']}  beats {len(doc['beats'])}  bars {len(doc['downbeats'])}"]
    beat_ms = 60000 / doc["bpm"]
    for s in doc["sections"]:
        bars = round((s["endMs"] - s["startMs"]) / beat_ms / 4)
        lines.append(f"{s['startMs'] / 1000:7.1f}-{s['endMs'] / 1000:7.1f}s  {s['label']:10s} {bars:3d} bars  energy {s['energy']:.2f}")
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--audio", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--report", type=Path)
    ap.add_argument("--bpm", type=float, help="the song's known tempo, when the estimate lands on a wrong multiple")
    a = ap.parse_args()
    doc = analyse(a.audio, hint=a.bpm)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(doc) + "\n")
    rep = report(doc)
    print(rep)
    if a.report:
        a.report.write_text(rep + "\n")


if __name__ == "__main__":
    main()
