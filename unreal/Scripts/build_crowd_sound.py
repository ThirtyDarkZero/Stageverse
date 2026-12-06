"""Crowd sound for the stadium (UE 5.3): chatter before the show and on the concourses, and a crowd that reacts to the
show (screams when the lights go down, WOAHs on the hits, clap-alongs, roars between songs, an ovation at the end).

Run headless with the Unreal Editor CLOSED:
  UnrealEditor-Cmd <Project>.uproject -run=pythonscript -script="<repo>/unreal/Scripts/build_crowd_sound.py
      --level /Game/Venues/Stadium_Main/Stadium_Main_Blockout --setlist <repo>/content/choreo/arizona_rae/setlist.json"

What it does (safe to re-run; it rebuilds the Outliner folder Venue/CrowdSound and its own sequence tracks):
  - imports the synthesised crowd library (unreal/SourceArt/Audio/Crowd, made by pipeline/audio/crowd_synth.py) into
    /Game/Audio/Crowd with its levels, loops and three attenuation settings (house, seat block, concourse), all
    muffled behind walls (occlusion) so the bowl sounds distant from the concourse;
  - places looping chatter (Ambient Sound actors) on every block of sold seats, on the floor and along every stretch of
    concourse that has people on it: this is the walk-in / pre-show sound and it never stops;
  - places 4 show emitters round the house and keys the show's crowd onto them in every built show (SV_Show_*), from
    the same choreography plans as the lights, and writes crowd_sound_script.md next to the setlist;
  - raises the project's voice limit to 96 (DefaultEngine.ini) so the stadium is not cut short at Unreal's default 32.
  - uses any real crowd recordings in the project (a crowd sound pack such as the free Fab "Free Crowd Cheering
    Sounds") for the roles they cover: house chatter, the crowd under the songs, screams, hits, roars and the ovation;
    lists what it found in content/inventory/crowd_recordings.json. The synthesised library fills the rest;
  - puts a stadium reverb (Audio Volume, RV_Stadium) over the bowl.
Options: --recordings-dir (default ~/Documents/StageVerse_CrowdRecordings): plain WAV crowd recordings to import
first, for recordings that are not an Unreal pack; --volume 1.0 scales the synthesised crowd; --no-concourse; --no-reverb; --synth-only.
build_show.py keys the crowd automatically on every rebuild once this has run.
"""
import argparse
import os
import shlex
import sys

import unreal

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sv_crowd_sound as cs  # noqa: E402

REPO = cs.REPO


def log(m):
    unreal.log(f"[StageVerse] {m}")
    print(f"[StageVerse] {m}")


def args():
    argv = sys.argv[1:]
    if len(argv) == 1 and " " in argv[0]:
        argv = shlex.split(argv[0])
    ap = argparse.ArgumentParser()
    ap.add_argument("--level", default="/Game/Venues/Stadium_Main/Stadium_Main_Blockout")
    ap.add_argument("--setlist", default=os.path.join(REPO, "content/choreo/arizona_rae/setlist.json"))
    ap.add_argument("--volume", type=float, default=1.0)
    ap.add_argument("--no-concourse", action="store_true")
    ap.add_argument("--no-reverb", action="store_true", help="no stadium reverb volume over the bowl")
    ap.add_argument("--synth-only", action="store_true", help="ignore crowd recordings in the project")
    ap.add_argument("--recordings-dir", default="~/Documents/StageVerse_CrowdRecordings",
                    help="folder of crowd recording WAVs (free downloads) to import first; skipped if missing")
    return ap.parse_args(argv)


def actors():
    return unreal.get_editor_subsystem(unreal.EditorActorSubsystem).get_all_level_actors()


def main():
    a = args()
    les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    if not les.load_level(a.level):
        raise RuntimeError(f"could not load {a.level}")
    seats_actor = next((x for x in actors() if isinstance(x, unreal.StaticMeshActor) and x.static_mesh_component and
                        x.static_mesh_component.get_editor_property("static_mesh") and
                        x.static_mesh_component.get_editor_property("static_mesh").get_name() == "SM_Stadium_Main_Seats"), None)
    venue_loc = seats_actor.get_actor_location() if seats_actor else unreal.Vector(0, 0, 0)
    if not seats_actor:
        log("warning: SM_Stadium_Main_Seats not found, placing the crowd sound from the level origin")
    floor = next((x for x in actors() if x.get_actor_label() == "Floor_ConcreteSubfloor"), None)
    floor_z = 0.0
    if floor:
        o, e = floor.get_actor_bounds(False)
        floor_z = o.z + e.z

    sounds = cs.import_library(log, a.volume)
    # real crowd recordings in the project (a crowd sound pack) take over the roles they cover
    if a.recordings_dir and not a.synth_only:
        cs.import_recordings(a.recordings_dir, log)
    roles, waves = ({}, {}) if a.synth_only else cs.find_recordings(
        log, os.path.join(REPO, "content/inventory/crowd_recordings.json"))
    cs.prepare_recordings(waves, roles, log)
    sounds.update(waves)
    by_kind = cs.merge_recordings(cs.library()[1], roles)
    seats_json = os.path.join(REPO, "unreal/SourceArt/Venues/Stadium_Main/seats.json")
    conc_json = None if a.no_concourse else os.path.join(REPO, "unreal/SourceArt/Concourse/concourse_manifest.json")
    emitters = cs.place(actors(), venue_loc, seats_json, conc_json, sounds, floor_z, log, by_kind=by_kind)
    if not a.no_reverb:
        cs.stadium_reverb(actors(), venue_loc, seats_json, log)

    songs, title = cs.songs_from_setlist(a.setlist)
    script = os.path.join(os.path.dirname(os.path.abspath(a.setlist)), "crowd_sound_script.md")
    shows = [x for x in actors() if isinstance(x, unreal.LevelSequenceActor) and x.get_actor_label().startswith("SV_Show_")]
    if not shows:
        cs.write_script(songs, script, title)
        log("no built show in this level yet: the chatter plays, and build_show.py keys the crowd when the show is built")
    for lsa in shows:
        try:
            seq = lsa.get_sequence()
        except Exception:
            seq = lsa.get_editor_property("level_sequence_asset")
        if not seq:
            continue
        fps = seq.get_display_rate().numerator / max(seq.get_display_rate().denominator, 1)
        n = cs.bind(seq, songs, fps, emitters, sounds, log, script, title, by_kind)
        unreal.EditorAssetLibrary.save_loaded_asset(seq)
        log(f"crowd keyed into {seq.get_name()}: {n} sound sections; script {script}")
    cs.raise_voice_count(log)
    les.save_current_level()
    log("crowd sound built: press Play. Walk the concourse, then into the bowl, and wait for the lights to go down.")


main()
