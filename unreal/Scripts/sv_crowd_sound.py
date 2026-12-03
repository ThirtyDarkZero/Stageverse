"""Crowd sound: the house before, during and after the show, and the concourses.

The sound library is synthesised in the cloud (pipeline/audio/crowd_synth.py -> unreal/SourceArt/Audio/Crowd, with
crowd_sounds.json). This module:
  - writes the crowd sound script from the setlist, the same way the lighting script is written: what the crowd does in
    every section of every song (hushed / into it / going off), the scream when the lights go down, the "WOAH" on every
    blinder hit, pyro and drop, the clap-along in the breakdowns, the roar and applause at every song's end and the
    ovation that falls into encore clapping after the last song;
  - (Unreal) imports the library, makes the attenuation (how far each sound carries, muffled behind walls), places the
    always-on chatter round the bowl and along the concourses, and keys the show's crowd onto emitters round the house
    in the show's Level Sequence, so the crowd reacts to the music on the same clock as the lights and the crowd's moves.

Pure Python down to `# ---- Unreal ----`, so the script can be built and checked without Unreal (and the preview
renderer in pipeline/audio/preview_crowd_mix.py uses the same cues).
"""
import json
import math
import os

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
SRC = os.path.join(REPO, "unreal/SourceArt/Audio/Crowd")
DEST = "/Game/Audio/Crowd"
FOLDER = "Venue/CrowdSound"
SHOW_PREFIX = "SV_CrowdShow_"
CLAP_SECTIONS = ("breakdown", "bridge")
BIG_SECTIONS = ("chorus", "drop", "dance_break")
HIT_WORDS = ("pyro", "co2", "flame", "confetti", "lasers full", "everything on", "all lights on")


def crowd_level(section, energy):
    """Same rule as the crowd's moves (sv_lights.crowd_level), so the sound and the dancing crowd agree."""
    lvl = 0.15 + 0.85 * float(energy)
    if section in BIG_SECTIONS:
        lvl += 0.1
    if section == "intro":
        lvl = max(lvl, 0.55)
    return min(1.0, lvl)


def bed_for(section, energy):
    lvl = crowd_level(section, energy)
    if section == "intro" and energy < 0.35:
        return "low"            # a quiet intro: the house hushes to listen
    return "low" if lvl < 0.5 else "mid" if lvl < 0.82 else "high"


def songs_from_setlist(setlist_path):
    sl = json.load(open(setlist_path))
    base = os.path.dirname(os.path.abspath(setlist_path))
    gap = sl.get("gapMs", 3000)
    out, t = [], 0
    for s in sl["songs"]:
        p = json.load(open(os.path.join(base, s["plan"])))
        out.append((p, t))
        t += p["sections"][-1]["endMs"] + gap
    return out, sl.get("name", "Show")


def cue_list(songs):
    """songs: [(plan, offset_ms)] -> (beds, events, claps, end_ms)
    beds:   [(start_ms, end_ms, level, song, section)] the crowd under the music
    events: [(ms, kind, song, why)] kind in cheer / hit / roar / ovation
    claps:  [(start_ms, end_ms, bpm, song, section)] clap-along, starting on a beat"""
    beds, events, claps = [], [], []
    last = len(songs) - 1
    for si, (plan, off) in enumerate(songs):
        song = plan.get("song", f"song {si + 1}")
        bpm = float(plan["bpm"])
        beat = 60000.0 / bpm
        end = off + plan["sections"][-1]["endMs"]
        events.append((off, "cheer", song, "lights down, the song starts" if si == 0 else "the next song starts"))
        for s in plan["sections"]:
            label, energy = s["label"].lower(), float(s.get("energy", 0.5))
            t0, t1 = off + s["startMs"], off + s["endMs"]
            beds.append((t0, t1, bed_for(label, energy), song, label))
            words = "; ".join(s.get("cues", [])).lower()
            if (label in BIG_SECTIONS and energy >= 0.8) or any(w in words for w in HIT_WORDS):
                if not any(abs(e[0] - t0) < 2500 for e in events):
                    why = next((w for w in HIT_WORDS if w in words), f"{label} hits")
                    events.append((t0, "hit", song, why))
            if label in CLAP_SECTIONS and 0.35 <= energy <= 0.75:
                # the crowd claps along over the back half of a breakdown, into the next chorus
                start = max(t0, t1 - 16 * beat)
                start = off + math.ceil((start - off) / beat) * beat
                if t1 - start >= 4 * beat:
                    claps.append((start, t1, bpm, song, label))
        events.append((end - 150, "ovation" if si == last else "roar", song,
                       "the show ends" if si == last else "the song ends"))
    events.sort(key=lambda e: e[0])
    return beds, events, claps, songs[-1][1] + songs[-1][0]["sections"][-1]["endMs"]


def tc(ms):
    s = ms / 1000.0
    return f"{int(s // 60)}:{s % 60:05.2f}"


def write_script(songs, path, title):
    beds, events, claps, end = cue_list(songs)
    words = {"low": "hushed: murmur, the odd scream and whistle", "mid": "into it: steady yells and whistles",
             "high": "going off: a wall of screaming"}
    what = {"cheer": "Scream as the song starts", "hit": "WOAH swell", "roar": "Roar, applause, whistles",
            "ovation": "Ovation, falling into encore clapping"}
    rows = [(b[0], "bed", b) for b in beds] + [(e[0], "event", e) for e in events] + [(c[0], "clap", c) for c in claps]
    rows.sort(key=lambda r: (r[0], {"event": 0, "bed": 1, "clap": 2}[r[1]]))
    out = [f"# {title}: crowd sound script", "",
           "Generated from the choreography plans by unreal/Scripts/sv_crowd_sound.py. Times are show time from the first "
           "downbeat. The crowd's level follows the same energy curve as the crowd's moves and the lights. Chatter loops "
           "round the bowl and on the concourses play all the time underneath.", ""]
    song = None
    for ms, kind, x in rows:
        if x[-2 if kind != "event" else 2] != song:
            song = x[-2 if kind != "event" else 2]
            out += ["", f"## {song}", "", "| Time | Section | Crowd |", "|---|---|---|"]
        if kind == "bed":
            out.append(f"| {tc(ms)} | {x[4]} | {words[x[2]]} |")
        elif kind == "event":
            out.append(f"| {tc(ms)} | | **{what[x[1]]}** ({x[3]}) |")
        else:
            out.append(f"| {tc(ms)} | {x[4]} | Clap-along on every beat at {x[2]:g} BPM to {tc(x[1])} |")
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    open(path, "w").write("\n".join(out) + "\n")
    return len(beds), len(events), len(claps)


def library(src=SRC):
    man = json.load(open(os.path.join(src, "crowd_sounds.json")))
    by_kind = {}
    for name, e in sorted(man["sounds"].items()):
        by_kind.setdefault(e["kind"], []).append(dict(e, name=name))
    return man, by_kind


def clap_kind(bpm):
    return f"clap_{round(bpm, 2):g}".replace(".", "p")


def emitter_plan(songs, by_kind, n_emitters):
    """Per show emitter: [(start_ms, end_ms, sound_name, offset_ms_into_sound)] (loops tiled), one list per emitter.
    Emitter i plays variant i of each sound (the library has one variant per emitter), so no two emitters ever play
    the same recording at the same moment: that would comb-filter and echo."""
    beds, events, claps, end = cue_list(songs)
    plan = [[] for _ in range(n_emitters)]

    def pick(kind, i):
        vs = by_kind.get(kind) or []
        return vs[i % len(vs)] if vs else None

    for i in range(n_emitters):
        rows = plan[i]
        # the beds: tiled loops, one per section (merged while the level stays the same)
        merged = []
        for t0, t1, lvl, song, _ in beds:
            if merged and merged[-1][2] == lvl and merged[-1][3] == song and abs(merged[-1][1] - t0) < 5:
                merged[-1] = (merged[-1][0], t1, lvl, song)
            else:
                merged.append((t0, t1, lvl, song))
        for t0, t1, lvl, _ in merged:
            s = pick(f"bed_{lvl}", i)
            if not s:
                continue
            L = s["seconds"] * 1000.0
            t = t0
            while t < t1 - 20:
                d = min(L, t1 - t)
                rows.append(("bed", t, t + d, s["name"], 0.0))
                t += d
        for ms, kind, _, _ in events:
            s = pick(kind, i)
            if s:
                rows.append((kind, ms, ms + s["seconds"] * 1000.0, s["name"], 0.0))
        for t0, t1, bpm, _, _ in claps:
            s = pick(clap_kind(bpm), i)
            if not s:
                continue
            L = s["seconds"] * 1000.0
            t = t0
            while t < t1 - 20:
                d = min(L, t1 - t)
                rows.append(("clap", t, t + d, s["name"], 0.0))
                t += d
    return plan, end


# ---- Unreal ----
def _u():
    import unreal
    return unreal


def _setp(o, k, v, log=print):
    try:
        o.set_editor_property(k, v)
        return True
    except Exception as exc:
        log(f"  (skipped {k}: {exc})")
        return False


ATTENUATION = {
    # name: (inner radius m, falloff m, non-spatialised radius m, occlusion volume, occlusion low-pass Hz)
    "ATT_CrowdShow": (70.0, 200.0, 25.0, 0.35, 1100.0),      # the whole house: carries across the bowl, muffled outside
    "ATT_CrowdWalla": (18.0, 55.0, 6.0, 0.4, 1500.0),        # chatter of a block of seats
    "ATT_CrowdConcourse": (7.0, 28.0, 3.0, 0.3, 1200.0),     # chatter along a stretch of concourse
}


def ensure_attenuation(name, log=print):
    unreal = _u()
    path = f"{DEST}/{name}"
    if unreal.EditorAssetLibrary.does_asset_exist(path):
        att = unreal.EditorAssetLibrary.load_asset(path)
    else:
        att = unreal.AssetToolsHelpers.get_asset_tools().create_asset(name, DEST, unreal.SoundAttenuation,
                                                                      unreal.SoundAttenuationFactory())
    inner, fall, nsr, occ_vol, occ_lpf = ATTENUATION[name]
    st = att.get_editor_property("attenuation")
    for k, v in [("attenuate", True), ("spatialize", True),
                 ("attenuation_shape", unreal.AttenuationShape.SPHERE),
                 ("attenuation_shape_extents", unreal.Vector(inner * 100.0, 0.0, 0.0)),
                 ("falloff_distance", fall * 100.0),
                 ("distance_algorithm", unreal.AttenuationDistanceModel.NATURAL_SOUND),
                 ("non_spatialized_radius_start", nsr * 100.0), ("non_spatialized_radius_end", nsr * 50.0),
                 ("enable_occlusion", True), ("occlusion_volume_attenuation", occ_vol),
                 ("occlusion_low_pass_filter_frequency", occ_lpf), ("occlusion_interpolation_time", 0.4),
                 ("attenuate_with_lpf", True), ("lpf_radius_min", inner * 100.0), ("lpf_radius_max", (inner + fall) * 100.0),
                 ("lpf_frequency_at_min", 20000.0), ("lpf_frequency_at_max", 3500.0)]:
        _setp(st, k, v, log)
    att.set_editor_property("attenuation", st)
    unreal.EditorAssetLibrary.save_loaded_asset(att)
    return att


def import_library(log=print, volume=1.0):
    """Import every crowd WAV (re-import keeps the asset), set looping, level and attenuation. -> {name: SoundWave}"""
    unreal = _u()
    man, by_kind = library()
    atts = {n: ensure_attenuation(n, log) for n in ATTENUATION}
    tasks = []
    for name, e in man["sounds"].items():
        t = unreal.AssetImportTask()
        for k, v in [("filename", os.path.join(SRC, e["file"])), ("destination_path", DEST), ("destination_name", name),
                     ("automated", True), ("replace_existing", True), ("save", False)]:
            t.set_editor_property(k, v)
        tasks.append(t)
    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks(tasks)
    sounds = {}
    for name, e in man["sounds"].items():
        sw = unreal.EditorAssetLibrary.load_asset(f"{DEST}/{name}")
        if not sw:
            log(f"crowd sound: {name} did not import")
            continue
        _setp(sw, "looping", bool(e["loop"]), log)
        _setp(sw, "volume", float(e["volume"]) * volume, log)
        att = atts["ATT_CrowdConcourse"] if e["kind"] == "walla_concourse" else \
            atts["ATT_CrowdWalla"] if e["kind"] == "walla_bowl" else atts["ATT_CrowdShow"]
        _setp(sw, "attenuation_settings", att, log)
        if e["loop"]:
            try:
                sw.set_editor_property("virtualization_mode", unreal.VirtualizationMode.PLAY_WHEN_SILENT)
            except Exception:
                pass
        unreal.EditorAssetLibrary.save_loaded_asset(sw)
        sounds[name] = sw
    log(f"crowd sound: {len(sounds)} sounds in {DEST} ({sum(len(v) for v in by_kind.values())} in the library)")
    return sounds


def show_emitters(actors):
    unreal = _u()
    return sorted([a for a in actors if isinstance(a, unreal.AmbientSound) and a.get_actor_label().startswith(SHOW_PREFIX)],
                  key=lambda a: a.get_actor_label())


def bind(seq, songs, fps, emitters, sounds=None, log=print, script_path=None, title="Show"):
    """Key the crowd into a show sequence: an audio track on every show emitter. Safe to re-run (replaces its tracks)."""
    unreal = _u()
    man, by_kind = library()
    if sounds is None:
        sounds = {n: unreal.EditorAssetLibrary.load_asset(f"{DEST}/{n}") for n in man["sounds"]
                  if unreal.EditorAssetLibrary.does_asset_exist(f"{DEST}/{n}")}
    if not sounds:
        log("crowd sound: library not imported yet (build_crowd_sound.py): the show runs without the crowd")
        return 0
    if script_path:
        write_script(songs, script_path, title)
    # drop this module's earlier bindings
    for b in list(seq.get_bindings()):
        if str(b.get_display_name()).startswith(SHOW_PREFIX):
            try:
                b.remove()
            except Exception as exc:
                log(f"crowd sound: could not remove an old binding ({exc})")
    for tr in list((getattr(seq, "get_tracks", None) or getattr(seq, "get_master_tracks"))()):
        if isinstance(tr, unreal.MovieSceneAudioTrack) and str(tr.get_display_name()).startswith("Crowd"):
            getattr(seq, "remove_track", getattr(seq, "remove_master_track", None))(tr)
    if not emitters:
        log("crowd sound: no show emitters in this level (build_crowd_sound.py places them)")
        return 0
    plan, end = emitter_plan(songs, by_kind, len(emitters))
    try:
        need = int(round((end + 35000) / 1000.0 * fps))      # room for the ovation
        if seq.get_playback_end() < need:
            seq.set_playback_end(need)
    except Exception as exc:
        log(f"crowd sound: could not extend the sequence ({exc})")

    def fr(ms):
        return int(round(ms / 1000.0 * fps))
    n = 0
    for em, rows in zip(emitters, plan):
        try:
            b = seq.add_possessable(em)
            tracks = {}
            for lane in ("bed", "event", "clap"):
                tracks[lane] = b.add_track(unreal.MovieSceneAudioTrack)
                try:
                    tracks[lane].set_display_name(f"Crowd {lane}")
                except Exception:
                    pass
        except Exception as exc:
            log(f"crowd sound: {em.get_actor_label()} could not take an audio track ({exc})")
            continue
        # events can overlap each other (a roar still tailing off as the next song's scream starts): own rows
        row_end = []
        for kind, t0, t1, name, off in sorted(rows, key=lambda r: r[1]):
            sw = sounds.get(name)
            if not sw:
                continue
            lane = "bed" if kind == "bed" else "clap" if kind == "clap" else "event"
            sec = tracks[lane].add_section()
            sec.set_sound(sw)
            sec.set_range(fr(t0), max(fr(t0) + 1, fr(t1)))
            if lane == "event":
                row = next((i for i, e in enumerate(row_end) if e <= t0), None)
                if row is None:
                    row = len(row_end)
                    row_end.append(0)
                row_end[row] = t1
                try:
                    sec.set_row_index(row)
                except Exception:
                    pass
            n += 1
    log(f"crowd sound: {n} sections on {len(emitters)} emitters round the house")
    return n


def place(level_actors, venue_loc, seats_json, concourse_json, sounds, floor_z_cm=0.0, log=print, show_count=4):
    """Place the chatter round the bowl and the concourses, and the show emitters. Returns the show emitters."""
    unreal = _u()
    sub = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    for a in list(level_actors):
        f = str(a.get_folder_path())
        if f == FOLDER or f.startswith(FOLDER + "/"):
            sub.destroy_actor(a)
    man, by_kind = library()
    walla_b = [sounds[e["name"]] for e in by_kind.get("walla_bowl", []) if e["name"] in sounds]
    walla_c = [sounds[e["name"]] for e in by_kind.get("walla_concourse", []) if e["name"] in sounds]

    def spawn(label, folder, loc, sound=None):
        a = sub.spawn_actor_from_class(unreal.AmbientSound, unreal.Vector(*loc))
        a.set_actor_label(label)
        a.set_folder_path(f"{FOLDER}/{folder}")
        comp = a.get_editor_property("audio_component")
        if sound:
            comp.set_sound(sound)
            _setp(comp, "auto_activate", True, log)
        else:
            _setp(comp, "auto_activate", False, log)
        return a

    vx, vy, vz = venue_loc.x, venue_loc.y, venue_loc.z
    # the sold house: seats in front of the stage line, binned by direction from the field and by height
    seats = json.load(open(seats_json))
    pts = []
    for sec in seats["sections"]:
        for x, y, z, _yaw, _row, view in sec["seats"]:
            if view != 2:
                pts.append((x, y, z))
    zs = sorted(p[2] for p in pts)
    zsplit = zs[len(zs) // 2] if zs else 0.0
    cx = sum(p[0] for p in pts) / max(1, len(pts))
    cy = sum(p[1] for p in pts) / max(1, len(pts))
    bins = {}
    for x, y, z in pts:
        az = math.degrees(math.atan2(y - cy, x - cx)) % 360.0
        key = (int(az // 30), z > zsplit)
        b = bins.setdefault(key, [0.0, 0.0, 0.0, 0])
        b[0] += x
        b[1] += y
        b[2] += z
        b[3] += 1
    nw = 0
    for i, (key, (sx, sy, sz, c)) in enumerate(sorted(bins.items())):
        if c < 400:
            continue
        spawn(f"SV_CrowdWalla_Bowl_{nw + 1:02d}", "Bowl", (vx + sx / c, vy + sy / c, vz + sz / c + 150.0),
              walla_b[nw % len(walla_b)] if walla_b else None)
        nw += 1
    # the floor crowd: two chatter points either side of the runway, in front of the stage
    for j, dy in enumerate((-2500.0, 2500.0)):
        spawn(f"SV_CrowdWalla_Floor_{j + 1:02d}", "Floor", (vx + cx * 0.3, vy + dy, floor_z_cm + 170.0),
              walla_b[(nw + j) % len(walla_b)] if walla_b else None)
    log(f"crowd sound: chatter in {nw} blocks of the bowl and 2 on the floor")

    # concourses: one chatter point per stretch of concourse that has people on it (by direction and level)
    ncc = 0
    if concourse_json and os.path.exists(concourse_json):
        cm = json.load(open(concourse_json))
        groups = {}
        for x, y, z, _yaw in cm.get("people", []):
            key = (int((math.degrees(math.atan2(y, x)) % 360.0) // 12), round(z / 4.0))
            g = groups.setdefault(key, [0.0, 0.0, 0.0, 0])
            g[0] += x
            g[1] += y
            g[2] += z
            g[3] += 1
        for key, (sx, sy, sz, c) in sorted(groups.items()):
            if c < 4:
                continue
            p = (sx / c, sy / c, sz / c)
            spawn(f"SV_CrowdWalla_Concourse_{ncc + 1:02d}", "Concourse",
                  (vx + p[0] * 100.0, vy - p[1] * 100.0, vz + p[2] * 100.0 + 160.0),
                  walla_c[ncc % len(walla_c)] if walla_c else None)
            ncc += 1
    log(f"crowd sound: chatter on {ncc} stretches of concourse")

    # show emitters: the house in front of the stage, left / centre / right, low and high, plus the floor
    house = [(x, y, z) for x, y, z in pts if x > cx - 2000.0]
    em = []
    if house:
        ys = sorted(p[1] for p in house)
        cuts = [ys[len(ys) // 3], ys[2 * len(ys) // 3]]
        groups = {}
        for x, y, z in house:
            side = 0 if y < cuts[0] else 1 if y < cuts[1] else 2
            groups.setdefault((side, z > zsplit), []).append((x, y, z))
        order = [(0, False), (2, False), (1, True), (0, True), (2, True)]
        for k in order[: max(1, show_count - 1)]:
            g = groups.get(k)
            if not g:
                continue
            p = [sum(v[i] for v in g) / len(g) for i in range(3)]
            em.append(spawn(f"{SHOW_PREFIX}{len(em) + 1:02d}", "Show", (vx + p[0], vy + p[1], vz + p[2] + 200.0)))
    em.append(spawn(f"{SHOW_PREFIX}{len(em) + 1:02d}", "Show", (vx + cx * 0.3, vy, floor_z_cm + 200.0)))
    log(f"crowd sound: {len(em)} show emitters round the house")
    return em


def raise_voice_count(log=print, channels=96):
    """Unreal's default of 32 voices is tight for a stadium. Raise it in DefaultEngine.ini (Mac and Windows)."""
    unreal = _u()
    import re
    try:
        ini = os.path.join(unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_config_dir()), "DefaultEngine.ini")
        text = open(ini).read() if os.path.exists(ini) else ""
        for sect in ("/Script/MacTargetPlatform.MacTargetSettings", "/Script/WindowsTargetPlatform.WindowsTargetSettings"):
            hdr = f"[{sect}]"
            if hdr not in text:
                text = text.rstrip() + f"\n\n{hdr}\nAudioMaxChannels={channels}\n"
                continue
            start = text.index(hdr) + len(hdr)
            nxt = text.find("\n[", start)
            body = text[start:nxt if nxt >= 0 else len(text)]
            m = re.search(r"^AudioMaxChannels\s*=\s*(\d+)", body, re.M)
            if m and int(m.group(1)) >= channels:
                continue
            body = (body[:m.start()] + f"AudioMaxChannels={channels}" + body[m.end():]) if m else \
                f"\nAudioMaxChannels={channels}" + body
            text = text[:start] + body + (text[nxt:] if nxt >= 0 else "")
        open(ini, "w").write(text)
        log(f"crowd sound: up to {channels} voices at once ({ini}); restart the editor for it to take")
    except Exception as exc:
        log(f"crowd sound: could not raise the voice count ({exc})")


if __name__ == "__main__":  # cloud check: write the crowd sound script without Unreal
    import sys
    sl = sys.argv[1] if len(sys.argv) > 1 else os.path.join(REPO, "content/choreo/arizona_rae/setlist.json")
    songs, name = songs_from_setlist(sl)
    out = sys.argv[2] if len(sys.argv) > 2 else os.path.join(os.path.dirname(sl), "crowd_sound_script.md")
    nb, ne, nc = write_script(songs, out, name)
    print(f"{nb} sections, {ne} crowd moments, {nc} clap-alongs -> {out}")
    if os.path.exists(os.path.join(SRC, "crowd_sounds.json")):
        plan, end = emitter_plan(songs, library()[1], 4)
        print(f"{sum(len(p) for p in plan)} sound sections on 4 emitters, show {end / 1000:.1f} s")
