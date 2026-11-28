"""Turn a choreo plan (content/choreo/...json, schema choreo-plan.v1) into a playable Unreal show (UE 5.3).

Run headless with the Unreal Editor CLOSED, after place_performer.py:
  UnrealEditor-Cmd <Project>.uproject -run=pythonscript -script="<repo>/unreal/Scripts/build_show.py --plan <repo>/content/choreo/arizona_rae/heaven_in_high_heels.json --kit <repo>/content/stages/stadium/stadium_horizon.json --audio '<path to the song .wav>' --anims <repo>/unreal/SourceArt/Characters/ArizonaRae/Anims --level /Game/Venues/Stadium_Main/Stadium_Main_Blockout"

What it builds:
  - Imports the song as a Sound Wave and every A_<Name>_*.fbx in --anims onto the performer's skeleton.
  - A Level Sequence /Game/Shows/<Name>/LS_<song> with: the song on an audio track; the performer's
    transform keyed from the plan (holds on marks, walks between marks at the planned beats, the step
    down from the main deck to the runway, the B-stage lift in the outro); her animation track (dance
    clip while on a mark, walk cycle in time with the beat while travelling).
  - A Level Sequence actor that auto-plays it, so pressing Play starts the song.
Positions are anchored on where the performer actor stands now (on the centre mark), so the show
follows the real deck in the level even if it differs from the design file.
"""
import argparse
import glob
import json
import os
import shlex
import sys

import unreal

FPS = 30


def log(msg):
    unreal.log(f"[StageVerse] {msg}")


def args():
    argv = sys.argv[1:]
    if len(argv) == 1 and " " in argv[0]:
        argv = shlex.split(argv[0])
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", required=True)
    ap.add_argument("--kit", required=True)
    ap.add_argument("--audio", required=True)
    ap.add_argument("--anims", required=True)
    ap.add_argument("--level", required=True)
    ap.add_argument("--name", default="ArizonaRae")
    ap.add_argument("--anchor-mark", default="center", help="the mark the performer actor stands on now")
    ap.add_argument("--yaw", type=float, default=-90.0)
    return ap.parse_args(argv)


def tools():
    return unreal.AssetToolsHelpers.get_asset_tools()


def import_sound(path, dest):
    name = "SW_" + "".join(c if c.isalnum() else "_" for c in os.path.splitext(os.path.basename(path))[0])[:60]
    task = unreal.AssetImportTask()
    for k, v in [("filename", path), ("destination_path", dest), ("destination_name", name),
                 ("automated", True), ("replace_existing", True), ("save", True)]:
        task.set_editor_property(k, v)
    tools().import_asset_tasks([task])
    for p in task.get_editor_property("imported_object_paths"):
        a = unreal.EditorAssetLibrary.load_asset(p)
        if isinstance(a, unreal.SoundWave):
            log(f"imported song {p} ({a.get_editor_property('duration'):.1f} s)")
            return a
    raise RuntimeError(f"could not import {path}")


def import_anim(fbx, skeleton, dest):
    name = os.path.splitext(os.path.basename(fbx))[0]
    ui = unreal.FbxImportUI()
    ui.set_editor_property("import_mesh", False)
    ui.set_editor_property("import_as_skeletal", True)
    ui.set_editor_property("import_animations", True)
    ui.set_editor_property("import_materials", False)
    ui.set_editor_property("import_textures", False)
    ui.set_editor_property("skeleton", skeleton)
    ui.set_editor_property("mesh_type_to_import", unreal.FBXImportType.FBXIT_ANIMATION)
    ui.set_editor_property("original_import_type", unreal.FBXImportType.FBXIT_ANIMATION)
    # Same import settings as apply_dance.py (UE 5.3 fixes from Rob's Mac): the FBX also carries her mesh, so no
    # auto-detect; metres -> cm by scaling the bone tracks, not scene-unit conversion (that shrinks her 100x).
    ui.set_editor_property("automated_import_should_detect_type", False)
    ui.anim_sequence_import_data.set_editor_property("convert_scene", True)
    ui.anim_sequence_import_data.set_editor_property("convert_scene_unit", False)
    ui.anim_sequence_import_data.set_editor_property("import_uniform_scale", 100.0)
    ui.anim_sequence_import_data.set_editor_property("import_bone_tracks", True)
    ui.anim_sequence_import_data.set_editor_property("remove_redundant_keys", False)
    ui.anim_sequence_import_data.set_editor_property("snap_to_closest_frame_boundary", True)
    task = unreal.AssetImportTask()
    for k, v in [("filename", fbx), ("destination_path", dest), ("destination_name", name), ("automated", True),
                 ("replace_existing", True), ("save", True), ("options", ui)]:
        task.set_editor_property(k, v)
    # replacing an existing clip reuses the settings stored in the asset, so fix those first
    if unreal.EditorAssetLibrary.does_asset_exist(f"{dest}/{name}"):
        stored = unreal.EditorAssetLibrary.load_asset(f"{dest}/{name}").get_editor_property("asset_import_data")
        stored.set_editor_property("convert_scene_unit", False)
        stored.set_editor_property("import_uniform_scale", 100.0)
    tools().import_asset_tasks([task])
    for p in task.get_editor_property("imported_object_paths"):
        a = unreal.EditorAssetLibrary.load_asset(p)
        if isinstance(a, unreal.AnimSequence):
            log(f"imported clip {name} ({a.get_editor_property('sequence_length'):.2f} s)")
            return a
    raise RuntimeError(f"could not import {fbx}")


def fr(ms):
    return unreal.FrameNumber(int(round(ms / 1000.0 * FPS)))


def main():
    a = args()
    plan = json.load(open(a.plan))
    kit = json.load(open(a.kit))
    marks = {m["id"]: m for m in kit["marks"]}
    les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    if not les.load_level(a.level):
        raise RuntimeError(f"could not load {a.level}")
    sub = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    acts = sub.get_all_level_actors()
    perf = next((x for x in acts if x.get_actor_label() == a.name and isinstance(x, unreal.SkeletalMeshActor)), None)
    if not perf:
        raise RuntimeError(f"no performer labelled {a.name}: run place_performer.py first")
    comp = perf.get_editor_property("skeletal_mesh_component")
    mesh = comp.get_editor_property("skeletal_mesh_asset") if hasattr(comp, "get_skeletal_mesh_asset") else comp.get_editor_property("skeletal_mesh")
    skeleton = mesh.get_editor_property("skeleton")

    # anchor: kit metres -> world cm, offset so the anchor mark lands where she stands now
    anchor = perf.get_actor_location()
    am = marks[a.anchor_mark]

    def world(mid):
        m = marks[mid]
        return unreal.Vector(anchor.x + (m["x"] - am["x"]) * 100.0, anchor.y - (m["y"] - am["y"]) * 100.0,
                             anchor.z + (m["z"] - am["z"]) * 100.0)

    # main-deck front edge: where the runway (lower deck) starts
    decks = [e for e in kit["elements"] if e["kind"] == "deck" and e["shape"] == "rect"]
    main = min(decks, key=lambda e: e["x"])
    edge_x = anchor.x + (main["x"] + main["w"] / 2 - am["x"]) * 100.0

    dest = f"/Game/Shows/{a.name}"
    sound = import_sound(a.audio, f"{dest}/Audio")
    clips = {}
    for fbx in sorted(glob.glob(os.path.join(a.anims, f"A_{a.name}_*.fbx"))):
        clips[os.path.splitext(os.path.basename(fbx))[0]] = import_anim(fbx, skeleton, f"/Game/Characters/{a.name}/Anims")
    dance = clips.get(plan["clips"].get("telephone_a") or "") or next(iter(clips.values()))
    walk = clips.get(plan["clips"].get("walk") or "", dance)

    end_ms = plan["sections"][-1]["endMs"]
    slug = "".join(c for c in plan["song"].split("(")[0].title() if c.isalnum())
    seq_path = f"{dest}/LS_{slug}"
    if unreal.EditorAssetLibrary.does_asset_exist(seq_path):
        unreal.EditorAssetLibrary.delete_asset(seq_path)
    seq = tools().create_asset(f"LS_{slug}", dest, unreal.LevelSequence, unreal.LevelSequenceFactoryNew())
    seq.set_display_rate(unreal.FrameRate(FPS, 1))
    seq.set_playback_start(0)
    seq.set_playback_end(fr(end_ms).value)

    # audio
    add_track = getattr(seq, "add_track", None) or seq.add_master_track
    at = add_track(unreal.MovieSceneAudioTrack)
    asec = at.add_section()
    asec.set_sound(sound)
    asec.set_range(0, fr(end_ms).value)

    # performer path: keys (ms, x, y, z)
    keys = []
    def key(ms, v):
        keys.append((ms, v.x, v.y, v.z))
    pos = world(plan["sections"][0]["performer"].get("at") or a.anchor_mark)
    key(0, pos)
    walk_spans = []
    for s in plan["sections"]:
        p = s["performer"]
        t = p.get("travel")
        if not t:
            continue
        p0, p1 = world(t["from"]), world(t["to"])
        t0, t1 = t["startMs"], t["endMs"]
        pauses = sorted(t.get("pauses", []), key=lambda q: q["atMs"])
        moving = (t1 - t0) - sum(q["forMs"] for q in pauses)
        key(t0, p0)
        cur, done = t0, 0.0
        def at_frac(f):
            return unreal.Vector(p0.x + (p1.x - p0.x) * f, p0.y + (p1.y - p0.y) * f, p0.z + (p1.z - p0.z) * f)
        for q in pauses + [{"atMs": t1, "forMs": 0}]:
            seg = q["atMs"] - cur
            f = done + seg / max(moving, 1)
            v = at_frac(min(f, 1.0))
            walk_spans.append((cur, q["atMs"]))
            # step down at the main-deck edge
            if (p0.x - edge_x) * (v.x - edge_x) < 0 or (p0.x < edge_x <= v.x):
                ex = (edge_x - p0.x) / max(p1.x - p0.x, 1e-3)
                ems = cur + (ex - done) / max(f - done, 1e-6) * seg
                hi = at_frac(ex)
                key(ems, unreal.Vector(hi.x, hi.y, p0.z))
                key(ems + 250, unreal.Vector(hi.x + 30, hi.y, p1.z))
            key(q["atMs"], v)
            if q["forMs"]:
                key(q["atMs"] + q["forMs"], v)
            cur, done = q["atMs"] + q["forMs"], f
        key(t1, p1)
    last = plan["sections"][-1]
    final = unreal.Vector(keys[-1][1], keys[-1][2], keys[-1][3])
    key(end_ms - 1, final)
    lift = next((e for e in kit["elements"] if e["kind"] == "lift"), None)
    lifted = 0.0
    if lift and last["label"] == "outro" and any("lift" in c for c in last.get("cues", [])):
        lifted = (lift.get("travel_m") or [0, 4])[-1] * 100.0
        key(last["startMs"], final)
        key(last["startMs"] + 4000, unreal.Vector(final.x, final.y, final.z + lifted))
        key(end_ms, unreal.Vector(final.x, final.y, final.z + lifted))
    keys.sort(key=lambda k: k[0])

    binding = seq.add_possessable(perf)
    tt = binding.add_track(unreal.MovieScene3DTransformTrack)
    ts = tt.add_section()
    ts.set_range(0, fr(end_ms).value)
    ch = ts.get_all_channels()
    for ms, x, y, z in keys:
        for i, v in ((0, x), (1, y), (2, z)):
            ch[i].add_key(fr(ms), v, interpolation=unreal.MovieSceneKeyInterpolation.LINEAR)
    ch[5].add_key(fr(0), a.yaw)  # yaw: face the audience
    for i in (6, 7, 8):
        ch[i].add_key(fr(0), 1.0)
    log(f"path: {len(keys)} keys, {len(walk_spans)} walking spans")

    # animation: walk while travelling (step per beat), dance otherwise
    beat_s = 60.0 / plan["bpm"]
    walk_rate = walk.get_editor_property("sequence_length") / (2 * beat_s)  # one stride cycle = 2 steps = 2 beats
    spans, cur = [], 0
    for w0, w1 in sorted(walk_spans):
        if w0 > cur:
            spans.append((cur, w0, dance, 1.0))
        if w1 > w0:
            spans.append((w0, w1, walk, walk_rate))
        cur = w1
    if cur < end_ms:
        spans.append((cur, end_ms, dance, 1.0))
    st = binding.add_track(unreal.MovieSceneSkeletalAnimationTrack)
    for s0, s1, clip, rate in spans:
        if fr(s1).value <= fr(s0).value:
            continue
        sec = st.add_section()
        sec.set_range(fr(s0).value, fr(s1).value)
        params = sec.get_editor_property("params")
        params.set_editor_property("animation", clip)
        params.set_editor_property("play_rate", rate)
        sec.set_editor_property("params", params)
    log(f"animation: {len(spans)} sections (walk rate {walk_rate:.2f}x so each step lands on a beat)")

    # B-stage lift rises with her
    if lifted:
        la = next((x for x in acts if x.get_actor_label() == f"{kit['stageKit']}_{lift['id']}"), None)
        if la:
            lb = seq.add_possessable(la)
            lt = lb.add_track(unreal.MovieScene3DTransformTrack)
            ls = lt.add_section()
            ls.set_range(0, fr(end_ms).value)
            lc = ls.get_all_channels()
            base = la.get_actor_location()
            for i, v in ((0, base.x), (1, base.y)):
                lc[i].add_key(fr(0), v)
            lc[2].add_key(fr(last["startMs"]), base.z, interpolation=unreal.MovieSceneKeyInterpolation.LINEAR)
            lc[2].add_key(fr(last["startMs"] + 4000), base.z + lifted, interpolation=unreal.MovieSceneKeyInterpolation.LINEAR)
            r = la.get_actor_rotation()
            lc[3].add_key(fr(0), r.roll)
            lc[4].add_key(fr(0), r.pitch)
            lc[5].add_key(fr(0), r.yaw)
            s3 = la.get_actor_scale3d()
            for i, v in ((6, s3.x), (7, s3.y), (8, s3.z)):
                lc[i].add_key(fr(0), v)
            log("B-stage lift keyed")

    unreal.EditorAssetLibrary.save_loaded_asset(seq)

    # auto-play actor
    for x in acts:
        if isinstance(x, unreal.LevelSequenceActor) and x.get_actor_label().startswith("SV_Show_"):
            sub.destroy_actor(x)
    lsa = sub.spawn_actor_from_class(unreal.LevelSequenceActor, unreal.Vector(0, 0, 0))
    lsa.set_actor_label(f"SV_Show_{slug}")
    lsa.set_folder_path(f"Show/{kit['stageKit']}/Sequences")
    lsa.set_sequence(seq)
    ps = lsa.get_editor_property("playback_settings")
    ps.set_editor_property("auto_play", True)
    lsa.set_editor_property("playback_settings", ps)
    les.save_current_level()
    log(f"show built: {seq_path}, {end_ms / 1000:.1f} s. Press Play to watch from the front row.")


main()
