"""One command from an artist's uploads to a show that plays in Unreal.

An artist (or Rob for them) fills in content/artists/<slug>/artist.json: their avatar, their songs, and any dance
videos of their own. This runs every step we did by hand for Arizona Rae, skipping whatever is already done:

  avatar    avatar FBX -> on the UE4 mannequin skeleton (rig_ue4.py), the same skeleton as the player, the fans,
            the dancers and every move. Takes a Meshy auto-rigged FBX ("meshy_fbx") or one already on the UE4
            mannequin ("ue4_fbx").
  library   the shared Mixamo move library retargeted onto the avatar (build_moves.py) -> A_<Id>_*.fbx
  videos    each dance video -> the artist's own moves (pipeline/mocap/video_to_moves.py, GEM-X), on the artist and
            on the dancers, timed to the video's music; kept for this artist only
  songs     audio copied into the Unreal source art and analysed (tempo, bars, sections, energy)
  plans     a first-draft choreo plan for every song without one (auto_plan.py); hand-made plans are kept
  setlist   the set list (song order, show jobs) if there is none
  routines  phrase-by-phrase moves on every plan (make_routines.py), the signature routine on the hooks
  unreal    prints the two Unreal commands that put the artist on stage and build the show (opening with her walk
            from the backstage dressing room to centre stage; "walkOn": false in artist.json skips it)

    python pipeline/artist/onboard.py content/artists/<slug>/artist.json --blender-python <bpy python> \
        [--audio-python <python with librosa>] [--gem <GEM-X dir> --gem-python <its python>] [--mixamo <dir>] \
        [--steps avatar,library,videos,songs,plans,setlist,routines,unreal] [--force step,...] [--dry-run]

What each step needs and how long it takes is in docs/ARTIST_GUIDE.md.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
STEPS = ["avatar", "library", "videos", "songs", "plans", "setlist", "routines", "unreal"]
TEMPLATE = REPO / "unreal/SourceArt/Crowd/Scanned3DPeoplePack/People/rp_sophia_rigged_003_ue4.fbx"
DANCER_ANIMS = REPO / "unreal/SourceArt/Characters/Dancers/Anims"
CIRCULATION = REPO / "content/venues/stadium_main/circulation.json"  # backstage: dressing room -> stage path


def camel(title: str) -> str:
    words = re.sub(r"\(.*?\)", "", title)
    return "".join(w[:1].upper() + w[1:] for w in re.findall(r"[A-Za-z0-9]+", words))


class Onboard:
    def __init__(self, a):
        self.a = a
        self.art = json.loads(a.artist.read_text())
        self.id, self.slug = self.art["id"], self.art["slug"]
        self.char = REPO / "unreal/SourceArt/Characters" / self.id
        self.rig = self.char / f"SK_{self.id}_UE4.fbx"
        self.anims = self.char / "Anims"
        self.audio_dir = REPO / "unreal/SourceArt/Audio" / self.id
        self.analysis = REPO / "content/analysis" / self.slug
        self.plans = REPO / "content/choreo" / self.slug
        self.force = set(a.force.split(",")) if a.force else set()

    def run(self, cmd, py=None):
        cmd = [str(py or sys.executable)] + [str(c) for c in cmd]
        print("  +", " ".join(cmd), flush=True)
        if not self.a.dry_run:
            subprocess.run(cmd, check=True, cwd=REPO)

    def need(self, step, done: bool) -> bool:
        if done and step not in self.force:
            print(f"  (already done; --force {step} to redo)")
            return False
        return True

    # --- steps -------------------------------------------------------------------------------------------------
    def avatar(self):
        av = self.art["avatar"]
        if not self.need("avatar", self.rig.exists()):
            return
        self.char.mkdir(parents=True, exist_ok=True)
        if av.get("ue4_fbx"):
            print(f"  copy {av['ue4_fbx']} -> {self.rig}")
            if not self.a.dry_run:
                shutil.copy(av["ue4_fbx"], self.rig)
        else:
            self.run([REPO / "pipeline/characters/rig_ue4.py", "--meshy", av["meshy_fbx"], "--template", TEMPLATE,
                      "--out", self.rig, "--name", f"SK_{self.id}", "--preview", self.char / f"{self.id}_UE4_preview.png"],
                     self.a.blender_python)

    def library(self):
        side = self.anims / "clips.json"
        have = json.loads(side.read_text()) if side.exists() else {}
        if not self.need("library", sum(1 for k in have if "Mixamo" in str(have[k].get("source", ""))) >= 40):
            return
        if not self.a.mixamo:
            sys.exit("library: needs --mixamo <folder of the Mixamo FBX pack> (never committed to the repo)")
        self.run([REPO / "pipeline/motion/build_moves.py", "--rig", self.rig, "--prefix", f"A_{self.id}_",
                  "--out", self.anims, "--mixamo", self.a.mixamo] + (["--cache", self.a.cache / self.id.lower()]
                                                                      if self.a.cache else []), self.a.blender_python)

    def videos(self):
        side = self.anims / "clips.json"
        have = json.loads(side.read_text()) if side.exists() else {}
        for v in self.art.get("dance_videos", []):
            print(f"  video move {v['name']}")
            if not self.need("videos", f"A_{self.id}_{v['name']}" in have):
                continue
            if not (self.a.gem and self.a.gem_python):
                sys.exit("videos: needs --gem <GEM-X dir> and --gem-python (see pipeline/mocap/README.md)")
            cmd = [REPO / "pipeline/mocap/video_to_moves.py", "--artist", self.a.artist, "--video", v["video"],
                   "--start", v.get("start", 0), "--duration", v["duration"], "--name", v["name"],
                   "--gem", self.a.gem, "--gem-python", self.a.gem_python, "--blender-python", self.a.blender_python,
                   "--work", self.a.work, "--music-beat", "--style", v.get("style", "pop"),
                   "--energy", v.get("energy", 3), "--tags", *v.get("tags", ["verse", "groove"]),
                   "--source", v.get("credit") or self.art.get("dance_credit") or f"{self.art['name']} dance video"]
            if v.get("keep"):
                cmd += ["--keep", v["keep"]]
            if self.a.cache:
                cmd += ["--cache", self.a.cache]
            self.run(cmd, self.a.audio_python)

    def song_paths(self, s):
        wav = self.audio_dir / f"{camel(s['title'])}.wav"
        return wav, self.analysis / f"{s['key']}.beats.json", self.plans / (s.get("plan") or f"{s['key']}.json")

    def songs(self):
        for s in self.art["songs"]:
            wav, beats, _ = self.song_paths(s)
            print(f"  song {s['title']}")
            if self.need("songs", wav.exists()):
                print(f"  copy {s['audio']} -> {wav}")
                if not self.a.dry_run:
                    wav.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy(s["audio"], wav)
            if self.need("songs", beats.exists()):
                beats.parent.mkdir(parents=True, exist_ok=True)
                self.run([REPO / "pipeline/tools/analyze_song.py", "--audio", wav, "--out", beats]
                         + (["--bpm", s["bpm"]] if s.get("bpm") else []), self.a.audio_python)

    def plans_step(self):
        for s in self.art["songs"]:
            wav, beats, plan = self.song_paths(s)
            print(f"  plan {plan.name}")
            if not self.need("plans", plan.exists()):
                continue
            self.run([REPO / "pipeline/artist/auto_plan.py", "--beats", beats, "--song", s["title"],
                      "--artist", self.art["name"], "--audio", Path(s["audio"]).name, "--out", plan,
                      "--kit", self.art.get("stageKit", "stadium_horizon"), "--job", s.get("job", "other")]
                     + (["--signature"] if s.get("signature_hooks") and self.art.get("signature") else [])
                     + (["--dancers", str(self.art.get("set", {}).get("dancers", 6) if s["dancers"] else 0)]
                        if "dancers" in s else [])
                     + (["--lasers", "show" if s["laserShow"] else "off"] if "laserShow" in s else [])
                     + (["--credits", *self.art["credits"]] if self.art.get("credits") else []), self.a.audio_python)

    def setlist(self):
        path = self.plans / "setlist.json"
        if not self.need("setlist", path.exists()):
            return
        st = self.art.get("set", {})
        out = {"name": st.get("name", f"{self.art['name']} Live"), "artist": self.art["name"],
               "stageKit": self.art.get("stageKit", "stadium_horizon"), "gapMs": st.get("gapMs", 3000),
               "notes": st.get("notes", ""), "songs": []}
        for s in self.art["songs"]:
            wav, _, plan = self.song_paths(s)
            out["songs"].append({"plan": plan.name, "audio": str(wav.relative_to(REPO)), "job": s.get("job", "other"),
                                 "starts": s.get("starts", "center"), "ends": s.get("ends", "center")})
        print(f"  write {path}")
        if not self.a.dry_run:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(out, indent=2) + "\n")

    def routines(self):
        self.run([REPO / "pipeline/tools/make_routines.py", "--artist", self.a.artist, "--plans", self.plans])

    def unreal(self):
        kit = REPO / "content/stages/stadium" / f"{self.art.get('stageKit', 'stadium_horizon')}.json"
        level = "/Game/Venues/Stadium_Main/Stadium_Main_Blockout"
        repo = "<repo>"
        rel = lambda p: f"{repo}/{Path(p).relative_to(REPO)}"  # noqa: E731
        # the show opens with the artist in the backstage dressing room, walking the tunnel to the stage
        walk = f" --walk-on {rel(CIRCULATION)}" if self.art.get("walkOn", True) else ""
        if self.art.get("band"):  # live band + DJ on risers (pipeline/band/build_band.py output)
            walk += f" --band {rel(REPO / 'unreal/SourceArt/Band')}"
        reels = REPO / "unreal/SourceArt/Media" / self.id / f"LED_{self.id}.json"  # pipeline/show/make_led_reels.py
        if reels.exists():
            walk += f" --led-reels {rel(reels)}"
        sfx = self.plans / "sfx_cues.json"  # pipeline/show/sfx.py: the pyro and CO2 cues
        if sfx.exists():
            walk += f" --sfx {rel(sfx)}"
        print("\nIn Unreal (editor closed), from the project folder:")
        print(f'  UnrealEditor-Cmd <Project>.uproject -run=pythonscript -script="{repo}/unreal/Scripts/place_performer.py '
              f'--kit {rel(kit)} --level {level} --fbx {rel(self.rig)} --name {self.id} --reimport"')
        print(f'  UnrealEditor-Cmd <Project>.uproject -run=pythonscript -script="{repo}/unreal/Scripts/build_show.py '
              f'--setlist {rel(self.plans / "setlist.json")} --kit {rel(kit)} --anims {rel(self.anims)} --level {level} '
              f'--name {self.id} --dancer-anims {rel(DANCER_ANIMS)}{walk}"')


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("artist", type=Path)
    ap.add_argument("--steps", default=",".join(STEPS))
    ap.add_argument("--force", default="", help="comma list of steps to redo even if done")
    ap.add_argument("--blender-python", type=Path, help="python with bpy 5 (avatar, library, videos)")
    ap.add_argument("--audio-python", type=Path, default=Path(sys.executable), help="python with librosa")
    ap.add_argument("--gem", type=Path)
    ap.add_argument("--gem-python", type=Path)
    ap.add_argument("--mixamo", type=Path)
    ap.add_argument("--cache", type=Path, help="npz caches for previews")
    ap.add_argument("--work", type=Path, default=Path("mocap_work"))
    ap.add_argument("--dry-run", action="store_true", help="say what would run")
    a = ap.parse_args()
    a.artist = a.artist.resolve()
    ob = Onboard(a)
    for step in [s for s in STEPS if s in a.steps.split(",")]:
        print(f"== {step}")
        getattr(ob, "plans_step" if step == "plans" else step)()


if __name__ == "__main__":
    main()
