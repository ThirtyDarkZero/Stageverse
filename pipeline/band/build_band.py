"""Arizona Rae's band: risers, gear, the six players in Thirty Dark Zero FC kit, and their playing loops.

    bvenv/bin/python -I pipeline/band/build_band.py --band content/band/stadium_horizon.json \
        [--out unreal/SourceArt/Band] [--only Drums,DJ] [--preview out.png] [--no-kit]

Writes to --out:
  SM_Band_Risers.fbx           the six LED risers, kit frame (place at the kit origin, like the steel)
  SM_Band_<Gear>.fbx           each player's standing gear (drum kit, keys rig, DJ booth, amps), player frame
  SK_Band_<Role>.fbx           the player in the club kit with what they hold (guitar + strap, bass, sticks,
                               headphones) skinned to their skeleton; texture T_Band_<Role>.png beside it
  A_Band_<Role>_Play.fbx       2-bar playing loop at 120 BPM (8 beats, 120 frames, 30 fps)
  A_Band_<Role>_Idle.fbx       the same pose with almost no movement (between songs)
  band_manifest.json           where everything goes (kit metres, yaw), clip lengths, BPM of the loops
--preview renders the band in place on a greybox deck (three moments of the loop) instead of exporting.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import sys
from pathlib import Path

import bpy  # type: ignore
import numpy as np
from mathutils import Matrix, Vector  # type: ignore

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(REPO / "pipeline/motion"))
sys.path.insert(0, str(REPO / "pipeline/obsidian"))
import retarget_rot as rr  # noqa: E402
from blender_util import to_object  # noqa: E402
import hyper_gear  # noqa: E402
import props  # noqa: E402
import roles  # noqa: E402
from geo import Soup  # noqa: E402
from rigpose import Poser  # noqa: E402

PEOPLE = REPO / "unreal/SourceArt/Crowd/Scanned3DPeoplePack"

# preview colours (Unreal gets real materials from sv_band.py)
LOOK = {
    "BandBlack": ((0.02, 0.02, 0.02), 0.6, 0), "BandCarpet": ((0.012, 0.012, 0.012), 0.95, 0),
    "BandLED": ((0.05, 0.35, 1.0), 0.3, 0, 3.0), "BandTape": ((0.9, 0.9, 0.9), 0.5, 0),
    "Chrome": ((0.85, 0.85, 0.87), 0.12, 1), "DrumShell": ((0.03, 0.03, 0.035), 0.15, 0.3),
    "DrumHead": ((0.88, 0.86, 0.8), 0.5, 0), "Cymbal": ((0.75, 0.55, 0.2), 0.25, 1),
    "KickLogo": ((1, 1, 1), 0.4, 0, 2.0), "DrumThrone": ((0.02, 0.02, 0.02), 0.7, 0), "DrumRug": ((0.05, 0.04, 0.04), 1, 0),
    "Speaker": ((0.03, 0.03, 0.03), 0.9, 0), "AmpHead": ((0.02, 0.02, 0.02), 0.5, 0), "AmpPanel": ((0.7, 0.6, 0.3), 0.3, 1),
    "KeysBody": ((0.02, 0.02, 0.02), 0.35, 0), "KeysWhite": ((0.92, 0.92, 0.9), 0.3, 0),
    "KeysBlack": ((0.01, 0.01, 0.01), 0.3, 0), "KeysPanel": ((0.4, 0.05, 0.05), 0.4, 0, 1.0),
    "BoothFacade": ((0.9, 0.75, 0.3), 0.3, 0, 2.5), "DJGear": ((0.04, 0.04, 0.045), 0.4, 0.2),
    "Screen": ((0.2, 0.4, 0.9), 0.2, 0, 2.0), "GuitarBody": ((0.01, 0.01, 0.01), 0.08, 0.1),
    "BassBody": ((0.75, 0.6, 0.15), 0.1, 0.3), "GuitarNeck": ((0.75, 0.55, 0.3), 0.4, 0),
    "Fretboard": ((0.1, 0.06, 0.03), 0.5, 0), "Pickguard": ((0.06, 0.06, 0.06), 0.15, 0), "Strap": ((0.03, 0.03, 0.03), 0.8, 0),
    "Stick": ((0.8, 0.65, 0.4), 0.5, 0), "Headphones": ((0.02, 0.02, 0.02), 0.3, 0.2),
}


def mat(name):
    m = bpy.data.materials.get(name)
    if m and m.get("sv_look"):
        return m
    m = m or bpy.data.materials.new(name)
    m["sv_look"] = 1
    m.use_nodes = True
    bsdf = m.node_tree.nodes["Principled BSDF"]
    lk = LOOK.get(name)
    if lk:
        bsdf.inputs["Base Color"].default_value = (*lk[0], 1)
        bsdf.inputs["Roughness"].default_value = lk[1]
        bsdf.inputs["Metallic"].default_value = lk[2]
        if len(lk) > 3:
            bsdf.inputs["Emission Color"].default_value = (*lk[0], 1)
            bsdf.inputs["Emission Strength"].default_value = lk[3]
    return m


def soup_object(name, s: Soup):
    ob = to_object(name, s, merge=0)
    for i, sl in enumerate(ob.material_slots):
        ob.material_slots[i].material = mat(sl.material.name if sl.material else "BandBlack")
    return ob


def load_person(name):
    new = rr.import_fbx(PEOPLE / "People" / f"{name}.fbx")
    arm = next(o for o in new if o.type == "ARMATURE")
    meshes = [o for o in new if o.type == "MESH"]
    roots = [o for o in new if o.parent is None]
    return arm, meshes, roots, new


def load_model(pl):
    """A Hyper3D player (hyper_people.py prep): <Role>.fbx, one material M_Person_<Role>, texture T_<Role>.png
    beside it already in the club kit (alpha = skin)."""
    fbx = REPO / pl["model"]
    new = rr.import_fbx(fbx)
    arm = next(o for o in new if o.type == "ARMATURE")
    meshes = [o for o in new if o.type == "MESH"]
    roots = [o for o in new if o.parent is None]
    return arm, meshes, roots, new, fbx.with_name(f"T_{pl['role']}.png")


def textured(mats_of, png, alpha_is_skin=True):
    """Put png on the person's material(s) for the preview, keeping the material name (the FBX slot name)."""
    img = bpy.data.images.load(str(png), check_existing=True)
    if alpha_is_skin:
        img.alpha_mode = "CHANNEL_PACKED"
    for o in mats_of:
        for sl in o.material_slots:
            m = sl.material
            m.use_nodes = True
            nt = m.node_tree
            t = nt.nodes.new("ShaderNodeTexImage")
            t.image = img
            bsdf = nt.nodes.get("Principled BSDF") or nt.nodes.new("ShaderNodeBsdfPrincipled")
            nt.links.new(t.outputs[0], bsdf.inputs["Base Color"])
            bsdf.inputs["Roughness"].default_value = 0.65


def hyper_pieces(gob, pieces):
    """Place the Hyper3D gear pieces (player frame) and join them into the gear object."""
    obs = [hyper_gear.place(name, at=at, **kw) for name, at, kw in pieces]
    bpy.ops.object.select_all(action="DESELECT")
    for o in obs + [gob]:
        o.select_set(True)
    bpy.context.view_layer.objects.active = gob
    bpy.ops.object.join()
    return [name for name, _, _ in pieces]


def hyper_instrument(role, name):
    """The Hyper3D guitar or bass in the role's playing position: the model stands up z with its top facing -y;
    its z goes along the neck (role.u), -y out of the top (role.v), x across (role.w), tail end below the body
    centre C by about a quarter of its length. Sets role.nut so the fretting hand finds the neck."""
    L = hyper_gear.GEAR[name][1]
    tail, head = {"guitar_s": (0.27, 0.19), "guitar_lp": (0.25, 0.18), "bass": (0.30, 0.20)}[name]
    u, v, w = role.u, role.v, role.w
    M = Matrix((w, -v, u)).transposed().to_4x4()
    M.translation = role.C - u * tail
    ob = hyper_gear.place(name, M=M)
    role.nut = L - tail - head
    return ob


def person_texture(name, meshes, kit_png=None):
    png = kit_png or (PEOPLE / "Textures" / f"{name.replace('_ue4', '')}_dif.png")
    img = bpy.data.images.load(str(png), check_existing=True)
    m = bpy.data.materials.new(f"M_{name}")
    m.use_nodes = True
    nt = m.node_tree
    t = nt.nodes.new("ShaderNodeTexImage")
    t.image = img
    bsdf = nt.nodes["Principled BSDF"]
    nt.links.new(t.outputs[0], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.6
    for o in meshes:
        o.data.materials.clear()
        o.data.materials.append(m)
    return m


def skin_to(arm, ob, bone):
    ob.parent = arm
    vg = ob.vertex_groups.new(name=bone)
    vg.add(list(range(len(ob.data.vertices))), 1.0, "REPLACE")
    mod = ob.modifiers.new("Armature", "ARMATURE")
    mod.object = arm
    # its vertices are in world rest coords; keep them there under the armature
    ob.matrix_parent_inverse = arm.matrix_world.inverted()


def place_matrix(x, y, z, turn_deg, sign_y):
    """Person frame -> kit frame. Person faces -y; on stage they face +x (the audience), turned toward the centre
    by turn_deg. Rotating by a about z maps -y onto (sin a, -cos a), so a = heading + 90 deg."""
    h = math.radians(turn_deg) * (1 if sign_y < 0 else -1)
    return Matrix.Translation((x, y, z)) @ Matrix.Rotation(h + math.pi / 2, 4, "Z"), math.degrees(h)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--band", type=Path, default=REPO / "content/band/stadium_horizon.json")
    ap.add_argument("--out", type=Path, default=REPO / "unreal/SourceArt/Band")
    ap.add_argument("--only", default="")
    ap.add_argument("--preview", type=Path)
    ap.add_argument("--beats", default="0,2.5,5")
    ap.add_argument("--cams", default="", help="preview cameras: wide and/or role names (default all)")
    ap.add_argument("--samples", type=int, default=32)
    ap.add_argument("--beat", type=float, default=0.0, help="preview: the moment of the loop to show")
    ap.add_argument("--mode", default="play", help="preview: play, idle or hype (the DJ's crowd work)")
    ap.add_argument("--no-kit", action="store_true", help="keep their own clothes (skip the club kit texture)")
    ap.add_argument("--led", default="", help="preview --show: LED frame images (centre column, then the rest)")
    ap.add_argument("--show", action="store_true", help="preview: add Rob and his dancers on the deck (full production)")
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    a = ap.parse_args(argv)
    band = json.loads(a.band.read_text())
    bpy.ops.wm.read_factory_settings(use_empty=True)
    a.out.mkdir(parents=True, exist_ok=True)
    only = set(x for x in a.only.split(",") if x)
    risers = {r["id"]: r for r in band["risers"]}
    manifest = {"band": band["name"], "stageKit": band["stageKit"], "loopBpm": roles.BPM, "loopBeats": roles.BEATS,
                "fps": roles.FPS, "frames": roles.FRAMES + 1, "risers": "SM_Band_Risers.fbx", "players": []}

    rob = soup_object("SM_Band_Risers", props.risers(band))
    if not a.preview:
        export_static(rob, a.out / "SM_Band_Risers.fbx")
    beats = [a.beat]
    gear_tex = []  # Hyper3D pieces whose textures go next to the FBX files
    for pl in band["players"]:
        if only and pl["role"] not in only:
            continue
        r = risers[pl["riser"]]
        z = band["deck_z"] + r["h"]
        M, heading = place_matrix(pl["x"], pl["y"], z, pl["turn_deg"], pl["y"])
        hyper = pl.get("gear") == "hyper3d"
        if hyper:
            gear, pts, pieces = props.hyper_rig(pl["rig"])
            gob = soup_object(f"SM_Band_{pl['role']}Gear", gear)
            gear_tex += hyper_pieces(gob, pieces)
            gob.name = f"SM_Band_{pl['role']}Gear"
        else:
            gear, pts = props.gear(pl["rig"])
            gob = soup_object(f"SM_Band_{pl['role']}Gear", gear)
        if pl.get("model"):
            arm, meshes, roots, new, png = load_model(pl)
            kit_png = a.out / f"T_Band_{pl['role']}.png"
            if not a.preview:
                shutil.copyfile(png, kit_png)
            textured(meshes, png)
        else:
            arm, meshes, roots, new = load_person(pl["person"])
            kit_png = None
            if not a.no_kit:
                import kit_texture
                kit_png = a.out / f"T_Band_{pl['role']}.png"
                if not kit_png.exists():
                    kit_texture.make(arm, meshes, PEOPLE / "Textures" / f"{pl['person'].replace('_ue4', '')}_dif.png",
                                     kit_png, number=pl.get("number", "85"))
            person_texture(pl["person"], meshes, kit_png)
        p = Poser(arm)
        p.mesh_points = rest_points(meshes)     # head-worn parts (DJ headphones) are fitted to the real head
        b = roles.Body(p)
        role = roles.ROLES[pl["role"]](p, b, pts)
        role.setup()
        inst = hyper_instrument(role, pl["instrument"]) if pl.get("instrument") else None
        held = []
        for s, bone in role.held_parts():
            if inst is not None and s is getattr(role, "soup", None):
                ob, inst = inst, None
                gear_tex.append(pl["instrument"])
            else:
                ob = soup_object(f"Held_{pl['role']}_{bone}", s)
            skin_to(arm, ob, bone)
            held.append(ob)
        if pl["role"] == "Drums":  # sticks: made in the grip pose, then skinned to the hands at rest
            held += drum_sticks(p, role, arm)
        entry = {"role": pl["role"], "person": pl.get("model") or pl["person"], "riser": pl["riser"],
                 "at_m": [pl["x"], pl["y"], z],
                 "heading_deg": heading, "gear": f"SM_Band_{pl['role']}Gear.fbx", "mesh": f"SK_Band_{pl['role']}.fbx",
                 "clips": {}}
        if a.preview:
            snapshot(a, p, role, arm, roots, gob, held, M, beats, pl["role"])
            continue
        export_static(gob, a.out / f"SM_Band_{pl['role']}Gear.fbx")
        export_person(arm, meshes + held, a.out / f"SK_Band_{pl['role']}.fbx")
        rig = rr.Rig(arm, p.names, [], [], [], p.w3n, [])
        for mode in getattr(role, "MODES", ("Play", "Idle")):
            clip = capture(p, role, mode.lower())
            name = f"A_Band_{pl['role']}_{mode}"
            p.reset()
            rr.write_fbx(rig, clip, a.out / f"{name}.fbx", name)
            arm.animation_data_clear()
            entry["clips"][mode] = {"file": f"{name}.fbx", "frames": [1, len(clip.quat)],
                                    "seconds": round((len(clip.quat) - 1) / roles.FPS, 3)}
            print(f"CLIP {name}: {len(clip.quat)} frames")
        manifest["players"].append(entry)
        for o in new + held + [gob]:
            bpy.data.objects.remove(o, do_unlink=True)
    if a.preview:
        render_preview(a, band)
        return
    hyper_gear.textures(a.out, gear_tex)
    mf = a.out / "band_manifest.json"
    if only and mf.exists():  # rebuilt some players: keep the others' entries
        old = json.loads(mf.read_text())
        mine = {e["role"] for e in manifest["players"]}
        manifest["players"] = [e if e["role"] not in mine else next(m for m in manifest["players"] if m["role"] == e["role"])
                               for e in old["players"]] + [m for m in manifest["players"]
                                                          if m["role"] not in {e["role"] for e in old["players"]}]
    mf.write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"band manifest: {len(manifest['players'])} players -> {a.out}")


def capture(p, role, mode):
    F = roles.FRAMES + 1
    qs, locs = [], []
    for f in range(F):
        t = (f % roles.FRAMES) * roles.BEATS / roles.FRAMES
        role.frame(t, mode)
        q, loc = p.capture()
        qs.append(q)
        locs.append(loc)
    return rr.Clip(float(roles.FPS), np.array(qs), np.array(locs))


def drum_sticks(p, role, arm):
    """Sticks made in the grip of beat 0 and carried back to the rest pose through each hand's skin transform."""
    role.frame(0.0, "play")
    out = []
    for side in "lr":
        s, _ = roles.stick_soup(p, side)
        G = p.skin(f"hand_{side}").inverted()
        s.v = [tuple(G @ Vector(v)) for v in s.v]
        ob = soup_object(f"Held_Drums_stick_{side}", s)
        skin_to(arm, ob, f"hand_{side}")
        out.append(ob)
    p.reset()
    return out


def export_static(ob, path):
    bpy.context.view_layer.update()
    for o in bpy.context.view_layer.objects:
        o.select_set(o is ob)
    bpy.ops.export_scene.fbx(filepath=str(path), use_selection=True, object_types={"MESH"}, apply_unit_scale=True,
                             apply_scale_options="FBX_SCALE_ALL", mesh_smooth_type="FACE", path_mode="STRIP")
    print(f"MESH {path.name}: {len(ob.data.polygons):,} triangles")


def export_person(arm, meshes, path):
    for o in bpy.context.view_layer.objects:
        o.select_set(o is arm or o in meshes)
    bpy.ops.export_scene.fbx(filepath=str(path), use_selection=True, object_types={"ARMATURE", "MESH"},
                             apply_unit_scale=True, apply_scale_options="FBX_SCALE_ALL", add_leaf_bones=False,
                             bake_anim=False, mesh_smooth_type="FACE", path_mode="STRIP", embed_textures=False,
                             primary_bone_axis="Y", secondary_bone_axis="X")
    print(f"PERSON {path.name}")


# ---------------------------------------------------------------- preview
def rest_points(meshes):
    """World positions (metres) of every vertex of the person's meshes as modelled (rest pose)."""
    out = []
    for o in meshes:
        if o.type != "MESH":
            continue
        co = np.empty(len(o.data.vertices) * 3, np.float32)
        o.data.vertices.foreach_get("co", co)
        co = co.reshape(-1, 3)
        mw = np.array(o.matrix_world)
        out.append(co @ mw[:3, :3].T + mw[:3, 3])
    return np.concatenate(out) if out else np.zeros((0, 3))


def snapshot(a, p, role, arm, roots, gob, held, M, beats, name):
    """Copy the posed person (mesh + held) at each beat into the scene at its stage place, side by side in time."""
    deps = bpy.context.evaluated_depsgraph_get()
    for k, t in enumerate(beats):
        role.frame(t, a.mode)
        deps.update()
        Mt = Matrix.Translation((0, 0, 0)) if k == 0 else Matrix.Translation((0.0, 0.0, 0.0))
        for o in [x for x in arm.children if x.type == "MESH"]:
            ev = o.evaluated_get(deps)
            me = bpy.data.meshes.new_from_object(ev, preserve_all_data_layers=True, depsgraph=deps)
            ob = bpy.data.objects.new(f"{name}_{k}_{o.name}", me)
            ob.matrix_world = M @ o.matrix_world
            ob.hide_render = k != 0
            ob["beat"] = k
            bpy.context.scene.collection.objects.link(ob)
    gob.matrix_world = M
    for o in [x for x in arm.children if x.type == "MESH"] + list(roots):
        o.hide_render = True
        o.hide_viewport = True
    for o in held:
        o.hide_render = True
    p.reset()


def render_preview(a, band):
    import bpy  # noqa
    sc = bpy.context.scene
    # greybox: main deck, LED columns
    deck = Soup()
    deck.box((-63, 0, 1.25), (18, 60, 2.5), "BandBlack", mats={"+z": "DeckTop"})
    for y, h in ((-36, 14), (-27, 20), (-18, 26), (-9, 18), (0, 32), (9, 18), (18, 26), (27, 20), (36, 14)):
        deck.box((-71, y, 2.5 + h / 2), (2, 6 if abs(y) not in (0, 18) else 8, h), "BandBlack", mats={"+x": "ColLED"})
    LOOK["DeckTop"] = ((0.06, 0.06, 0.065), 0.5, 0)
    LOOK["ColLED"] = ((0.6, 0.2, 0.9), 0.4, 0, 1.2) if not a.show else ((0.25, 0.01, 0.01), 0.4, 0, 0.6)
    soup_object("deck", deck)
    w = bpy.data.worlds.new("w")
    sc.world = w
    w.use_nodes = True
    w.node_tree.nodes["Background"].inputs[0].default_value = (0.004, 0.005, 0.012, 1)
    w.node_tree.nodes["Background"].inputs[1].default_value = 1.0
    LOOK["ColLED"] = ((0.35, 0.1, 0.9), 0.4, 0, 2.0) if not a.show else LOOK["ColLED"]
    for pl in band["players"]:  # a key light on each player from the front truss, like a show special
        r = next(q for q in band["risers"] if q["id"] == pl["riser"])
        z = band["deck_z"] + r["h"]
        L = bpy.data.lights.new("spec", "SPOT")
        L.energy, L.spot_size, L.shadow_soft_size = 2500, math.radians(22), 0.4
        L.color = (1.0, 0.92, 0.85)
        lo = bpy.data.objects.new("spec", L)
        lo.location = (pl["x"] + 9, pl["y"] * 0.8, z + 9)
        lo.rotation_euler = (Vector((pl["x"], pl["y"], z + 1.0)) - lo.location).to_track_quat("-Z", "Y").to_euler()
        sc.collection.objects.link(lo)
    sc.view_settings.view_transform = "AgX"
    for loc, en, col in (((-50, -16, 14), 2.5e3, (0.6, 0.4, 1.0)), ((-50, 16, 14), 2.5e3, (0.3, 0.5, 1.0)),
                         ((-62, 0, 12), 1e3, (1, 0.8, 0.5))):
        L = bpy.data.lights.new("k", "POINT")
        L.energy = en
        L.color = col
        L.shadow_soft_size = 2
        lo = bpy.data.objects.new("k", L)
        lo.location = loc
        sc.collection.objects.link(lo)
    if a.show:
        sys.path.insert(0, str(REPO / "pipeline/show"))
        import preview_production
        preview_production.add(sc, [x for x in a.led.split(",") if x])
    cams = {"wide": ((-32, 0, 7.0), (-68, 0, 4.2), 19), "front": ((-40, 3.0, 3.6), (-60, 0, 5.5), 22)}
    for pl in band["players"]:  # a close-up of each player from the front, a little to the side and above
        r = next(q for q in band["risers"] if q["id"] == pl["riser"])
        z = band["deck_z"] + r["h"]
        h = math.radians(pl["turn_deg"]) * (1 if pl["y"] < 0 else -1)
        hx, hy = math.cos(h), math.sin(h)
        eye = (pl["x"] + 3.4 * hx - 0.9 * hy, pl["y"] + 3.4 * hy + 0.9 * hx, z + 1.5)
        cams[pl["role"]] = (eye, (pl["x"], pl["y"], z + (0.75 if pl["role"] == "Drums" else 1.0)), 45)
    only = [x for x in a.cams.split(",") if x]
    cams = {k: v for k, v in cams.items() if not only or k in only}
    sc.render.engine = "CYCLES"
    sc.cycles.samples = a.samples
    sc.cycles.use_denoising = True
    sc.render.resolution_x, sc.render.resolution_y = 1600, 900
    outs = []
    for k, (eye, tgt, lens) in cams.items():
        cam = bpy.data.objects.new(k, bpy.data.cameras.new(k))
        sc.collection.objects.link(cam)
        cam.location = eye
        d = Vector(tgt) - Vector(eye)
        cam.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
        cam.data.lens = lens
        sc.camera = cam
        sc.render.filepath = str(a.preview.with_name(a.preview.stem + f"_{k}.png"))
        bpy.ops.render.render(write_still=True)
        outs.append(sc.render.filepath)
    print("PREVIEW", outs)


if __name__ == "__main__":
    main()
