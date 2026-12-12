"""StageVerse video-to-dance: one dance video in, Unreal-ready moves for Arizona Rae and the dancers out.

    python pipeline/mocap/video_to_moves.py --video class.mp4 --start 18.5 --duration 10 --name Telephone \
        --gem <GEM-X checkout with weights/ and assets/soma> --gem-python <its venv python> \
        --blender-python <python with bpy 5> [--style pop --energy 4 --tags chorus hook] [--cache <dir>] [--device cpu]

Steps (each skipped if its output already exists in --work):
1. NVIDIA GEM-X motion-video: tracks the biggest dancer in the clip and predicts her 3D body motion (SOMA skeleton,
   world-grounded, foot contact cleaned up), 30 fps. CPU works (about 2.5 min per second of video on 4 cores).
2. gemx_to_npz.py: SOMA joint transforms per frame.
3. mocap_to_clip.py: rotation retarget onto SK_ArizonaRae_UE4 (A_ArizonaRae_<Name>.fbx) and the scanned dancers' rig
   (A_Dancer_<Name>.fbx), the same way as the Mixamo moves.
4. clips.json (both folders) and content/choreo/moves.json get the move with its own beat, so make_routines.py can
   use it.

Licences: GEM-X code Apache-2.0; weights NVIDIA Open Model License (commercial use allowed; if the model itself is
ever shipped, include the licence and "Licensed by NVIDIA Corporation under the NVIDIA Open Model License").
SOMA-X Apache-2.0. Only capture dancers whose moves we have permission to use.
"""
from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
RIGS = {
    "A_ArizonaRae_": (REPO / "unreal/SourceArt/Characters/ArizonaRae/SK_ArizonaRae_UE4.fbx",
                      REPO / "unreal/SourceArt/Characters/ArizonaRae/Anims"),
    "A_Dancer_": (REPO / "unreal/SourceArt/Crowd/Scanned3DPeoplePack/People/rp_sophia_rigged_003_ue4.fbx",
                  REPO / "unreal/SourceArt/Characters/Dancers/Anims"),
}


def beat_of(z: np.ndarray, fps: float) -> float:
    """Same as build_moves.beat_of: the hips' bounce period between 0.33 and 1.3 s, or 0."""
    if len(z) < fps * 2:
        return 0.0
    x = z - np.convolve(z, np.ones(15) / 15, mode="same")
    x = x[7:-7] - x[7:-7].mean()
    if x.std() < 1e-4:
        return 0.0
    ac = np.correlate(x, x, "full")[len(x) - 1:]
    ac /= ac[0]
    lo, hi = int(0.33 * fps), int(1.3 * fps)
    lag = lo + int(np.argmax(ac[lo:hi]))
    return round(lag / fps, 4) if ac[lag] > 0.25 else 0.0


def music_beat(video: Path, start: float, dur: float, wav: Path):
    """(beat_s, first beat s) of the video's music over the captured stretch (needs librosa)."""
    import librosa  # only for --music-beat
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-ss", str(start), "-t", str(dur), "-i", str(video), "-vn",
                    "-ac", "1", "-ar", "22050", str(wav)], check=True)
    y, sr = librosa.load(str(wav), sr=22050)
    _, frames = librosa.beat.beat_track(y=y, sr=sr)
    bt = librosa.frames_to_time(frames, sr=sr)
    ibi = float(np.median(np.diff(bt)))
    # beat phase: the offset (mod one beat) that best fits all detected beats
    phase = float(np.angle(np.mean(np.exp(2j * np.pi * bt / ibi))) / (2 * np.pi) * ibi) % ibi
    print(f"music: {60 / ibi:.1f} BPM, first beat {phase:.3f} s")
    return round(ibi, 4), round(phase, 3)


def run(cmd):
    print("+", " ".join(map(str, cmd)), flush=True)
    subprocess.run([str(c) for c in cmd], check=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", required=True, type=Path)
    ap.add_argument("--start", type=float, default=0.0)
    ap.add_argument("--duration", type=float, required=True)
    ap.add_argument("--name", required=True, help="move name, e.g. Telephone (clips become A_ArizonaRae_<name>)")
    ap.add_argument("--gem", required=True, type=Path)
    ap.add_argument("--gem-python", required=True, type=Path)
    ap.add_argument("--blender-python", required=True, type=Path)
    ap.add_argument("--work", type=Path, default=Path("mocap_work"))
    ap.add_argument("--device", default="cpu")
    ap.add_argument("--style", default="pop")
    ap.add_argument("--energy", type=int, default=3)
    ap.add_argument("--tags", nargs="*", default=["verse", "groove"])
    ap.add_argument("--kind", default="dance")
    ap.add_argument("--keep-travel", action="store_true")
    ap.add_argument("--cache", type=Path, help="folder with arizona/ and dancer/ npz caches (previews)")
    ap.add_argument("--source", help="credit line for moves.json (default: the video file name)")
    ap.add_argument("--keep", type=float, help="use only the first N seconds of the capture (e.g. where the tracker "
                    "stays on the right dancer)")
    ap.add_argument("--grip", type=Path, help="grip.json for the artist's own clips (e.g. Rob's hand on his mic)")
    ap.add_argument("--main-only", action="store_true", help="retarget onto the artist only, not the shared dancer rig")
    ap.add_argument("--music-beat", action="store_true",
                    help="take the move's beat from the video's music (librosa) instead of the hips' bounce; also "
                         "records the first beat (beat0_s) so routines start phrases on an 8-count")
    ap.add_argument("--artist", type=Path, help="artist.json: put the move on that artist (A_<Id>_<name>) instead of "
                    "Arizona Rae; the move is kept for that artist only")
    a = ap.parse_args()
    rigs, main_prefix, only = dict(RIGS), "A_ArizonaRae_", None
    if a.artist:
        art = json.loads(a.artist.read_text())
        main_prefix, only = f"A_{art['id']}_", [art["slug"]]
        char = REPO / "unreal/SourceArt/Characters" / art["id"]
        rigs = {main_prefix: (char / f"SK_{art['id']}_UE4.fbx", char / "Anims"), "A_Dancer_": RIGS["A_Dancer_"]}
    if a.main_only:
        rigs = {k: v for k, v in rigs.items() if k == main_prefix}
    a.work.mkdir(parents=True, exist_ok=True)
    stem = a.work / a.name
    pt, npz = stem.with_suffix(".pt"), stem.with_suffix(".npz")
    if not pt.exists():
        run([a.gem_python.parent / "gem-infer", "motion-video", "--task", "body", "--input", a.video,
             "--config", a.gem / "weights/body_video_native77.yaml", "--start", a.start, "--duration", a.duration,
             "--device", a.device, "--postprocess", "--soma-assets", a.gem / "assets/soma", "--output", pt])
    if not npz.exists():
        run([a.gem_python, HERE / "gemx_to_npz.py", pt, "--soma-assets", a.gem / "assets/soma", "--out", npz])
    source = a.source or f"Video mocap (GEM-X): {a.video.name} {a.start:g}-{a.start + a.duration:g} s"
    beat = 0.0
    music = music_beat(a.video, a.start, a.duration, a.work / f"{a.name}.wav") if a.music_beat else None
    for prefix, (rig, out_dir) in rigs.items():
        clip = f"{prefix}{a.name}"
        cache = (a.cache / {"A_Dancer_": "dancer", "A_ArizonaRae_": "arizona"}.get(prefix, prefix[2:-1].lower()) / f"{clip}.npz") if a.cache \
            else a.work / f"{clip}.npz"
        cmd = [a.blender_python, HERE / "mocap_to_clip.py", "--npz", npz, "--rig", rig, "--out", out_dir / f"{clip}.fbx",
               "--cache", cache]
        if a.keep:
            cmd += ["--trim", "1", str(int(round(a.keep * 30)) + 1)]  # GEM-X output is 30 fps
        if a.grip and prefix == main_prefix:
            cmd += ["--grip", a.grip]
        if a.artist:  # an artist's own performance: feet on the floor, body stood up straight (soma_source)
            cmd += ["--planted"]
        run(cmd + (["--keep-travel"] if a.keep_travel else []))
        c = np.load(cache)
        F, fps = len(c["quat"]), float(c["fps"])
        beat = beat_of(c["hips_z"], fps) if a.kind == "dance" else 0.0
        if music:
            beat = music[0]
        side = out_dir / "clips.json"
        clips = json.loads(side.read_text()) if side.exists() else {}
        clips[clip] = {"fps": round(fps, 3), "frames": [1, F], "kind": a.kind, "seconds": round((F - 1) / fps, 3),
                       "source": source, "speed_mps": round(float(c["speed"]), 3), "stride_m": round(float(c["stride"]), 3),
                       "beat_s": beat, "retarget": "GEM-X video mocap -> rotation (pipeline/mocap)"}
        if music:
            clips[clip]["beat0_s"] = music[1]
            clips[clip]["bpm"] = round(60.0 / music[0], 2)
        side.write_text(json.dumps(clips, indent=2, sort_keys=True) + "\n")
        print(f"MOVE {clip}: {F} frames, {clips[clip]['seconds']} s, beat {beat} s")
    lib_path = REPO / "content/choreo/moves.json"
    lib = json.loads(lib_path.read_text())
    m = lib["moves"].get(a.name, {})
    clips = json.loads((rigs[main_prefix][1] / "clips.json").read_text())
    c = clips[f"{main_prefix}{a.name}"]
    m.update({"clip": f"{main_prefix}{a.name}", "kind": a.kind, "style": m.get("style", a.style),
              "energy": m.get("energy", a.energy), "tags": m.get("tags", a.tags), "seconds": c["seconds"],
              "travel_mps": c["speed_mps"], "beat_s": c["beat_s"], "source": source})
    if "beat0_s" in c:
        m["beat0_s"] = c["beat0_s"]
    if only:
        m["only"] = only
    lib["moves"][a.name] = m
    lib_path.write_text(json.dumps(lib, indent=1, sort_keys=True) + "\n")
    print(f"moves.json: {a.name} -> {m['clip']}")


if __name__ == "__main__":
    main()
