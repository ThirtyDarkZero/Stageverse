"""Turn choreo plans (content/choreo/..., schema choreo-plan.v1) into a playable Unreal show (UE 5.3).

Run headless with the Unreal Editor CLOSED, after place_performer.py and apply_dance.py. Either one song:
  UnrealEditor-Cmd <Project>.uproject -run=pythonscript -script="<repo>/unreal/Scripts/build_show.py --plan <repo>/content/choreo/arizona_rae/heaven_in_high_heels.json --audio <repo>/unreal/SourceArt/Audio/ArizonaRae/HeavenInHighHeels.wav --kit <repo>/content/stages/stadium/stadium_horizon.json --anims <repo>/unreal/SourceArt/Characters/ArizonaRae/Anims --level /Game/Venues/Stadium_Main/Stadium_Main_Blockout"
or the whole set, songs back to back from a set list:
  ... build_show.py --setlist <repo>/content/choreo/arizona_rae/setlist.json --kit ... --anims ... --level ...

What it builds:
  - Imports each song as a Sound Wave and every A_<Name>_*.fbx in --anims onto the performer's skeleton.
  - One Level Sequence /Game/Shows/<Name>/LS_<show> with:
      the songs on an audio track, back to back with the set list's gaps;
      the performer's transform keyed from the plans (holds on marks, walks between marks at the planned
      beats, the step between the main deck and the runway, the B-stage lift on "lift <id> up/down" cues);
      her animation (walk cycle in time with the beat while travelling, the section's clip on a mark,
      a held pose for "pose" sections);
      background dancers (SV_Dancer_NN actors): formations from the plans' dancers blocks, walking or running
      between formations, entering from and leaving to the wings, dancing in unison or in canon.
  - With --walk-on <repo>/content/venues/stadium_main/circulation.json: the show opens with her in the backstage
    dressing room (artist_start); she walks the gold-line path through the tunnel and up to her mark at a human
    pace (about 33 s for the 39 m walk), turning at each corner, then the first song starts. The IMAG camera
    follows her the whole way.
  - With --band <repo>/unreal/SourceArt/Band (pipeline/band/build_band.py): the live band and DJ on their LED riser
    terraces in the Thirty Dark Zero FC kit, each playing a loop at the song's BPM from its first downbeat.
  - Realism pass (unless --no-realism): her, the dancers and the band get M_SV_Person, skin with subsurface
    scattering and a soft sheen, matte fabric and hair, keeping their own textures.
  - A Level Sequence actor that auto-plays it, so pressing Play starts the show.
  - If the level has the IMAG camera (build_production.py, step "bowl"), it is keyed to follow the performer, so
    the sky board and IMAG screens show her live all show.
Moves: a section with a "routine" (pipeline/tools/make_routines.py) plays one move per phrase at the phrase's rate
and start point, crossfading BLEND_MS between moves; otherwise the section loops its one clip.
Dancers: with --dancer-anims (unreal/SourceArt/Characters/Dancers/Anims, the moves on the scanned people's skeleton)
they are the scanned people from the crowd pack (DANCER_PEOPLE), each lifted/lowered to their own height; else
--dancer-mesh (an existing skeletal mesh asset on the performer's skeleton), else --dancer-fbx (imported onto her
skeleton), else "shadow dancers": the performer's mesh in solid black.
Positions are anchored on where the performer actor stands now (on --anchor-mark), so the show follows the
real deck in the level even if it differs from the design file.
"""
import argparse
import glob
import json
import math
import os
import re
import shlex
import sys

import unreal

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sv_imag  # noqa: E402
import sv_lights  # noqa: E402

FPS = 30
REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
MAX_DANCERS = 8
STEP_M = 0.65  # her catwalk step in heels (m); the walk clips are in place
WALK_MS, RUN_MS = 1.4, 2.0  # dancer speeds, m/s (a brisk walk on long crossings; there is no run clip yet)
SLOW_MS = 0.8  # below this cruise speed a "walk" uses the slow red-carpet walk (clips map "walk_slow")
PACE = {"walk": (0.9, 1.5), "strut": (0.8, 1.4), "run": (2.5, 4.0), "dance_travel": (0.5, 1.5)}  # human m/s by style
DANCER_MAX_MS = 2.2  # dancers never cover ground faster than this; a long crossing arrives late instead
BLEND_MS = 280  # crossfade between two moves of a routine (and into/out of walks)
TICKS_PER_MS = [24.0]  # sequence tick resolution, set once the sequence exists (easing durations are in ticks)
# the scanned people who dance with her (Scanned 3D People pack, UE4 mannequin skeleton like the player and her)
DANCER_PEOPLE = ("rp_sophia_rigged_003_ue4", "rp_nathan_rigged_003_ue4", "rp_carla_rigged_001_ue4",
                 "rp_eric_rigged_001_ue4", "rp_claudia_rigged_002_ue4", "rp_manuel_rigged_001_ue4")
PEOPLE_DIR = "/Game/Scanned3DPeoplePack/RP_Character"
HOLD = ("pose", "none", "idle")


def log(msg):
    unreal.log(f"[StageVerse] {msg}")


def args():
    argv = sys.argv[1:]
    if len(argv) == 1 and " " in argv[0]:
        argv = shlex.split(argv[0])
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", help="one choreo plan (with --audio)")
    ap.add_argument("--audio", help="the song for --plan")
    ap.add_argument("--setlist", help="set list JSON: songs in order, each with plan and audio")
    ap.add_argument("--kit", required=True)
    ap.add_argument("--anims", required=True)
    ap.add_argument("--level", required=True)
    ap.add_argument("--name", default="ArizonaRae")
    ap.add_argument("--anchor-mark", default="center", help="the mark the performer actor stands on now")
    ap.add_argument("--yaw", type=float, default=-90.0, help="actor yaw that faces the audience")
    ap.add_argument("--dancer-mesh", help="skeletal mesh asset path for the dancers")
    ap.add_argument("--dancer-dir", help="the artist's own dancers: a folder with SK_<Dancer>_UE4.fbx each and "
                    "Anims/A_<Dancer>_<Move>.fbx (e.g. unreal/SourceArt/Characters/RobDancers); each dancer plays her "
                    "own version of a move where she has one, else the performer's")
    ap.add_argument("--dancer-fbx", help="dancer FBX to import onto the performer's skeleton")
    ap.add_argument("--no-dancers", action="store_true")
    ap.add_argument("--act", help="concert setlist (songs carry \"act\"): build this act only; the other acts' songs "
                    "and the DJ changeovers are hers offstage. She walks on in the changeover before her first song "
                    "and walks off after her last (see build_concert.py)")
    ap.add_argument("--append", action="store_true", help="add to the show sequence an earlier act made")
    ap.add_argument("--no-extras", action="store_true", help="no band, pyro, lighting or LED reels (a later pass "
                    "keys them for the whole night)")
    ap.add_argument("--no-realism", action="store_true", help="keep the imported materials on her and the dancers")
    ap.add_argument("--band", help="unreal/SourceArt/Band (pipeline/band/build_band.py): the live band and DJ on their "
                    "risers, playing in time with every song")
    ap.add_argument("--walk-on", help="venue circulation.json with a 'backstage' block: the show opens with her in "
                    "the dressing room (artist_start) and she walks path_m to the stage before the first song")
    ap.add_argument("--sfx", help="content/choreo/<slug>/sfx_cues.json from pipeline/show/sfx.py: the pyro and CO2 "
                    "package on the stage, keyed to the songs (sv_sfx.py)")
    ap.add_argument("--led-reels", help="LED_<Id>.json from pipeline/show/make_led_reels.py: each song's edit of the "
                    "artist's visuals plays on the stage screens in time with the song (sv_media.py)")
    ap.add_argument("--walk-on-speed", type=float, default=1.25, help="her backstage walking pace, m/s")
    ap.add_argument("--dancer-anims", help="folder of A_Dancer_*.fbx (the moves on the scanned people's skeleton); with "
                    "it the dancers are the scanned people from the crowd pack, dressed as themselves")
    ap.add_argument("--dancer-people", help="comma list of scanned people (default: three women, three men)")
    a = ap.parse_args(argv)
    if not a.setlist and not (a.plan and a.audio):
        ap.error("give --setlist, or --plan and --audio")
    return a


def repo_path(p):
    return p if os.path.isabs(p) else os.path.join(REPO, p)


def tools():
    return unreal.AssetToolsHelpers.get_asset_tools()


def wav_16bit(path):
    """Unreal on the Mac imports only 16-bit WAVs: a 24/32-bit master gets a 16-bit copy under the project's Saved
    folder (the master in the repo stays as it is; the video's sound is muxed from the master)."""
    import audioop
    import struct
    import wave
    # read the chunks by hand: Python 3.9's wave module refuses WAVE_FORMAT_EXTENSIBLE (65534), which 24-bit masters use
    fmt, frames = None, None
    with open(path, "rb") as f:
        head = f.read(12)
        if head[:4] != b"RIFF" or head[8:12] != b"WAVE":
            return path
        while True:
            h = f.read(8)
            if len(h) < 8:
                break
            cid, size = h[:4], struct.unpack("<I", h[4:])[0]
            if cid == b"fmt ":
                body = f.read(size)
                tag, ch, rate, _, _, bits = struct.unpack("<HHIIHH", body[:16])
                if tag == 0xFFFE and size >= 26:
                    tag = struct.unpack("<H", body[24:26])[0]  # the subformat GUID starts with the real tag
                fmt = (tag, ch, rate, bits)
            elif cid == b"data" and fmt:
                if fmt[0] != 1 or fmt[3] == 16:  # not integer PCM (e.g. float), or already 16-bit: Unreal's call
                    return path
                frames = f.read(size)
                break
            else:
                f.seek(size, 1)
            if size % 2:
                f.seek(1, 1)
    if frames is None:
        return path
    tag, ch, rate, bits = fmt
    out_dir = os.path.join(unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_saved_dir()), "StageVerse",
                           "Audio16")
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, os.path.basename(path))
    with wave.open(out, "wb") as o:
        o.setnchannels(ch)
        o.setsampwidth(2)
        o.setframerate(rate)
        o.writeframes(audioop.lin2lin(frames, bits // 8, 2))
    log(f"{os.path.basename(path)}: {bits}-bit, imported from a 16-bit copy ({out})")
    return out


def import_sound(path, dest):
    name = "SW_" + "".join(c if c.isalnum() else "_" for c in os.path.splitext(os.path.basename(path))[0])[:60]
    path = wav_16bit(path) if path.lower().endswith(".wav") else path
    task = unreal.AssetImportTask()
    for k, v in [("filename", path),("destination_path", dest), ("destination_name", name),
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


def import_dancer_fbx(fbx, skeleton, dest):
    ui = unreal.FbxImportUI()
    ui.set_editor_property("import_mesh", True)
    ui.set_editor_property("import_as_skeletal", True)
    ui.set_editor_property("import_animations", False)
    ui.set_editor_property("import_materials", True)
    ui.set_editor_property("import_textures", True)
    ui.set_editor_property("skeleton", skeleton)
    ui.set_editor_property("mesh_type_to_import", unreal.FBXImportType.FBXIT_SKELETAL_MESH)
    ui.set_editor_property("automated_import_should_detect_type", False)
    ui.skeletal_mesh_import_data.set_editor_property("convert_scene", True)
    ui.skeletal_mesh_import_data.set_editor_property("convert_scene_unit", False)  # same as place_performer.py
    ui.skeletal_mesh_import_data.set_editor_property("import_uniform_scale", 100.0)
    name = "SK_" + os.path.splitext(os.path.basename(fbx))[0].replace("SK_", "")
    task = unreal.AssetImportTask()
    for k, v in [("filename", fbx), ("destination_path", dest), ("destination_name", name), ("automated", True),
                 ("replace_existing", True), ("save", True), ("options", ui)]:
        task.set_editor_property(k, v)
    tools().import_asset_tasks([task])
    unreal.EditorAssetLibrary.save_directory(dest, only_if_is_dirty=False, recursive=True)
    for p in task.get_editor_property("imported_object_paths"):
        a = unreal.EditorAssetLibrary.load_asset(p)
        if isinstance(a, unreal.SkeletalMesh):
            log(f"imported dancer mesh {p}")
            return a
    raise RuntimeError(f"no skeletal mesh came out of {fbx}")


def shadow_material(dest):
    path = f"{dest}/M_ShadowDancer"
    if unreal.EditorAssetLibrary.does_asset_exist(path):
        return unreal.EditorAssetLibrary.load_asset(path)
    mel = unreal.MaterialEditingLibrary
    mat = tools().create_asset("M_ShadowDancer", dest, unreal.Material, unreal.MaterialFactoryNew())
    col = mel.create_material_expression(mat, unreal.MaterialExpressionConstant3Vector, -300, 0)
    col.set_editor_property("constant", unreal.LinearColor(0.01, 0.01, 0.012, 1))
    mel.connect_material_property(col, "", unreal.MaterialProperty.MP_BASE_COLOR)
    rough = mel.create_material_expression(mat, unreal.MaterialExpressionConstant, -300, 200)
    rough.set_editor_property("r", 0.45)
    mel.connect_material_property(rough, "", unreal.MaterialProperty.MP_ROUGHNESS)
    mel.recompile_material(mat)
    unreal.EditorAssetLibrary.save_loaded_asset(mat)
    return mat


def fr(ms):
    return unreal.FrameNumber(int(round(ms / 1000.0 * FPS)))


def add_key(ch, ms, v, linear=True):
    try:
        ch.add_key(fr(ms), v, interpolation=unreal.MovieSceneKeyInterpolation.LINEAR if linear else unreal.MovieSceneKeyInterpolation.CONSTANT)
    except TypeError:
        ch.add_key(fr(ms), v)


def lerp_keys(keys, ms):
    """keys: sorted [(ms, x, y, z)], piecewise linear."""
    if ms <= keys[0][0]:
        return keys[0][1:]
    for (t0, *a), (t1, *b) in zip(keys, keys[1:]):
        if t0 <= ms <= t1:
            f = (ms - t0) / max(t1 - t0, 1e-6)
            return tuple(a[i] + (b[i] - a[i]) * f for i in range(3))
    return keys[-1][1:]


def dedupe(keys):
    out = {}
    for k in sorted(keys, key=lambda k: k[0]):
        out[int(round(k[0]))] = k[1:]
    return [(t, *v) for t, v in sorted(out.items())]


def clip_for(moves, clips_map, clips, default):
    """(clip, rate, move) for a list of move names: the first move with its own clip; all holds -> the idle clip
    (she breathes and shifts her weight) or, without one, a held frame; else the default dance clip."""
    for m in moves or []:
        # a move from the song's clips map, or straight from the move library (content/choreo/moves.json):
        # "HipHopFull" plays A_<Performer>_HipHopFull
        c = clips_map.get(m) or next((k for k in clips if k.endswith("_" + m) and k.startswith("A_")), None)
        if c and c in clips and m not in ("walk", "strut", "walk_slow") + HOLD:
            return clips[c], 1.0, m
    if moves and all(m in HOLD for m in moves):
        idle = clips.get(clips_map.get("idle") or "")
        return (idle, 1.0, "idle") if idle else (default, 0.01, "pose")
    return default, 1.0, None


def routine_spans(routine, song_off, clips, rename=None, lag_ms=0.0):
    """A plan routine (pipeline/tools/make_routines.py) -> [(ms0, ms1, clip, rate, lag_ms)] on the show clock.
    lag_ms (show time, e.g. a canon dancer's delay) and the result follow anim_track's convention: the clip starts lag_ms *before* its beginning, so a phrase that starts
    offsetS into its move has lag -offsetS*1000."""
    out = []
    for ph in routine or []:
        name = ph["clip"] if not rename else rename(ph["clip"])
        clip = clips.get(name)
        if not clip:
            continue
        rate = ph.get("rate", 1.0)
        out.append((song_off + ph["startMs"], song_off + ph["endMs"], clip, rate,
                    lag_ms * rate - ph.get("offsetS", 0.0) * 1000.0))
    return out


def set_ease(sec, ease_in_ms, ease_out_ms):
    try:
        e = sec.get_editor_property("easing")
        if ease_in_ms:
            e.set_editor_property("manual_ease_in", True)
            e.set_editor_property("manual_ease_in_duration", int(ease_in_ms * TICKS_PER_MS[0]))
        if ease_out_ms:
            e.set_editor_property("manual_ease_out", True)
            e.set_editor_property("manual_ease_out_duration", int(ease_out_ms * TICKS_PER_MS[0]))
        sec.set_editor_property("easing", e)
        return True
    except Exception as ex:
        if not getattr(set_ease, "warned", False):
            log(f"note: no crossfades between moves on this engine ({ex}); moves cut on the beat instead")
            set_ease.warned = True
        return False


def import_lips(folder, prefix, skeleton, dest):
    """Lip-sync clips (pipeline/show/lip_sync.py: only the jaw moves) -> additive animations {name: AnimSequence}."""
    out = {}
    for fbx in sorted(glob.glob(os.path.join(folder, f"{prefix}Lips_*.fbx"))):
        anim = import_anim(fbx, skeleton, dest)
        try:
            anim.set_editor_property("additive_anim_type", unreal.AdditiveAnimationType.AAT_LOCAL_SPACE_BASE)
            anim.set_editor_property("ref_pose_type", unreal.AdditiveBasePoseType.ABPT_REF_POSE)
            unreal.EditorAssetLibrary.save_loaded_asset(anim)
        except Exception as ex:
            log(f"note: could not make {anim.get_name()} additive ({ex}); skipping lip sync")
            continue
        out[os.path.splitext(os.path.basename(fbx))[0]] = anim
    return out


def anim_track(binding, spans, additive=()):
    """spans: [(ms0, ms1, clip, rate[, start_offset_ms])] -> one skeletal animation track. Two different clips back
    to back crossfade over BLEND_MS (the next one starts a little early on the other row and eases in).
    additive: [(ms0, ms1, clip)] laid over the body on row 2 (lip sync: the jaw only)."""
    merged = []
    for s in spans:
        s = tuple(s) + (0,) * (5 - len(s))
        if s[1] - s[0] < 1:
            continue
        m = merged[-1] if merged else None
        if m and m[2] is s[2] and abs(m[3] - s[3]) < 1e-6 and m[4] == s[4] and abs(m[1] - s[0]) < 1:
            merged[-1] = (m[0], s[1], m[2], m[3], m[4])
        else:
            merged.append(s)
    st = binding.add_track(unreal.MovieSceneSkeletalAnimationTrack)
    prev_sec, prev_end, prev_clip, row = None, None, None, 0
    for s0, s1, clip, rate, offset in merged:
        if fr(s1).value <= fr(s0).value:
            continue
        blend = 0
        if prev_sec is not None and abs(prev_end - s0) < 1 and clip is not prev_clip:
            blend = min(BLEND_MS, (s1 - s0) / 3)
        if blend:  # start early (on the other row) and keep the clip's timing at the original start
            s0 -= blend
            offset += blend * rate
            row = 1 - row
        else:
            row = 0
        sec = st.add_section()
        sec.set_range(fr(s0).value, fr(s1).value)
        try:
            sec.set_row_index(row)
        except Exception:
            pass
        if blend and set_ease(sec, blend, 0):
            set_ease(prev_sec, 0, blend)
        prev_sec, prev_end, prev_clip = sec, s1, clip
        params = sec.get_editor_property("params")
        params.set_editor_property("animation", clip)
        params.set_editor_property("play_rate", rate)
        if offset:  # where in the clip this section starts (canon lag, a routine phrase's place in its move);
            # the offset is clip time in the sequence's ticks
            off = unreal.FrameNumber(int((-offset % (clip.get_editor_property("sequence_length") * 1000.0)) * TICKS_PER_MS[0]))
            for prop in ("first_loop_start_frame_offset", "start_frame_offset"):
                try:
                    params.set_editor_property(prop, off)
                    break
                except Exception:
                    continue
        sec.set_editor_property("params", params)
    for s0, s1, clip in additive:
        sec = st.add_section()
        sec.set_range(fr(s0).value, fr(s1).value)
        try:
            sec.set_row_index(2)
        except Exception:
            pass
        params = sec.get_editor_property("params")
        params.set_editor_property("animation", clip)
        sec.set_editor_property("params", params)
    return len(merged)


def transform_track(binding, end_frame, loc_keys, yaw_keys, scale=1.0):
    tt = binding.add_track(unreal.MovieScene3DTransformTrack)
    ts = tt.add_section()
    ts.set_range(0, end_frame)
    ch = ts.get_all_channels()
    for ms, x, y, z in loc_keys:
        add_key(ch[0], ms, x)
        add_key(ch[1], ms, y)
        add_key(ch[2], ms, z)
    add_key(ch[3], 0, 0.0)
    add_key(ch[4], 0, 0.0)
    for ms, yaw in yaw_keys:
        add_key(ch[5], ms, yaw)
    for i in (6, 7, 8):
        add_key(ch[i], 0, scale)


def visibility_track(binding, end_frame, vis_keys):
    try:
        vt = binding.add_track(unreal.MovieSceneVisibilityTrack)
    except Exception as e:
        log(f"no visibility track ({e}); parked dancers stay visible in the wings")
        return
    vs = vt.add_section()
    vs.set_range(0, end_frame)
    ch = vs.get_all_channels()[0]
    for ms, v in vis_keys:
        try:
            ch.add_key(fr(ms), bool(v))
        except Exception:
            ch.add_key(fr(ms), bool(v), 0.0)


def unwrap(prev, yaw):
    while yaw - prev > 180:
        yaw -= 360
    while yaw - prev < -180:
        yaw += 360
    return yaw


WALK_ON_HOLD_MS = 2500  # she stands in the dressing room a moment before setting off
WALK_ON_SETTLE_MS = 1500  # on her mark, a breath before the first song
WALK_ON_EASE_MS = 600  # speeding up out of the room and slowing onto the mark


def walk_on_ms(pts, speed):
    """How long the backstage walk takes at a human pace (cm points), easing in and out."""
    d = sum(math.dist(p, q) for p, q in zip(pts, pts[1:])) / 100.0
    return d / speed * 1000.0 + WALK_ON_EASE_MS


def key_walk_on(pts, speed, t0, key, turn, to_yaw, clip, natural_speed):
    """Key her walk along pts (world cm) from t0: ease out of the room, cruise, turn at each corner (into the
    tunnel, up the ramp, onto the deck), ease onto the mark. Returns the walk span for the animation track."""
    seg = [math.dist(p, q) / 100.0 for p, q in zip(pts, pts[1:])]
    total, ease = sum(seg), WALK_ON_EASE_MS / 1000.0
    T = total / speed + ease  # trapezoid: half speed on average over each ease

    def time_at(d):  # distance (m) along the path -> ms from t0
        a_d = speed * ease / 2  # metres covered while speeding up (and while slowing down)
        if d <= a_d:
            s = math.sqrt(2 * d * ease / speed)
        elif d >= total - a_d:
            s = T - math.sqrt(max(2 * (total - d) * ease / speed, 0.0))
        else:
            s = ease + (d - a_d) / speed
        return t0 + s * 1000.0

    def at(d):
        acc = 0.0
        for p, q, L in zip(pts, pts[1:], seg):
            if d <= acc + L:
                g = (d - acc) / max(L, 1e-6)
                return tuple(p[i] + (q[i] - p[i]) * g for i in range(3))
            acc += L
        return pts[-1]

    a_d = speed * ease / 2
    ks = [(t0, pts[0])] + [(time_at(d), at(d)) for d in (a_d * 0.25, a_d, total - a_d, total - a_d * 0.25)
                           if 0 < d < total]
    acc, corners = 0.0, []
    for i, L in enumerate(seg):
        if i:  # a corner: key it and turn toward the next leg over about two steps
            tc = time_at(acc)
            ks.append((tc, pts[i]))
            p, q = pts[i], pts[i + 1]
            corners.append((tc, to_yaw(q[0] - p[0], q[1] - p[1])))
        acc += L
    t1 = t0 + T * 1000.0
    ks.append((t1, pts[-1]))
    for ms, v in sorted(ks, key=lambda k: k[0]):
        key(ms, v)
    for tc, yaw in corners:
        turn(tc - 300, tc + 400, yaw)
    turn(t1 - 300, t1 + 500, to_yaw(1, 0))  # arrive facing the crowd
    return (t0, t1, speed / natural_speed(clip), clip)


CONCERT = {"imag": []}  # carried between the acts' passes of one concert (build_concert.py)


def main():
    a = args()
    kit = json.load(open(a.kit))
    marks = {m["id"]: m for m in kit["marks"]}
    if a.setlist:
        sl = json.load(open(a.setlist))
        base = os.path.dirname(os.path.abspath(a.setlist))
        plan_paths = [os.path.join(base, s["plan"]) for s in sl["songs"]]
        songs = [(json.load(open(pp)), repo_path(s["audio"])) for pp, s in zip(plan_paths, sl["songs"])]
        for (p, _), s in zip(songs, sl["songs"]):
            if s.get("changeover"):  # the DJ's changeover song: nobody on the deck, the artist walks on in its outro
                p["changeover"] = True
            if a.act and s.get("act") != a.act:  # another act's song (or the DJ's): she is offstage
                p["offstage"] = True
        if a.act and all(p.get("offstage") for p, _ in songs):
            raise RuntimeError(f"no songs for act {a.act} in {a.setlist}")
        gap = sl.get("gapMs", 3000)
        show_name = sl.get("name", "Show")
    else:
        songs, gap = [(json.load(open(a.plan)), a.audio)], 0
        plan_paths = [a.plan]
        show_name = songs[0][0]["song"].split("(")[0]
    for p, au in songs:
        if not os.path.isfile(au):
            raise RuntimeError(f"song not found: {au} (did git lfs pull run?)")

    les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    if not les.load_level(a.level):
        raise RuntimeError(f"could not load {a.level}")
    sub = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    acts = sub.get_all_level_actors()
    perf = next((x for x in acts if x.get_actor_label() == a.name and isinstance(x, unreal.SkeletalMeshActor)), None)
    if not perf:
        raise RuntimeError(f"no performer labelled {a.name}: run place_performer.py first")
    comp = perf.get_editor_property("skeletal_mesh_component")
    try:
        mesh = comp.get_editor_property("skeletal_mesh_asset")
    except Exception:
        mesh = comp.get_editor_property("skeletal_mesh")
    skeleton = mesh.get_editor_property("skeleton")

    # anchor: kit metres -> world cm, offset so the anchor mark lands where she stands now
    anchor = perf.get_actor_location()
    am = marks[a.anchor_mark]

    def world_pt(x, y, z):
        return (anchor.x + (x - am["x"]) * 100.0, anchor.y - (y - am["y"]) * 100.0, anchor.z + (z - am["z"]) * 100.0)

    def world(mid):
        if isinstance(mid, (list, tuple)):  # kit metres [x, y] (a path mapped from the artist's own video)
            return world_pt(mid[0], mid[1], deck_of(mid[0], mid[1])["z"])
        m = marks[mid]
        return world_pt(m["x"], m["y"], m["z"])

    def to_yaw(dx, dy):  # world direction -> actor yaw (a.yaw faces +X, the audience)
        return math.degrees(math.atan2(dy, dx)) + a.yaw

    decks = [e for e in kit["elements"] if e["kind"] == "deck"]
    main_deck = min((e for e in decks if e["shape"] == "rect"), key=lambda e: e["x"])
    edge_x = world_pt(main_deck["x"] + main_deck["w"] / 2, 0, 0)[0]
    lifts = {e["id"]: e for e in kit["elements"] if e["kind"] == "lift"}

    def deck_of(x, y):
        for e in decks:
            if e["shape"] == "disc" and math.hypot(x - e["x"], y - e["y"]) <= e["r"]:
                return e
        for e in decks:
            if e["shape"] == "rect" and abs(x - e["x"]) <= e["w"] / 2 and abs(y - e["y"]) <= e["d"] / 2:
                return e
        return main_deck

    dest = f"/Game/Shows/{a.name}"
    clips = {}
    # clips go next to her skeleton (/Game/Characters/ArizonaRae/UE4/Anims for the UE4-mannequin rig), so the old
    # Meshy-rig clips in /Game/Characters/ArizonaRae/Anims are never re-imported onto a different skeleton
    anim_dest = skeleton.get_path_name().split(".")[0].rsplit("/", 1)[0] + "/Anims"
    for fbx in sorted(glob.glob(os.path.join(a.anims, f"A_{a.name}_*.fbx"))):
        clips[os.path.splitext(os.path.basename(fbx))[0]] = import_anim(fbx, skeleton, anim_dest)
    if not clips:
        raise RuntimeError(f"no A_{a.name}_*.fbx clips in {a.anims}")
    # clips.json (pipeline/motion/glb_anim_to_fbx.py): how fast each walk cycle covers ground at play rate 1
    side = os.path.join(a.anims, "clips.json")
    info = json.load(open(side)) if os.path.exists(side) else {}
    name_of = {id(v): k for k, v in clips.items()}

    def natural_speed(clip):
        """m/s a walk clip covers at play rate 1 (mocap clips: measured; the old walk: two STEP_M per loop)."""
        sp = (info.get(name_of.get(id(clip), "")) or {}).get("speed_mps")
        return sp or 2 * STEP_M / clip.get_editor_property("sequence_length")
    idle_any = None

    # ---- walk-on: from the dressing room, through the tunnel, to her mark (venue metres, same frame as the kit) ----
    walk_on, walk_on_end = None, 0
    wo_path = repo_path(a.walk_on) if a.walk_on else None
    if wo_path and not os.path.isfile(wo_path):
        log(f"no venue circulation file at {wo_path} (merge the stadium branch first): the show opens on stage")
    elif wo_path and "backstage" not in json.load(open(wo_path)):
        log(f"{wo_path} has no backstage block yet: the show opens on stage")
    elif wo_path:
        bs = json.load(open(wo_path))["backstage"]
        sm = bs.get("stage_mark") or {"id": a.anchor_mark, "at_m": bs["path_m"][-1]}
        mk = marks.get(sm["id"]) or am
        dx, dy, dz = (mk["x"] - sm["at_m"][0], mk["y"] - sm["at_m"][1], mk["z"] - sm["at_m"][2])
        walk_on = [world_pt(x + dx, y + dy, z + dz) for x, y, z in bs["path_m"]]
        walk_ms = walk_on_ms(walk_on, a.walk_on_speed)

    # ---- timeline: songs back to back (after the walk-on; a changeover lasts at least the walk) ----
    # the same for every act of a concert (it depends only on the songs and the walk), so their passes line up
    offsets, t = [], (WALK_ON_HOLD_MS + walk_ms + WALK_ON_SETTLE_MS if walk_on and not songs[0][0].get("changeover") else 0)
    for p, _ in songs:
        offsets.append(t)
        t0_ = t
        t += p["sections"][-1]["endMs"] + gap
        if p.get("changeover") and walk_on:
            t = max(t, t0_ + WALK_ON_HOLD_MS + walk_ms + WALK_ON_SETTLE_MS)
    end_ms = t - gap
    mine = [i for i, (p, _) in enumerate(songs) if not (p.get("changeover") or p.get("offstage"))]
    if walk_on:
        i0 = mine[0]
        if i0 > 0 and songs[i0 - 1][0].get("changeover"):  # timed so she reaches the mark as the DJ's song ends
            co = songs[i0 - 1][0]["sections"][-1]["endMs"]
            walk_start = offsets[i0 - 1] + max(WALK_ON_HOLD_MS, co - WALK_ON_SETTLE_MS - walk_ms)
        elif i0 > 0:
            walk_start = max(0, offsets[i0] - WALK_ON_SETTLE_MS - walk_ms)
        else:
            walk_start = WALK_ON_HOLD_MS
        walk_on_end = walk_start + walk_ms
        log(f"walk-on: {len(walk_on)} points, {sum(math.dist(p, q) for p, q in zip(walk_on, walk_on[1:])) / 100:.1f} m, "
            f"{walk_ms / 1000:.1f} s from the dressing room to {sm['id']}, on her mark at {walk_on_end / 1000:.1f} s")
    # concert: after her last song she walks back to the dressing room (unless she closes the night)
    exit_start = exit_end = None
    if a.act and walk_on and mine[-1] < len(songs) - 1:
        exit_start = offsets[mine[-1]] + songs[mine[-1]][0]["sections"][-1]["endMs"] + WALK_ON_SETTLE_MS
    end_frame = fr(end_ms).value
    slug = "".join(c for c in show_name.title() if c.isalnum())
    if a.act:  # one sequence for the whole concert, in the show's own folder
        dest = "/Game/Shows/Concerts"
    seq_path = f"{dest}/LS_{slug}"
    fresh = not (a.append and unreal.EditorAssetLibrary.does_asset_exist(seq_path))
    if not fresh:
        seq = unreal.EditorAssetLibrary.load_asset(seq_path)
        log(f"adding {a.act or a.name} to {seq_path}")
    else:
        if unreal.EditorAssetLibrary.does_asset_exist(seq_path):
            unreal.EditorAssetLibrary.delete_asset(seq_path)
        seq = tools().create_asset(f"LS_{slug}", dest, unreal.LevelSequence, unreal.LevelSequenceFactoryNew())
    seq.set_display_rate(unreal.FrameRate(FPS, 1))
    try:
        tr = seq.get_tick_resolution()
        TICKS_PER_MS[0] = tr.numerator / tr.denominator / 1000.0
    except Exception:
        pass
    seq.set_playback_start(0)
    seq.set_playback_end(end_frame)

    add_track = getattr(seq, "add_track", None) or seq.add_master_track
    if fresh:
        at = add_track(unreal.MovieSceneAudioTrack)
        for (p, au), off in zip(songs, offsets):
            sound = import_sound(au, f"{dest}/Audio")
            asec = at.add_section()
            asec.set_sound(sound)
            asec.set_range(fr(off).value, fr(off + p["sections"][-1]["endMs"]).value)
    if a.led_reels and not a.no_extras:
        import sv_media
        sv_media.bind(seq, [repo_path(r) for r in a.led_reels.split(",")], REPO, songs, offsets, fr, log)

    # ---- performer path (global ms) ----
    # Human walking: she turns to face where she is going, eases into and out of each walk, plays the walk
    # cycle at the speed she covers ground (no foot sliding; locked to the beat when that is close), steps
    # down/up at the deck edges, and turns back to the section's facing when she arrives.
    keys, yaw_keys, walk_spans, states, lift_events = [], [(0, a.yaw)], [], [], []
    def key(ms, v):
        keys.append((ms, v[0], v[1], v[2]))
    def turn(ms0, ms1, yaw):
        cur = yaw_keys[-1][1]
        if ms0 > yaw_keys[-1][0]:
            yaw_keys.append((ms0, cur))
        yaw_keys.append((max(ms1, ms0 + 1), unwrap(cur, yaw)))
    def facing_yaw(f):
        return {"stage_left": to_yaw(0, -1), "stage_right": to_yaw(0, 1), "upstage": to_yaw(-1, 0)}.get(f, a.yaw)
    walk = None
    if walk_on:
        cm0 = songs[0][0].get("clips", {})
        wc = clips.get(cm0.get("walk") or "") or next(iter(clips.values()))
        idle_any = clips.get(cm0.get("idle") or "") or idle_any
        yaw_keys[0] = (0, to_yaw(walk_on[1][0] - walk_on[0][0], walk_on[1][1] - walk_on[0][1]))
        if walk_start > WALK_ON_HOLD_MS:
            key(0, walk_on[0])  # in the dressing room while the DJ plays
        walk_spans.append(key_walk_on(walk_on, a.walk_on_speed, walk_start, key, turn, to_yaw, wc, natural_speed))
        key(walk_on_end + WALK_ON_SETTLE_MS, walk_on[-1])
    for (p, _), off in zip(songs, offsets):
        if p.get("changeover") or p.get("offstage"):  # the DJ's song or another act's: she is backstage
            continue
        cm = p.get("clips", {})
        dance = clips.get(cm.get("telephone_a") or "") or next(iter(clips.values()))
        walk = clips.get(cm.get("walk") or "", walk or dance)
        idle_any = clips.get(cm.get("idle") or "") or idle_any
        beat_ms = 60000.0 / p["bpm"]

        def walk_clip(style, speed):
            """The walk for a travel: strut -> the confident strut, a slow walk -> the red-carpet walk."""
            if style == "walk" and speed < SLOW_MS and clips.get(cm.get("walk_slow") or ""):
                return clips[cm["walk_slow"]]
            return clips.get(cm.get(style) or "") or walk

        def walk_rate(clip, speed):
            """Play rate so her feet cover the ground she travels; snapped to one step per beat (or per two
            beats on a slow walk) when that is within 20%."""
            nat = natural_speed(clip)
            clip_s = clip.get_editor_property("sequence_length")
            steps = max(2, 2 * round(nat * clip_s / (2 * STEP_M)))  # steps in one loop of the clip
            r = speed / nat
            for per in (1, 2):
                br = clip_s / (steps * per * beat_ms / 1000.0)
                if abs(r / br - 1) < 0.08:  # close enough that the feet don't visibly slide
                    return br
            return r
        first = p["sections"][0]["performer"]
        start = world(first.get("at") or (first.get("travel") or {}).get("from") or a.anchor_mark)
        if keys and math.dist(keys[-1][1:], start) > 50:
            log(f"note: {p['song']} starts away from where the last song ended; she jumps there in the gap")
        key(off, start)
        for s in p["sections"]:
            s0, s1 = off + s["startMs"], off + s["endMs"]
            perf_ = s["performer"]
            clip, rate, _ = clip_for(perf_.get("moves"), cm, clips, dance)
            phrases = routine_spans(perf_.get("routine"), off, clips)
            if phrases:  # a routine: one move per 8- or 16-count, each at the song's tempo
                states += phrases
            else:
                states.append((s0, s1, clip, rate, 0))
            for c in s.get("cues", []):
                m = re.match(r"lift (\S+) (up|down)(?: ([\d.]+) ?m)?", c)
                if m and m.group(1) in lifts:
                    lf = lifts[m.group(1)]
                    h = float(m.group(3)) if m.group(3) else (lf.get("travel_m") or [0, 4])[-1]
                    lift_events.append((s0, m.group(1), h if m.group(2) == "up" else 0.0))
            trs = perf_.get("path") or ([perf_["travel"]] if perf_.get("travel") else [])
            if not trs:
                if perf_.get("facing") == "around":  # in the round: a quarter turn every 4 bars
                    bar_ms = 4 * beat_ms
                    t = s0 + 4 * bar_ms
                    while t + beat_ms < s1:
                        turn(t - beat_ms, t, yaw_keys[-1][1] + 90)
                        t += 4 * bar_ms
                elif s0 >= yaw_keys[-1][0]:
                    turn(s0, s0 + beat_ms, facing_yaw(perf_.get("facing")))
                continue
            for tr in trs:  # one planned travel, or the walks and runs of the artist's own path
                p0, p1 = world(tr["from"]), world(tr["to"])
                t0, t1 = off + tr["startMs"], off + tr["endMs"]
                pauses = [dict(q) for q in sorted(tr.get("pauses", []), key=lambda q: q["atMs"])]
                style = tr.get("style") or "walk"
                lo_v, hi_v = PACE.get(style, PACE["walk"])
                D = math.dist(p0[:2], p1[:2]) / 100.0
                moving = (t1 - t0) - sum(q["forMs"] for q in pauses)
                ramps = 600.0 * (len(pauses) + 1)
                if pauses and D / max((moving - ramps) / 1000.0, 1e-3) > hi_v:
                    # too far to walk at a human pace: shorten the play-to-side pauses (each keeps 2 beats)
                    need = D / hi_v * 1000.0 + ramps
                    spare = sum(q["forMs"] for q in pauses)
                    k = max(0.0, min(1.0, ((t1 - t0) - need) / max(spare, 1)))
                    for q in pauses:
                        q["forMs"] = max(2 * beat_ms, q["forMs"] * k)
                    moving = (t1 - t0) - sum(q["forMs"] for q in pauses)
                elif not pauses and D / max((t1 - t0 - 600) / 1000.0, 1e-3) < lo_v:
                    # a short walk in a long window: she keeps performing and sets off late enough to arrive
                    # on the planned downbeat at her own pace ("move the start, not the speed")
                    pace = natural_speed(walk_clip(style, 1.0))
                    walk_ms = math.ceil((D / max(min(max(pace, lo_v), hi_v), 0.1) * 1000.0 + 600) / beat_ms) * beat_ms
                    t0 = max(t0, t1 - walk_ms)
                    moving = t1 - t0
                at_frac = lambda f: tuple(p0[i] + (p1[i] - p0[i]) * f for i in range(3))
                heading = to_yaw(p1[0] - p0[0], p1[1] - p0[1])
                key(t0, p0)
                cur, done = t0, 0.0
                for q in pauses + [{"atMs": tr["endMs"], "forMs": 0, "action": ""}]:
                    qa = off + q["atMs"]
                    seg = qa - cur
                    f = min(done + seg / max(moving, 1), 1.0)
                    A, B = at_frac(done), at_frac(f)
                    dist = math.dist(A[:2], B[:2]) / 100.0
                    ease = min(600.0, seg / 4)
                    speed = dist / max((seg - ease) / 1000.0, 1e-3)  # cruise speed with the ramps
                    # turn into the walk over the first steps, out of it at the end
                    turn(cur, cur + min(700.0, seg / 3), heading)
                    # ease in / out: accelerate over `ease` ms, cruise, decelerate
                    def along(d_m):
                        g = d_m / max(dist, 1e-6)
                        return tuple(A[i] + (B[i] - A[i]) * g for i in range(3))
                    ramp = speed * ease / 1000.0 / 2  # metres covered while accelerating
                    for k, frac in ((0.5, 0.125), (1.0, 0.5)):
                        key(cur + ease * k, along(ramp * frac / 0.5))
                        key(qa - ease * k, along(dist - ramp * frac / 0.5))
                    key(qa, B)
                    wc = walk_clip(tr.get("style") or "walk", speed)
                    walk_spans.append((cur, qa, walk_rate(wc, speed), wc))
                    act = (q.get("action") or "").lower()
                    face = a.yaw
                    if "left" in act:
                        face = to_yaw(math.cos(math.radians(35)), -math.sin(math.radians(35)))
                    elif "right" in act:
                        face = to_yaw(math.cos(math.radians(35)), math.sin(math.radians(35)))
                    if q["forMs"]:
                        turn(qa - 300, qa + 400, face)
                        key(qa + q["forMs"], B)
                    cur, done = qa + q["forMs"], f
                key(t1, p1)
                end_face = facing_yaw(perf_.get("facing")) if perf_.get("facing") != "around" else a.yaw
                turn(t1 - 300, t1 + 500, end_face)
    if exit_start is not None:  # back to her dressing room: from where she finished to her mark, then the walk-on path
        here = keys[-1][1:]
        back = ([here] if math.dist(here, walk_on[-1]) > 50 else []) + list(reversed(walk_on))
        key(exit_start, here)
        wc = walk or next(iter(clips.values()))
        walk_spans.append(key_walk_on(back, a.walk_on_speed, exit_start, key, turn, to_yaw, wc, natural_speed))
        exit_end = exit_start + walk_on_ms(back, a.walk_on_speed)
        log(f"walk-off: {exit_start / 1000:.1f}-{exit_end / 1000:.1f} s, back to the dressing room")
    key(end_ms, keys[-1][1:])
    keys = dedupe(keys)
    backstage = lambda ms: (walk_on and ms <= walk_on_end) or (exit_start is not None and ms >= exit_start)
    # heights: always the deck she stands on, with a quick step where decks meet
    def kit_of(wx, wy):
        return (am["x"] + (wx - anchor.x) / 100.0, am["y"] - (wy - anchor.y) / 100.0)
    stepped = []
    for k0, k1 in zip(keys, keys[1:] + [None]):
        stepped.append(k0)
        if k1 is None:
            break
        z0, z1 = deck_of(*kit_of(k0[1], k0[2]))["z"], deck_of(*kit_of(k1[1], k1[2]))["z"]
        if abs(z0 - z1) > 0.05 and k1[0] - k0[0] > 300 and not backstage(k0[0]) and not backstage(k1[0]):
            lo, hi = k0[0], k1[0]  # find when she reaches the edge
            for _ in range(30):
                mid = (lo + hi) / 2
                x, y, _ = lerp_keys([k0, k1], mid)
                if abs(deck_of(*kit_of(x, y))["z"] - z0) < 0.05:
                    lo = mid
                else:
                    hi = mid
            for ms in (max(lo - 120, k0[0] + 1), min(hi + 120, k1[0] - 1)):
                x, y, _ = lerp_keys([k0, k1], ms)
                stepped.append((ms, x, y, 0))
    keys = []
    for ms, x, y, z in stepped:
        kx, ky = kit_of(x, y)
        keys.append((ms, x, y, z if backstage(ms) else world_pt(0, 0, deck_of(kx, ky)["z"])[2]))
    keys = dedupe(keys)

    # lifts: height over time; she rides one when she stands on it
    lift_keys = {lid: [(0, 0.0)] for lid in lifts}
    for ms, lid, h in sorted(lift_events):
        prev = lift_keys[lid][-1][1]
        lift_keys[lid] += [(ms, prev), (ms + 4000, h)]
    def lift_h(lid, ms):
        ks = lift_keys[lid]
        h = ks[0][1]
        for (t0, h0), (t1, h1) in zip(ks, ks[1:]):
            if ms >= t1:
                h = h1
            elif ms >= t0:
                h = h0 + (h1 - h0) * (ms - t0) / max(t1 - t0, 1e-6)
                break
        return h
    times = sorted(set([k[0] for k in keys] + [t for ks in lift_keys.values() for t, _ in ks]))
    final = []
    for ms in times:
        x, y, z = lerp_keys(keys, ms)
        for lid, lf in lifts.items():
            lx, ly, _ = world_pt(lf["x"], lf["y"], lf["z"])
            if math.hypot(x - lx, y - ly) <= lf["r"] * 100:
                z += lift_h(lid, ms) * 100
        final.append((ms, x, y, z))
    if lift_events:
        log(f"lift cues: {[(round(t / 1000, 1), l, h) for t, l, h in sorted(lift_events)]}")

    # the lift columns' faces are LED: they play the show's own video like the band risers (each act's visuals in
    # its own set), not the kit's fixed Riot Red emissive, which read pink. Rob, 2026-12-09: "the b stage when it
    # lifts up the leds need to match my set production it shouldnt be pink like with Arizona".
    led_mi = "/Game/Production/Materials/MI_Prod_LED_Riser"
    if lifts and unreal.EditorAssetLibrary.does_asset_exist(led_mi):
        mi = unreal.EditorAssetLibrary.load_asset(led_mi)
        for lid in lifts:
            la = next((x for x in acts if x.get_actor_label() == f"{kit['stageKit']}_{lid}"), None)
            if la:
                smc = la.get_editor_property("static_mesh_component")
                for i in range(max(1, smc.get_num_materials())):
                    smc.set_material(i, mi)
                log(f"lift {lid}: LED faces play the show visuals ({led_mi})")
    elif lifts:
        log("lift LEDs: run build_production.py --steps led first (MI_Prod_LED_Riser); the lift keeps the kit colour")

    # the lift columns themselves: grow from the floor so the riser carries her up (no gap underneath)
    for lid, ks in lift_keys.items():
        if len(ks) < 2:
            continue
        la = next((x for x in acts if x.get_actor_label() == f"{kit['stageKit']}_{lid}"), None)
        if not la:
            log(f"lift actor {kit['stageKit']}_{lid} not found in the level; she rises without it")
            continue
        try:
            la.get_editor_property("static_mesh_component").set_mobility(unreal.ComponentMobility.MOVABLE)
        except Exception as e:
            log(f"could not make {lid} movable: {e}")
        base, s3 = la.get_actor_location(), la.get_actor_scale3d()
        _, ext = la.get_actor_bounds(False)
        h_cm = max(2 * ext.z, 1.0)
        # one binding for the lift in the whole concert: a second act's pass adds its keys to the first act's track.
        # Two bindings each with their own transform track fought, and the first act's (lift down) won, so Rob
        # floated 4 m over a lift that never rose (Black Eden, 2026-12-10 preview frames)
        lc = None
        try:
            for bd in seq.get_bindings():
                if str(bd.get_display_name()) == la.get_actor_label():
                    trs = bd.find_tracks_by_type(unreal.MovieScene3DTransformTrack)
                    if trs and trs[0].get_sections():
                        lc = trs[0].get_sections()[0].get_all_channels()
                        trs[0].get_sections()[0].set_range(0, end_frame)
                        log(f"lift {lid}: adding to the earlier act's lift track")
                        break
        except Exception as e:
            log(f"lift {lid}: could not look for an earlier lift track ({e})")
        if lc is None:
            lb = seq.add_possessable(la)
            lt = lb.add_track(unreal.MovieScene3DTransformTrack)
            ls = lt.add_section()
            ls.set_range(0, end_frame)
            lc = ls.get_all_channels()
        add_key(lc[0], 0, base.x)
        add_key(lc[1], 0, base.y)
        r = la.get_actor_rotation()
        add_key(lc[3], 0, r.roll)
        add_key(lc[4], 0, r.pitch)
        add_key(lc[5], 0, r.yaw)
        add_key(lc[6], 0, s3.x)
        add_key(lc[7], 0, s3.y)
        for ms, hm in ks:
            add_key(lc[2], ms, base.z + hm * 100 / 2)
            add_key(lc[8], ms, s3.z * (h_cm + hm * 100) / h_cm)
        log(f"lift {lid} keyed: {[(round(t / 1000, 1), h) for t, h in ks]}")

    binding = seq.add_possessable(perf)
    transform_track(binding, end_frame, final, dedupe(sorted(yaw_keys)))
    on0 = (walk_start if walk_on else offsets[mine[0]]) if a.act else 0
    on1 = (exit_end if exit_end is not None else end_ms + 60000) if a.act else end_ms + 60000
    if a.act:  # seen only from her walk-on to her walk-off; the other acts have the stage
        visibility_track(binding, end_frame, [(0, False), (on0, True), (on1, False)])
    cam = sv_imag.find_camera(sub.get_all_level_actors())
    if a.act:  # the IMAG camera follows whoever is on: collected over the passes, keyed by the last one
        CONCERT["imag"] += [k for k in final if on0 <= k[0] <= on1]
        if cam and not a.no_extras:
            log(f"IMAG camera: {sv_imag.bind(seq, cam, sorted(CONCERT['imag']), end_frame, FPS)} keys")
    elif cam:  # the IMAG camera from build_production.py follows her, so the screens show her all night
        log(f"IMAG camera: {sv_imag.bind(seq, cam, final, end_frame, FPS)} keys")
    # animation: walk while travelling (step per beat), the section's clip or a held pose otherwise
    bounds = sorted(set([s[0] for s in states] + [s[1] for s in states] + [w[0] for w in walk_spans] + [w[1] for w in walk_spans]))
    spans = []
    for b0, b1 in zip(bounds, bounds[1:]):
        mid = (b0 + b1) / 2
        w = next((w for w in walk_spans if w[0] <= mid < w[1]), None)
        st = next((s for s in states if s[0] <= mid < s[1]), None)
        if w:
            spans.append((b0, b1, w[3], w[2]))
        elif st:  # keep the phrase's place in its clip when a walk cuts into it
            lag = st[4] - (b0 - st[0]) * st[3]
            spans.append((b0, b1, st[2], st[3], lag))
        elif idle_any:  # gap between songs: she stands and breathes
            spans.append((b0, b1, idle_any, 1.0))
        else:  # gap between songs: hold
            prev = spans[-1] if spans else (0, 0, next(iter(clips.values())), 0.01)
            spans.append((b0, b1, prev[2], 0.01))
    # lip sync: the song's jaw clip over the body (Lips/ next to the anims folder)
    lips_dir = os.path.join(os.path.dirname(os.path.normpath(a.anims)), "Lips")
    lips = import_lips(lips_dir, f"A_{a.name}_", skeleton, anim_dest) if os.path.isdir(lips_dir) else {}
    lip_spans = [(off, off + p["sections"][-1]["endMs"], lips[p["lips"]]) for (p, _), off in zip(songs, offsets)
                 if p.get("lips") in lips]
    if lips:
        log(f"lip sync: {len(lip_spans)} of {len(songs)} songs")
    log(f"performer: {len(final)} keys, {len(walk_spans)} walks, "
        f"{anim_track(binding, spans, lip_spans)} animation sections")

    # ---- dancers ----
    people, zoff, dclips, per = [], [], clips, []
    if a.dancer_dir and not a.no_dancers:
        people, per = dancer_dir(a, skeleton, clips, info, name_of, songs)
    elif a.dancer_anims and not a.no_dancers:
        people, zoff, dclips = dancer_people(a, clips, info, name_of)
        if people:
            walk = dclips.get(name_of.get(id(walk), ""), walk)
    dlabel = f"SV_Dancer_{a.act}_" if a.act else "SV_Dancer_"
    for x in acts:
        lb = x.get_actor_label()
        # an act's pass clears its own dancers; the first pass of a concert (no --append) and every standalone build
        # clear every dancer, and old standalone-build dancers (SV_Dancer_NN, no act) always go: left in the level
        # with no sequence driving them they stood on the stage in their bind pose, arms out, through the whole
        # concert (the "warped characters" in the 2026-12-10 preview frames)
        stale = re.match(r"SV_Dancer_\d+$", lb) is not None
        mine = lb.startswith(dlabel) if (a.act and getattr(a, "append", False)) else lb.startswith("SV_Dancer_")
        if stale or mine or (isinstance(x, unreal.LevelSequenceActor) and lb.startswith("SV_Show_")):
            sub.destroy_actor(x)
    n = 0 if a.no_dancers else min(MAX_DANCERS, max([(s.get("dancers") or {}).get("count", 0) for p, _ in songs
                                                     if not (p.get("changeover") or p.get("offstage")) for s in p["sections"]] + [0]))
    if n:
        build_dancers(a, n, songs, offsets, end_ms, end_frame, seq, sub, mesh, skeleton, dclips, dest, kit,
                      marks, world_pt, to_yaw, deck_of, main_deck, walk, natural_speed, people, zoff, per)

    # ---- realism pass: skin with subsurface scattering, matte fabric, for her and the dancers ----
    if not a.no_realism:
        import sv_band
        sv_band.person_look(perf.get_editor_property("skeletal_mesh_component"), a.name, log)
        for x in sub.get_all_level_actors():
            if x.get_actor_label().startswith("SV_Dancer_") and isinstance(x, unreal.SkeletalMeshActor):
                sv_band.person_look(x.get_editor_property("skeletal_mesh_component"), x.get_actor_label(), log)

    # ---- the band and DJ on their risers ----
    if a.band and not a.no_extras:
        import sv_band
        sv_band.build({"a": argparse.Namespace(band=repo_path(a.band)), "seq": seq, "sub": sub, "songs": songs,
                       "plan_paths": plan_paths, "offsets": offsets, "end_ms": end_ms, "world_pt": world_pt,
                       "to_yaw": to_yaw, "anim_track": anim_track, "import_anim": import_anim, "log": log})

    # ---- pyro and CO2 (pipeline/show/sfx.py): units on the stage, keyed on the lighting clock below ----
    fx_keys = {}
    if a.sfx and not a.no_extras:
        import sv_sfx
        fx_keys = sv_sfx.build({"a": argparse.Namespace(sfx=repo_path(a.sfx)), "seq": seq, "sub": sub, "songs": songs,
                                "offsets": offsets, "world_pt": world_pt, "fr": fr, "fps": FPS, "kit": kit,
                                "import_sound": import_sound, "log": log, "repo": REPO, "dest": dest})

    # ---- lighting: the rig from build_production.py runs the lighting script, locked to these songs ----
    lm = sv_lights.manifest_for(REPO, kit["stageKit"])
    if a.no_extras:
        pass
    elif lm and unreal.EditorAssetLibrary.does_asset_exist(sv_lights.MPC_PATH):
        script = os.path.join(os.path.dirname(os.path.abspath(a.setlist or a.plan)), "lighting_script.md")
        sv_lights.bind(seq, lm, [(p, off) for (p, _), off in zip(songs, offsets)], FPS,
                       sv_lights.find_real_lights(sub.get_all_level_actors()), log, script, show_name,
                       extra_scalars=fx_keys)
        log(f"lighting script: {script}")
    else:
        log("no show lighting rig in this level yet (build_production.py --steps lights): the show runs without cues")

    unreal.EditorAssetLibrary.save_loaded_asset(seq)
    lsa = sub.spawn_actor_from_class(unreal.LevelSequenceActor, unreal.Vector(0, 0, 0))
    lsa.set_actor_label(f"SV_Show_{slug}")
    lsa.set_folder_path(f"Show/{kit['stageKit']}/Sequences")
    lsa.set_sequence(seq)
    ps = lsa.get_editor_property("playback_settings")
    ps.set_editor_property("auto_play", True)
    lsa.set_editor_property("playback_settings", ps)
    les.save_current_level()
    log(f"{'act ' + a.act + ' added' if a.act else 'show built'}: {seq_path}, {len(songs)} song(s), {end_ms / 1000:.1f} s, {n} dancers. Press Play to watch from the front row.")


def formation(kind, n, mark, deck, prev):
    """n dancer spots (kit metres x, y, facing) around a mark. +x is toward the audience; -x is upstage."""
    mx, my = mark["x"], mark["y"]
    narrow = deck["shape"] == "rect" and min(deck["w"], deck["d"]) < 6
    if kind == "none" and prev:
        return prev
    if narrow:  # runway: single file along it, upstage of the mark
        return [(mx - 2.0 * (i + 1), my + (0.6 if i % 2 else -0.6), None) for i in range(n)]
    if kind in ("circle", "canon") and (deck["shape"] == "disc" or kind == "circle"):
        r = min(5.0, deck.get("r", 6) - 1.5) if deck["shape"] == "disc" else 3.5
        return [(mx + r * math.cos(2 * math.pi * i / n), my + r * math.sin(2 * math.pi * i / n), "out") for i in range(n)]
    spots = []
    for i in range(n):
        side = -1 if i % 2 else 1
        k = i // 2 + 1
        if kind == "v":
            spots.append((mx - 1.6 * k, my + side * 1.6 * k, None))
        elif kind == "stagger":
            row = i % 2
            col = i // 2 - (math.ceil(n / 2) - 1) / 2
            spots.append((mx - 2.5 - 2.0 * row, my + 2.2 * col + (1.1 if row else 0), None))
        elif kind == "diamond":
            ring = [(-1.8, 1.8), (-1.8, -1.8), (-3.6, 0), (-3.6, 3.6), (-3.6, -3.6), (-5.4, 1.8), (-5.4, -1.8), (-7.2, 0)]
            dx, dy = ring[i % len(ring)]
            spots.append((mx + dx, my + dy, None))
        elif kind == "split_wings":
            spots.append((mx - 2.5 - (k % 2) * 1.5, my + side * (7.0 + 1.8 * (k - 1)), None))
        elif kind == "flank":
            spots.append((mx - 0.8 * k, my + side * (1.8 + 1.5 * (k - 1)), None))
        else:  # line (and canon off a disc)
            col = i - (n - 1) / 2
            spots.append((mx - 3.0, my + 2.0 * col, None))
    return spots


def pelvis_cm(skel):
    try:
        pose = unreal.AnimPoseExtensions.get_reference_pose(skel)
        return unreal.AnimPoseExtensions.get_bone_pose(pose, "pelvis", unreal.AnimPoseSpaces.WORLD).translation.z
    except Exception:
        return None


def dancer_people(a, clips, info, name_of):
    """The scanned people as dancers: their meshes, a height fix each, and the dancer clips (A_Dancer_*, made on the
    first person's skeleton) keyed by the performer's clip names, so the plans' moves find them."""
    names = [n.strip() for n in (a.dancer_people or ",".join(DANCER_PEOPLE)).split(",") if n.strip()]
    people = [unreal.EditorAssetLibrary.load_asset(f"{PEOPLE_DIR}/{n}/{n}") for n in names
              if unreal.EditorAssetLibrary.does_asset_exist(f"{PEOPLE_DIR}/{n}/{n}")]
    if not people:
        log(f"dancers: no scanned people in {PEOPLE_DIR}; using shadow dancers")
        return [], [], clips
    dskel = people[0].get_editor_property("skeleton")
    for m in people[1:]:  # their skeleton assets share the UE4 mannequin layout: let them play each other's clips
        sk = m.get_editor_property("skeleton")
        if sk != dskel:
            for x, y in ((sk, dskel), (dskel, sk)):
                have = [str(c) for c in x.get_editor_property("compatible_skeletons")]
                if not any(y.get_path_name() in c for c in have):
                    x.add_compatible_skeleton(y)
                    unreal.EditorAssetLibrary.save_loaded_asset(x)
    folder = repo_path(a.dancer_anims)
    raw = {}
    for fbx in sorted(glob.glob(os.path.join(folder, "A_Dancer_*.fbx"))):
        raw[os.path.splitext(os.path.basename(fbx))[0]] = import_anim(fbx, dskel, "/Game/Characters/Dancers/Anims")
    side = os.path.join(folder, "clips.json")
    dinfo = json.load(open(side)) if os.path.exists(side) else {}
    info.update(dinfo)
    name_of.update({id(v): k for k, v in raw.items()})
    dclips = {k.replace("A_Dancer_", f"A_{a.name}_"): v for k, v in raw.items()}
    # the clips put the pelvis at the first person's height; raise/lower each other person by the difference
    base = pelvis_cm(dskel) or 0.0
    zoff = [(pelvis_cm(m.get_editor_property("skeleton")) or base) - base for m in people]
    log(f"dancers: {len(people)} scanned people ({', '.join(p.get_name() for p in people)}), {len(raw)} moves, "
        f"height fixes {[round(z, 1) for z in zoff]} cm")
    return people, zoff, {**clips, **dclips}


def dancer_dir(a, skeleton, clips, info, name_of, songs):
    """The artist's own dancers (--dancer-dir): their meshes on the performer's skeleton (same UE4 layout, so every
    clip plays on every body) and, per dancer, the clip map with her own takes in place of the performer's."""
    folder = repo_path(a.dancer_dir)
    base = os.path.basename(os.path.normpath(folder))
    want = {"Walk", "Idle"}
    for p, _ in songs:  # only the moves the dancers dance (an Intel Mac imports each FBX slowly)
        for s in p["sections"]:
            d = s.get("dancers") or {}
            want |= set(d.get("moves") or []) | {ph["move"] for ph in d.get("routine") or []}
    side = os.path.join(folder, "Anims", "clips.json")
    dinfo = json.load(open(side)) if os.path.exists(side) else {}
    meshes, per = [], []
    for fbx in sorted(glob.glob(os.path.join(folder, "SK_*_UE4.fbx"))):
        who = os.path.basename(fbx)[3:-8]
        meshes.append(import_dancer_fbx(fbx, skeleton, f"/Game/Characters/{base}"))
        own = {}
        for f in sorted(glob.glob(os.path.join(folder, "Anims", f"A_{who}_*.fbx"))):
            mv = os.path.splitext(os.path.basename(f))[0][len(f"A_{who}_"):]
            if mv in want:
                c = import_anim(f, skeleton, f"/Game/Characters/{base}/Anims")
                name_of[id(c)] = f"A_{who}_{mv}"
                info[f"A_{who}_{mv}"] = dinfo.get(f"A_{who}_{mv}", {})
                own[mv] = c
        m = {**clips, **{f"A_{a.name}_{mv}": c for mv, c in own.items()}}
        m["__walk"], m["__idle"] = own.get("Walk"), own.get("Idle")
        per.append(m)
        log(f"dancers: {who}, {len(own)} of her own moves")
    return meshes, per


def build_dancers(a, n, songs, offsets, end_ms, end_frame, seq, sub, mesh, skeleton, clips, dest, kit,
                  marks, world_pt, to_yaw, deck_of, main_deck, walk, natural_speed, people=(), zoff=(), per=()):
    shadow = None
    if per:
        dmesh = people[0]
    elif people:
        dmesh = people[0]
    elif a.dancer_mesh:
        dmesh = unreal.EditorAssetLibrary.load_asset(a.dancer_mesh)
    elif a.dancer_fbx:
        dmesh = import_dancer_fbx(a.dancer_fbx, skeleton, "/Game/Characters/Dancers")
    else:
        dmesh, shadow = mesh, shadow_material(dest)
        log("dancers: shadow dancers (her mesh in solid black); pass --dancer-mesh for a real dancer")
    wing_y = main_deck["d"] / 2 - 1.0
    runway = next((e for e in kit["elements"] if e["kind"] == "deck" and e["shape"] == "rect" and min(e["w"], e["d"]) < 6), None)

    def z_of(x, y):
        return deck_of(x, y)["z"]

    def route(src, tgt, i):
        """Kit-metre waypoints from src to tgt; changing decks goes along the runway, never over the crowd."""
        pts = [src[:2]]
        ds, dt = deck_of(*src[:2]), deck_of(*tgt[:2])
        if runway and ds is not dt:
            lane = runway["y"] + (0.6 if i % 2 else -0.6)
            x0, x1 = runway["x"] - runway["w"] / 2 + 0.5, runway["x"] + runway["w"] / 2 - 0.5
            entry, exit_ = (x0, x1) if tgt[0] > src[0] else (x1, x0)
            if ds is not runway:  # step onto the runway at the near end
                pts.append((entry, lane))
            if dt is not runway:  # and off it at the far end
                pts.append((exit_, lane))
        pts.append(tgt[:2])
        return pts

    up_x = main_deck["x"] - main_deck["w"] / 2 + 0.5  # the upstage edge: the dancers' entrance behind the set
    lo_x, hi_x = main_deck["x"] - main_deck["w"] / 2 + 1, main_deck["x"] + main_deck["w"] / 2 - 1

    def way_off(pt, i):
        """The nearer of the wing on pt's side and the upstage entrance behind pt (kit metres, main deck)."""
        if deck_of(*pt[:2]) is not main_deck:  # coming back from the runway / B-stage: judge from its top end
            pt = (lo_x if not runway else runway["x"] - runway["w"] / 2, runway["y"] + (0.6 if i % 2 else -0.6) if runway else 0)
        wing = (min(max(pt[0], lo_x), hi_x), wing_y if pt[1] >= 0 else -wing_y)
        up_w = 6.0 if getattr(a, "band", None) else wing_y  # with the band on, only the centre gap is open upstage
        up = (up_x, max(-up_w, min(up_w, pt[1])))
        return min((wing, up), key=lambda q: math.hypot(q[0] - pt[0], q[1] - pt[1]))

    loc = [[] for _ in range(n)]   # (ms, (wx, wy, wz))
    yaw = [[] for _ in range(n)]   # (ms, yaw)
    vis = [[(0, False)] for _ in range(n)]
    anim = [[] for _ in range(n)]  # (ms0, ms1, clip, rate, offset_ms)
    cur = [None] * n               # (x, y, yaw) in kit metres, None when offstage
    busy = [0.0] * n               # a long crossing can run past its section; the next one starts after it
    last_walk = [walk] * n         # each dancer's own walk clip, for walking off after the act's last song

    def send_off(t0, i):
        """Walk dancer i off to the nearer wing from wherever they stand, then hide them. Without this a dancer
        still on stage when the act's set ends stood there in her bind pose (arms out) through the DJ changeover
        and the next act's set (Rob 2026-12-09: "warped characters"; seen in the 2026-12-10 preview frames)."""
        src = cur[i]
        tgt = (*way_off(src, i), a.yaw)
        pts = route(src, tgt, i)
        lens = [math.hypot(q[0] - p_[0], q[1] - p_[1]) for p_, q in zip(pts, pts[1:])]
        dist = sum(lens)
        move = max(dist / WALK_MS * 1000.0, 500.0)
        t = max(t0, busy[i]) + (i % 4) * 300
        loc[i].append((t, world_pt(src[0], src[1], z_of(*src[:2]))))
        m0 = t
        for (p_, q), L in zip(zip(pts, pts[1:]), lens):
            if L < 1e-3:
                continue
            dt = move * L / dist
            ws, we = world_pt(p_[0], p_[1], 0), world_pt(q[0], q[1], 0)
            hy = to_yaw(we[0] - ws[0], we[1] - ws[1])
            yaw[i].append((t + min(250, dt / 3), hy))
            t += dt
            loc[i].append((t, world_pt(q[0], q[1], z_of(*q))))
        anim[i].append((m0, t, last_walk[i], dist / max(move / 1000.0, 1e-3) / natural_speed(last_walk[i]), 0))
        vis[i].append((t, False))
        loc[i].append((t + 40, world_pt(tgt[0], tgt[1], -100.0)))  # parked under the deck as well as hidden
        busy[i] = t + 40
        cur[i] = None

    for (p, _), off in zip(songs, offsets):
        if p.get("changeover") or p.get("offstage"):  # the DJ's song or another act's: the dancers are off
            gone = [i for i in range(n) if cur[i] is not None]
            for i in gone:
                send_off(off, i)
            if gone:
                log(f"dancers: {len(gone)} walk off as {p.get('song', 'the next song')} starts ({off / 1000:.0f} s)")
            continue
        cm = p.get("clips", {})

        def kit_of(cl):  # (dance, walk, idle, groove_b, still, still_rate) from one dancer's clip map
            dance = cl.get(cm.get("telephone_a") or "") or next(iter(clips.values()))
            dwalk = cl.get("__walk") or cl.get(cm.get("walk") or "") or walk
            idle = cl.get(cm.get("idle") or "") or cl.get("__idle")
            groove_b = cl.get(cm.get("groove_b") or "")
            still, still_rate = (idle, 1.0) if idle else (dance, 0.01)  # standing, waiting, offstage
            return dance, dwalk, idle, groove_b, still, still_rate
        dance, dwalk, idle, groove_b, still, still_rate = kit_of(clips)
        beat = 60000.0 / p["bpm"]
        prev_spots = None
        for s in p["sections"]:
            d = s.get("dancers") or {"count": 0, "formation": "none"}
            s0, s1 = off + s["startMs"], off + s["endMs"]
            cnt = min(n, d.get("count", 0))
            at = d.get("at") or s["performer"].get("at")
            if isinstance(at, (list, tuple)):  # a point mapped from the artist's own video: dance around it
                mark = {"x": at[0], "y": at[1], "z": deck_of(at[0], at[1])["z"]}
            else:
                mark = marks.get(at or "") or marks.get("center") or next(iter(marks.values()))
            deck = deck_of(mark["x"], mark["y"])
            keep = prev_spots if prev_spots and len(prev_spots) == cnt else None
            spots = formation(d.get("formation", "line"), cnt, mark, deck, keep) if cnt else []
            prev_spots = spots
            clip0, rate0, mv = clip_for(d.get("moves"), cm, clips, dance)
            canon = d.get("formation") == "canon"
            for i in range(n):
                ci = per[i % len(per)] if per else clips
                if per:  # her own versions of the moves (his takes on her body, her walk, her idle)
                    dance, dwalk, idle, groove_b, still, still_rate = kit_of(ci)
                    clip0, rate0, mv = clip_for(d.get("moves"), cm, ci, dance)
                last_walk[i] = dwalk or last_walk[i]
                if i < cnt:
                    x, y, f = spots[i]
                    if f == "out":
                        wx, wy, _ = world_pt(x, y, 0)
                        cx, cy, _ = world_pt(mark["x"], mark["y"], 0)
                        f = to_yaw(wx - cx, wy - cy)
                    tgt = (x, y, a.yaw if f is None else f)
                else:
                    tgt = None
                src = cur[i]
                # alternate dancers take the second groove so the line reads as people, not copies
                clip, rate = (groove_b, 1.0) if mv == "groove" and groove_b and i % 2 else (clip0, rate0)
                start_off = i * beat if canon else (i * 370 if mv == "idle" else 0)  # idles never breathe in sync
                start = max(s0, busy[i])
                if tgt is None and src is None:
                    if start < s1:
                        anim[i].append((start, s1, still, still_rate, 0))
                    continue
                if src is None:  # enter from the nearer wing or the upstage entrance
                    src = (*way_off(tgt, i), a.yaw)
                    vis[i].append((start, True))
                leaving = tgt is None
                if leaving:
                    tgt = (*way_off(src, i), a.yaw)
                pts = route(src, tgt, i)
                lens = [math.hypot(q[0] - p_[0], q[1] - p_[1]) for p_, q in zip(pts, pts[1:])]
                dist = sum(lens)
                speed = RUN_MS if dist > 15 else WALK_MS
                delay = (i // 2) * 400 if dist > 15 else 0  # single file on long runs
                move = 0 if dist < 0.2 else max(dist / speed * 1000.0, beat)
                if move > s1 - start - delay:  # hurry to make the section, but never faster than a person
                    move = max(s1 - start - delay, dist / DANCER_MAX_MS * 1000.0)
                t = start
                loc[i].append((t, world_pt(src[0], src[1], z_of(*src[:2]))))
                yaw[i].append((t, src[2]))
                if move > 0:
                    if delay:
                        t += delay
                        loc[i].append((t, world_pt(src[0], src[1], z_of(*src[:2]))))
                        yaw[i].append((t, src[2]))
                        anim[i].append((start, t, still, still_rate, i * 370))
                    m0 = t
                    for (p_, q), L in zip(zip(pts, pts[1:]), lens):
                        if L < 1e-3:
                            continue
                        dt = move * L / dist
                        ws, we = world_pt(p_[0], p_[1], 0), world_pt(q[0], q[1], 0)
                        hy = to_yaw(we[0] - ws[0], we[1] - ws[1])
                        yaw[i].append((t + min(250, dt / 3), hy))
                        yaw[i].append((t + dt - min(250, dt / 3), hy))
                        t += dt
                        loc[i].append((t, world_pt(q[0], q[1], z_of(*q))))
                    anim[i].append((m0, t, dwalk, dist / max(move / 1000.0, 1e-3) / natural_speed(dwalk), 0))
                yaw[i].append((t + 1, tgt[2]))
                busy[i] = t
                if leaving:
                    vis[i].append((t, False))
                    if t < s1:
                        anim[i].append((t, s1, still, still_rate, 0))
                    cur[i] = None
                else:
                    if t < s1:
                        phrases = routine_spans(d.get("routine"), off, ci, lag_ms=start_off if canon else 0.0)
                        if phrases:  # their routine from where they arrive (a phrase cut short keeps its timing)
                            for p0, p1, pc, pr, plag in phrases:
                                if p1 <= t or p0 >= s1:
                                    continue
                                q0 = max(p0, t)
                                anim[i].append((q0, min(p1, s1), pc, pr, plag - (q0 - p0) * pr))
                        else:
                            anim[i].append((t, s1, clip, rate, start_off))
                    cur[i] = tgt
    act_end = max((off + q["sections"][-1]["endMs"] for (q, _), off in zip(songs, offsets)
                   if not (q.get("changeover") or q.get("offstage")) and q.get("sections")), default=0)
    gone = [i for i in range(n) if cur[i] is not None]
    for i in gone:  # the act's last song is over: off they go
        send_off(act_end, i)
    if gone:
        log(f"dancers: {len(gone)} walk off after the act's last song ({act_end / 1000:.0f} s)")
    for i in range(n):
        actor = sub.spawn_actor_from_class(unreal.SkeletalMeshActor, unreal.Vector(0, 0, -10000))
        actor.set_actor_label(f"SV_Dancer_{a.act}_{i + 1:02d}" if a.act else f"SV_Dancer_{i + 1:02d}")
        actor.set_folder_path(f"Show/{kit['stageKit']}/Dancers")
        c = actor.get_editor_property("skeletal_mesh_component")
        mine = people[i % len(people)] if people else dmesh
        try:
            c.set_skeletal_mesh_asset(mine)
        except Exception:
            c.set_skeletal_mesh(mine)
        if shadow:
            for m in range(c.get_num_materials()):
                c.set_material(m, shadow)
        b = seq.add_possessable(actor)
        dz = zoff[i % len(zoff)] if zoff else 0.0
        lk = dedupe([(ms, v[0], v[1], v[2] + dz) for ms, v in loc[i]] or [(0, 0.0, 0.0, -10000.0)])
        lk.append((end_ms, *lk[-1][1:]))
        yk, last = [], None
        for ms, y in sorted(yaw[i] or [(0, a.yaw)], key=lambda k: k[0]):
            y = y if last is None else unwrap(last, y)
            yk.append((ms, y))
            last = y
        transform_track(b, end_frame, dedupe(lk), dedupe(yk))
        visibility_track(b, end_frame, vis[i])
        anim_track(b, sorted(anim[i], key=lambda s: s[0]))
    log(f"dancers: {n} SV_Dancer actors keyed")


# build_video.py imports this file for its sequence helpers (SV_BUILD_SHOW_IMPORT=1): then nothing runs
if __name__ == "__main__" or not os.environ.get("SV_BUILD_SHOW_IMPORT"):
    main()
