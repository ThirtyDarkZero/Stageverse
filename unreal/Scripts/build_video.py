"""Build a planned video (pipeline/video/plan_cut.py) as a Level Sequence with its cameras, ready to render (UE 5.3).

    UnrealEditor-Cmd <project> -run=pythonscript -script="<repo>/unreal/Scripts/build_video.py
        --level /Game/Venues/Stadium_Main/Stadium_Main_Blockout --cut content/video/preshow_dj.cut.json"

What it makes, in /Game/Video/<Name>:
  - LS_<Name>: the songs on the audio track; the fan (a scanned person in his merch texture) walking his route and
    cheering; the DJ (SV_Band_DJ from build_show.py --band) on Play / Hype / Idle loops locked to each song's
    downbeats; Arizona, her dancers and the rest of the band hidden (this is the support set before she comes out);
    one cine camera per camera rig (SV_VidCam_*) keyed shot by shot with lens and focus; the camera cut track;
    the show lighting keyed to these two songs (sv_lights).
The level's own show sequence is untouched; nothing else in the level changes, except the SV_Fan actor and the
SV_VidCam_* cameras it adds (both replaced on a re-run).

The fan's route is snapped to the floor with line traces and checked for walls: the log says where a walk would go
through something ("route blocked ..."), so the route in the video brief can be nudged and the cut re-planned.

Then render: unreal/Scripts/render_video.sh (Movie Render Queue in the editor, then the frames and the songs
are muxed into an MP4 by pipeline/video/mux_video.py).
"""
import argparse
import json
import math
import os
import shlex
import sys

import unreal

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
os.environ["SV_BUILD_SHOW_IMPORT"] = "1"
import build_show as bs  # noqa: E402  (its sequence helpers: fr, anim_track, transform_track, ...)
import sv_band  # noqa: E402
import sv_lights  # noqa: E402

REPO = bs.REPO
EAL = unreal.EditorAssetLibrary
FILM_W, FILM_H = 36.0, 20.25  # 16:9 full-frame filmback: lens fields of view read like a stills camera's
DANCER_ANIMS = os.path.join(REPO, "unreal/SourceArt/Characters/Dancers/Anims")
BAND_SRC = os.path.join(REPO, "unreal/SourceArt/Band")
CAM_PREFIX = "SV_VidCam_"
CLOSE_RIGS = {"face_close", "push_in", "dj_face", "dj_hands", "dj_ots", "walk_follow", "walk_lead", "pit_low",
              "wing_low", "steadicam_arc", "runway_track"}
FACE_PULL_CM = 12.0
KIT = os.path.join(REPO, "content/stages/stadium/stadium_horizon.json")
log = bs.log


def args():
    argv = sys.argv[1:]
    if len(argv) == 1 and " " in argv[0]:
        argv = shlex.split(argv[0])
    ap = argparse.ArgumentParser()
    ap.add_argument("--level", required=True)
    ap.add_argument("--cut", default="content/video/preshow_dj.cut.json")
    ap.add_argument("--name", default="PreshowDJ")
    ap.add_argument("--performer", default="ArizonaRae", help="the performer actor: the stage kit's anchor")
    ap.add_argument("--anchor-mark", default="center")
    ap.add_argument("--no-lights", action="store_true")
    return ap.parse_args(argv)


def focal_mm(fov_diag_deg):
    return math.hypot(FILM_W, FILM_H) / (2 * math.tan(math.radians(fov_diag_deg) / 2))


def look_rot(p, t):
    d = (t[0] - p[0], t[1] - p[1], t[2] - p[2])
    yaw = math.degrees(math.atan2(d[1], d[0]))
    pitch = math.degrees(math.atan2(d[2], math.hypot(d[0], d[1])))
    return pitch, yaw


def editor_world():
    try:
        return unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    except Exception:
        return unreal.EditorLevelLibrary.get_editor_world()


def trace(world, a, b, ignore=()):
    """First blocking hit from a to b (world cm): (point, actor label) or None."""
    try:
        hit = unreal.SystemLibrary.line_trace_single(world, unreal.Vector(*a), unreal.Vector(*b),
                                                     unreal.TraceTypeQuery.TRACE_TYPE_QUERY1, False, list(ignore),
                                                     unreal.DrawDebugTrace.NONE, True)
    except Exception as e:
        if not getattr(trace, "warned", False):
            log(f"note: no line traces here ({e}); the fan's route is used as planned")
            trace.warned = True
        return None
    if not hit:
        return None
    t = hit.to_tuple() if hasattr(hit, "to_tuple") else hit
    if not t[0]:
        return None
    pt = t[5]
    act = t[9] if len(t) > 9 else None
    return (pt.x, pt.y, pt.z), (act.get_actor_label() if act else "?")


def import_fan_mesh(fbx, dest):
    """The fan's own skeletal mesh (same import settings as place_performer.py: metres -> cm on the vertices)."""
    name = os.path.splitext(os.path.basename(fbx))[0]
    if not os.path.isfile(fbx):
        raise RuntimeError(f"FBX not found: {fbx} (did git lfs pull run?)")
    ui = unreal.FbxImportUI()
    for k, v in (("import_mesh", True), ("import_as_skeletal", True), ("import_materials", False),
                 ("import_textures", False), ("import_animations", False), ("create_physics_asset", False),
                 ("automated_import_should_detect_type", False)):
        ui.set_editor_property(k, v)
    ui.set_editor_property("mesh_type_to_import", unreal.FBXImportType.FBXIT_SKELETAL_MESH)
    sk = ui.skeletal_mesh_import_data
    sk.set_editor_property("convert_scene", True)
    sk.set_editor_property("convert_scene_unit", False)
    sk.set_editor_property("import_uniform_scale", 100.0)
    task = unreal.AssetImportTask()
    for k, v in (("filename", fbx), ("destination_path", dest), ("destination_name", name), ("automated", True),
                 ("replace_existing", True), ("save", True), ("options", ui)):
        task.set_editor_property(k, v)
    path = f"{dest}/{name}"
    if EAL.does_asset_exist(path):  # a re-import reuses the stored settings: fix the units in them first
        stored = EAL.load_asset(path).get_editor_property("asset_import_data")
        stored.set_editor_property("convert_scene_unit", False)
        stored.set_editor_property("import_uniform_scale", 100.0)
    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
    EAL.save_directory(dest, only_if_is_dirty=False, recursive=True)
    for p in task.get_editor_property("imported_object_paths"):
        a = EAL.load_asset(p)
        if isinstance(a, unreal.SkeletalMesh):
            log(f"video: imported the fan's model {p}")
            return a
    raise RuntimeError(f"no skeletal mesh came out of {fbx}")


def main():
    a = args()
    cut = json.load(open(bs.repo_path(a.cut)))
    les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    if not les.load_level(a.level):
        raise RuntimeError(f"could not load {a.level}")
    sub = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    acts = sub.get_all_level_actors()
    by_label = {x.get_actor_label(): x for x in acts}
    world = editor_world()
    fps = cut["fps"]
    bs.FPS = fps
    end_ms = cut["endMs"]
    end_frame = bs.fr(end_ms).value

    # ---- frames: kit metres (anchored on the performer's mark) and venue metres (the stadium mesh) ----
    perf = by_label.get(a.performer)
    if not perf:
        raise RuntimeError(f"no {a.performer} actor: run place_performer.py (and build_show.py --band) first")
    marks = {m["id"]: m for m in json.load(open(KIT))["marks"]}
    am, anchor = marks[a.anchor_mark], perf.get_actor_location()
    seats = next((x for x in acts if isinstance(x, unreal.StaticMeshActor) and x.static_mesh_component.get_editor_property("static_mesh")
                  and x.static_mesh_component.get_editor_property("static_mesh").get_name() in
                  ("SM_Stadium_Main_Seats", "SM_Stadium_Main_Bowl", "SM_Stadium_Main_BowlFrame")), None)
    if not seats and any(x["frame"] == "venue" for x in cut["shots"]):
        raise RuntimeError("no stadium in this level: is this the Stadium_Main level?")
    vloc = seats.get_actor_location() if seats else unreal.Vector(0, 0, 0)

    def kit_pt(p):
        return (anchor.x + (p[0] - am["x"]) * 100.0, anchor.y - (p[1] - am["y"]) * 100.0, anchor.z + (p[2] - am["z"]) * 100.0)

    def venue_pt(p):
        return (vloc.x + p[0] * 100.0, vloc.y - p[1] * 100.0, vloc.z + p[2] * 100.0)
    to_world = {"kit": kit_pt, "venue": venue_pt}

    dest = f"/Game/Video/{a.name}"
    seq_path = f"{dest}/LS_{a.name}"
    if EAL.does_asset_exist(seq_path):
        EAL.delete_asset(seq_path)
    seq = bs.tools().create_asset(f"LS_{a.name}", dest, unreal.LevelSequence, unreal.LevelSequenceFactoryNew())
    seq.set_display_rate(unreal.FrameRate(fps, 1))
    try:
        tr = seq.get_tick_resolution()
        bs.TICKS_PER_MS[0] = tr.numerator / tr.denominator / 1000.0
    except Exception:
        pass
    seq.set_playback_start(0)
    seq.set_playback_end(end_frame)
    add_track = getattr(seq, "add_track", None) or seq.add_master_track

    if cut.get("concert"):  # the whole concert: its show sequence plays underneath, the cameras on top
        return concert_video(a, cut, seq, seq_path, add_track, sub, by_label, kit_pt, end_ms, end_frame, fps, les)

    # ---- the songs ----
    at = add_track(unreal.MovieSceneAudioTrack)
    plans = []
    for s in cut["songs"]:
        path = bs.repo_path(s["audio"])
        if not os.path.isfile(path):
            raise RuntimeError(f"song not found: {path} (did git lfs pull run?)")
        snd = bs.import_sound(path, f"{dest}/Audio")
        sec = at.add_section()
        sec.set_sound(snd)
        sec.set_range(bs.fr(s["offsetMs"]).value, bs.fr(s["offsetMs"] + s["durMs"]).value)
        plans.append((json.load(open(bs.repo_path(s["plan"]))), s["offsetMs"]))

    # ---- hide the headline act and the rest of the band (this is the support set) ----
    hidden = 0
    for x in acts:
        lab = x.get_actor_label()
        if any(lab == h or (h.endswith("_") and lab.startswith(h)) for h in cut.get("hide", [])) \
                and isinstance(x, unreal.SkeletalMeshActor):
            b = seq.add_possessable(x)
            bs.visibility_track(b, end_frame, [(0, False)])
            hidden += 1
    log(f"video: {hidden} performers hidden ({', '.join(cut.get('hide', []))})")

    # ---- the DJ ----
    dj = by_label.get(cut["dj"]["label"])
    if not dj:
        raise RuntimeError(f"no {cut['dj']['label']} in the level: run build_show.py with --band first")
    djc = dj.get_editor_property("skeletal_mesh_component")
    try:
        djmesh = djc.get_editor_property("skeletal_mesh_asset")
    except Exception:
        djmesh = djc.get_editor_property("skeletal_mesh")
    djskel = djmesh.get_editor_property("skeleton")
    man = json.load(open(os.path.join(BAND_SRC, "band_manifest.json")))
    djman = next(p for p in man["players"] if p["role"] == "DJ")
    if "Hype" not in djman["clips"]:
        raise RuntimeError("the band export has no DJ Hype loop: pull the latest branch (pipeline/band/build_band.py)")
    djclips = {m: bs.import_anim(os.path.join(BAND_SRC, c["file"]), djskel, f"{sv_band.DEST}/DJ/Anims")
               for m, c in djman["clips"].items()}
    djb = seq.add_possessable(dj)
    n = bs.anim_track(djb, [(t0, t1, djclips[m], r, off) for t0, t1, m, r, off in cut["dj"]["spans"]])
    log(f"video: DJ on {n} loops (Play / Hype / Idle) locked to the downbeats")
    dj_head = dj.get_actor_location()

    # ---- the fan ----
    f = cut["fan"]
    for x in acts:
        if x.get_actor_label() == "SV_Fan":
            sub.destroy_actor(x)
    if f.get("mesh"):  # his own model (pipeline/band/build_fan_model.py): mesh, skeleton and moves of his own
        fmesh = import_fan_mesh(bs.repo_path(f["mesh"]), f"{dest}/Fan")
    else:  # a scanned person in the merch texture
        fmesh = EAL.load_asset(f"{bs.PEOPLE_DIR}/{f['person']}/{f['person']}")
        if not fmesh:
            raise RuntimeError(f"no scanned person {f['person']} in {bs.PEOPLE_DIR}")
    fskel = fmesh.get_editor_property("skeleton")
    fan = sub.spawn_actor_from_class(unreal.SkeletalMeshActor, unreal.Vector(*venue_pt(f["keys"][0][1:])))
    fan.set_actor_label("SV_Fan")
    fan.set_folder_path("Video")
    fc = fan.get_editor_property("skeletal_mesh_component")
    try:
        fc.set_skeletal_mesh_asset(fmesh)
    except Exception:
        fc.set_skeletal_mesh(fmesh)
    tex = sv_band.import_texture(bs.repo_path(f["texture"]), f"{dest}/Fan", log)
    sv_band.person_look(fc, "Fan", log, tex=tex, use_alpha=not f.get("mesh"))
    # his feet on the floor: the dancers' clips carry the pelvis height of the person they were made on (his own
    # clips were retargeted onto him, feet on the floor already)
    base_skel = None if f.get("mesh") else EAL.load_asset(f"{bs.PEOPLE_DIR}/{bs.DANCER_PEOPLE[0]}/{bs.DANCER_PEOPLE[0]}")
    zoff = 0.0
    if base_skel:
        b0 = bs.pelvis_cm(base_skel.get_editor_property("skeleton"))
        b1 = bs.pelvis_cm(fskel)
        zoff = (b1 - b0) if (b0 and b1) else 0.0
    # route: floor-snapped, and checked for walls
    snapped, blocked = [], []
    prev = None
    for ms, x, y, z in f["keys"]:
        p = venue_pt((x, y, z))
        hit = trace(world, (p[0], p[1], p[2] + 120), (p[0], p[1], p[2] - 250), [fan])
        if hit and abs(hit[0][2] - p[2]) < 200:
            p = (p[0], p[1], hit[0][2])
        if prev and 1 < math.dist(prev[1][:2], p[:2]) < 300 and ms - prev[0] < 1000:
            w = trace(world, (prev[1][0], prev[1][1], prev[1][2] + 100), (p[0], p[1], p[2] + 100), [fan])
            if w:
                blocked.append((ms, w[1]))
        snapped.append((ms, p[0], p[1], p[2] + zoff))
        prev = (ms, p)
    for ms, who in blocked[:12]:
        log(f"route blocked at {ms / 1000:.1f} s by {who}: nudge the fan's route in the video brief")
    if not blocked:
        log("video: the fan's route is clear")
    yaws, cur = [], None
    for ms, dx, dy in f["face"]:
        y = math.degrees(math.atan2(-dy, dx)) - 90.0  # venue -> world (y flips); the scans face +Y at yaw 0
        cur = y if cur is None else bs.unwrap(cur, y)
        yaws.append((ms, cur))
    fb = seq.add_possessable(fan)
    bs.transform_track(fb, end_frame, snapped, yaws)
    need = sorted(set(c for _, _, c, _ in f["anim"]))
    if f.get("clips"):
        src = os.path.join(bs.repo_path(f["clips"]), "A_Fan_{}.fbx")
    else:
        src = os.path.join(DANCER_ANIMS, "A_Dancer_{}.fbx")
    fclips = {c: bs.import_anim(src.format(c), fskel, f"{dest}/FanAnims") for c in need}
    bs.anim_track(fb, [(t0, t1, fclips[c], r) for t0, t1, c, r in f["anim"]])
    log(f"video: the fan ({os.path.basename(f.get('mesh') or f['person'])}) in {os.path.basename(f['texture'])}, {len(snapped)} route keys, {len(need)} moves")

    def fan_at(ms):
        prev = snapped[0]
        for k in snapped:
            if k[0] > ms:
                if k[0] - prev[0] > 2000:
                    return prev[1:]
                w = (ms - prev[0]) / max(k[0] - prev[0], 1)
                return tuple(prev[i] + (k[i] - prev[i]) * w for i in (1, 2, 3))
            prev = k
        return prev[1:]

    def resolve(spec, frame, ms):
        if isinstance(spec, dict):
            if "lerp" in spec:
                p, q, w = spec["lerp"]
                p, q = resolve(p, frame, ms), resolve(q, frame, ms)
                return tuple(p[i] + (q[i] - p[i]) * w for i in range(3))
            base = (dj_head.x, dj_head.y, dj_head.z) if spec["actor"] == "dj" else fan_at(ms)
            return (base[0], base[1], base[2] + spec.get("dz", 0.0) * 100.0)
        return to_world[frame](spec)

    build_cameras(cut, seq, sub, add_track, to_world, resolve, end_frame,
                  lambda s, ms, t: (dj_head.x, dj_head.y, dj_head.z + 160) if s.get("focus") == "dj" else
                  (resolve({"actor": "fan", "dz": 1.55}, "venue", ms) if s.get("focus") == "fan" else t))

    # ---- the show lighting on these songs ----
    if not a.no_lights:
        lm = sv_lights.manifest_for(REPO, "stadium_horizon")
        if lm and EAL.does_asset_exist(sv_lights.MPC_PATH):
            sv_lights.bind(seq, lm, plans, fps, sv_lights.find_real_lights(sub.get_all_level_actors()), log, None,
                           cut["title"])
        else:
            log("video: no show lighting (run build_production.py --steps lights first); the rig stays as it is")
    seq.set_playback_end(end_frame)
    EAL.save_loaded_asset(seq)
    les.save_current_level()

    log(f"video built: {seq_path}, {end_ms / 1000:.1f} s at {fps} fps. Render it with unreal/Scripts/render_video.sh")


def concert_video(a, cut, seq, seq_path, add_track, sub, by_label, kit_pt, end_ms, end_frame, fps, les):
    """The concert special: the concert's show sequence (build_concert.py) as a sub-sequence, so its songs, artists,
    dancers, band, lights, pyro and LED reels all play, and the broadcast cameras cut over it."""
    show = EAL.load_asset(cut["concert"]["sequence"])
    if not show:
        raise RuntimeError(f"no {cut['concert']['sequence']}: run build_concert.py first")
    st = add_track(unreal.MovieSceneSubTrack)
    sec = st.add_section()
    sec.set_sequence(show)
    sec.set_range(0, end_frame)
    log(f"video: {cut['concert']['sequence']} plays underneath, {end_ms / 60000:.1f} min")
    dj = by_label.get(cut["dj"]["label"])
    dj_loc = dj.get_actor_location() if dj else unreal.Vector(*kit_pt((-68.5, -11.5, 4.9)))
    tracks = {}
    for act, v in cut.get("actors", {}).items():
        tracks[act] = [(k[0], kit_pt(k[1:])) for k in v["keys"]]

    def actor_at(act, ms):
        ks = tracks[act]
        prev = ks[0]
        for k in ks:
            if k[0] > ms:
                w = (ms - prev[0]) / max(k[0] - prev[0], 1)
                return tuple(prev[1][i] + (k[1][i] - prev[1][i]) * w for i in range(3))
            prev = k
        return prev[1]

    def resolve(spec, frame, ms):
        if isinstance(spec, dict):
            if "lerp" in spec:
                p, q, w = spec["lerp"]
                p, q = resolve(p, frame, ms), resolve(q, frame, ms)
                return tuple(p[i] + (q[i] - p[i]) * w for i in range(3))
            if spec["actor"] == "dj":
                base = (dj_loc.x, dj_loc.y, dj_loc.z)
            else:  # her smoothed path, so the operator glides with her
                ps = [actor_at(spec["actor"], ms + d) for d in (-250, 0, 250)]
                base = tuple(sum(p[i] for p in ps) / 3 for i in range(3))
            return (base[0], base[1], base[2] + spec.get("dz", 0.0) * 100.0)
        return kit_pt(spec)

    def focus(s, ms, t):
        f = s.get("focus")
        if f == "dj":
            return (dj_loc.x, dj_loc.y, dj_loc.z + 160)
        if f in tracks:
            return resolve({"actor": f, "dz": 1.5}, "kit", ms)
        return t
    sightlines(a, cut, sub, kit_pt, resolve)
    build_cameras(cut, seq, sub, add_track, {"kit": kit_pt}, resolve, end_frame, focus)
    seq.set_playback_end(end_frame)
    EAL.save_loaded_asset(seq)
    les.save_current_level()
    log(f"video built: {seq_path}, {end_ms / 1000:.1f} s at {fps} fps. Render it with unreal/Scripts/render_video.sh")


def sightlines(a, cut, sub, kit_pt, resolve):
    """No bad shot gets through (Rob 2026-12-08): every shot's line from the lens to its subject is traced about once a
    second, both ways (the way back catches a lens inside a wall or a riser). A shot blocked for a quarter of its
    length or more goes into <cut>.retakes.json with its rig; render_concert.sh then re-plans it on another rig
    (plan_concert.py --retakes) and builds again before anything renders."""
    world = editor_world()
    skip = [x for x in sub.get_all_level_actors()
            if x and (x.get_actor_label() in cut.get("actors", {}) or x.get_actor_label().startswith(("SV_Dancer_", CAM_PREFIX)))]
    path = os.path.splitext(bs.repo_path(a.cut))[0].replace(".cut", "") + ".retakes.json"
    retakes = json.load(open(path)) if os.path.exists(path) else {}
    bad = 0
    for s in cut["shots"]:
        keys = [k for k in s["keys"] if "tgt" in k][::4]
        if not keys:
            continue
        blocked, what = 0, set()
        for k in keys:
            p = kit_pt(k["pos"])
            t = resolve(k["tgt"], "kit", k["ms"])
            d = math.dist(p, t)
            if d < 100:
                continue
            u = [(t[i] - p[i]) / d for i in range(3)]
            near = tuple(t[i] - u[i] * 60 for i in range(3))  # stop short of her (the mic, her hair)
            hit = trace(world, p, near, skip) or trace(world, near, p, skip)
            if hit:
                blocked += 1
                what.add(hit[1])
        if blocked and blocked >= max(1, len(keys) // 4):
            tried = retakes.setdefault(str(s["t0"]), [])
            if s["rig"] not in tried:
                tried.append(s["rig"])
            bad += 1
            log(f"video: shot at {s['t0'] / 1000:.1f} s ({s['rig']}) blocked by {', '.join(sorted(what))[:80]}: re-shoot")
    if bad:
        json.dump(retakes, open(path, "w"), indent=1)
    log(f"video: sightlines checked, {bad} shot(s) to re-shoot" + (f" (listed in {path})" if bad else ""))
    return bad


def build_cameras(cut, seq, sub, add_track, to_world, resolve, end_frame, focus_of):
    # ---- cameras: one per rig, keyed shot by shot; the cut track switches between them ----
    for x in sub.get_all_level_actors():  # fresh: `acts` still holds the old SV_Fan destroyed above (None on a rebuild)
        if x and x.get_actor_label().startswith(CAM_PREFIX):
            sub.destroy_actor(x)
    rigs = {}
    for s in cut["shots"]:
        rigs.setdefault(s["rig"], []).append(s)
    cut_track = add_track(unreal.MovieSceneCameraCutTrack)
    cam_bind = {}
    for rig, shots in rigs.items():
        cam = sub.spawn_actor_from_class(unreal.CineCameraActor, unreal.Vector(0, 0, 0))
        cam.set_actor_label(CAM_PREFIX + rig)
        cam.set_folder_path("Video/Cameras")
        cc = cam.get_cine_camera_component()
        fb_ = cc.get_editor_property("filmback")
        fb_.set_editor_property("sensor_width", FILM_W)
        fb_.set_editor_property("sensor_height", FILM_H)
        cc.set_editor_property("filmback", fb_)
        fs = cc.get_editor_property("focus_settings")
        fs.set_editor_property("focus_method", unreal.CameraFocusMethod.MANUAL)
        cc.set_editor_property("focus_settings", fs)
        # Broadcast concert cameras (2/3" box lenses) hold a face, the hands and the mic all sharp. At f/2.8 on this
        # full-frame filmback a close-up 2 m away kept about 14 cm sharp, and Rob's render of 2026-12-09 lost the
        # DJ's whole face to blur. Close rigs stop down to f/11, the rest to f/5.6 (the long lenses still soften the bowl).
        cc.set_editor_property("current_aperture", 11.0 if rig in CLOSE_RIGS else 5.6)
        b = seq.add_possessable(cam)
        cb = seq.add_possessable(cc)
        try:
            cb.set_parent(b)
        except Exception:
            pass
        tt = b.add_track(unreal.MovieScene3DTransformTrack)
        ts = tt.add_section()
        ts.set_range(0, end_frame)
        ch = ts.get_all_channels()
        fl = cb.add_track(unreal.MovieSceneFloatTrack)
        fl.set_property_name_and_path("CurrentFocalLength", "CurrentFocalLength")
        fls = fl.add_section()
        fls.set_range(0, end_frame)
        fch = fls.get_all_channels()[0]
        fo = cb.add_track(unreal.MovieSceneFloatTrack)
        fo.set_property_name_and_path("ManualFocusDistance", "FocusSettings.ManualFocusDistance")
        fos = fo.add_section()
        fos.set_range(0, end_frame)
        foch = fos.get_all_channels()[0]
        yaw_prev = None
        for s in shots:
            for k in s["keys"]:
                ms = k["ms"]
                p = to_world[s["frame"]](k["pos"])
                if "rot" in k:
                    pitch, yaw = k["rot"][0], -k["rot"][1] if s["frame"] in ("kit", "venue") else k["rot"][1]
                    t = (p[0], p[1], p[2] - 1000)
                else:
                    t = resolve(k["tgt"], s["frame"], ms)
                    pitch, yaw = look_rot(p, t)
                yaw = yaw if yaw_prev is None else bs.unwrap(yaw_prev, yaw)
                yaw_prev = yaw
                for i, v in enumerate((p[0], p[1], p[2], 0.0, pitch, yaw)):
                    bs.add_key(ch[i], ms, v)
                for i in (6, 7, 8):
                    bs.add_key(ch[i], ms, 1.0)
                bs.add_key(fch, ms, focal_mm(k["fov"]))
                focus = focus_of(s, ms, t)
                # the focus point is the head's middle; the face (and a performer leaning in) is nearer the lens
                bs.add_key(foch, ms, max(50.0, math.dist(p, focus) - FACE_PULL_CM))
        cam_bind[rig] = b
    for s in cut["shots"]:
        sec = cut_track.add_section()
        sec.set_range(bs.fr(s["t0"]).value, bs.fr(s["t1"]).value)
        b = cam_bind[s["rig"]]
        try:
            bid = unreal.MovieSceneSequenceExtensions.get_portable_binding_id(seq, seq, b)
        except Exception:
            bid = seq.get_binding_id(b)
        sec.set_camera_binding_id(bid)
    log(f"video: {len(cut['shots'])} shots on {len(rigs)} camera rigs")


main()
