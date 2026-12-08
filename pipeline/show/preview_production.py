"""Rob Hayes and his four dancers on the stadium_horizon deck, for build_band.py --preview --show (a still of the
full production from the cloud: band, DJ, Rob with his mic, dancers, red LED columns, follow spots).

Each performer is his or her skeletal mesh posed at one frame of a real clip, baked to a static mesh in place.
"""
from __future__ import annotations

import math
from pathlib import Path

import bpy  # type: ignore
from mathutils import Matrix, Vector  # type: ignore

REPO = Path(__file__).resolve().parents[2]
CH = REPO / "unreal/SourceArt/Characters"
# (mesh, clip, frame, x, y): Rob centre downstage, dancers in a V behind him
CAST = [
    (CH / "RobHayes/SK_RobHayes_UE4.fbx", CH / "RobHayes/Anims/A_RobHayes_HipHopGroove.fbx", 60, -56.5, 0.0),
    (CH / "RobDancers/SK_RobDancer1_UE4.fbx", CH / "RobDancers/Anims/A_RobDancer1_HipHopFull.fbx", 90, -58.5, -3.0),
    (CH / "RobDancers/SK_RobDancer2_UE4.fbx", CH / "RobDancers/Anims/A_RobDancer2_HipHopFull.fbx", 90, -58.5, 3.0),
    (CH / "RobDancers/SK_RobDancer3_UE4.fbx", CH / "RobDancers/Anims/A_RobDancer3_HipHopFull.fbx", 120, -60.5, -6.0),
    (CH / "RobDancers/SK_RobDancer4_UE4.fbx", CH / "RobDancers/Anims/A_RobDancer4_HipHopFull.fbx", 120, -60.5, 6.0),
]
DECK_Z = 2.5
FACE_AUDIENCE = math.radians(90)  # the rigs face -y in Blender; the audience is +x


def _import(path):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.fbx(filepath=str(path))
    return [o for o in bpy.data.objects if o not in before]


def pose_baked(mesh_fbx, clip_fbx, frame, x, y, sc):
    new = _import(mesh_fbx)
    arm = next(o for o in new if o.type == "ARMATURE")
    anim = _import(clip_fbx)
    arm2 = next(o for o in anim if o.type == "ARMATURE")
    act = arm2.animation_data.action
    ad = arm.animation_data_create()
    ad.action = act
    try:
        ad.action_slot = act.slots[0]
    except Exception:
        pass
    for o in anim:
        bpy.data.objects.remove(o, do_unlink=True)
    sc.frame_set(frame)
    deps = bpy.context.evaluated_depsgraph_get()
    M = Matrix.Translation((x, y, DECK_Z)) @ Matrix.Rotation(FACE_AUDIENCE, 4, "Z")
    out = []
    for o in [c for c in new if c.type == "MESH"]:
        me = bpy.data.meshes.new_from_object(o.evaluated_get(deps), preserve_all_data_layers=True, depsgraph=deps)
        ob = bpy.data.objects.new(o.name + "_posed", me)
        ob.matrix_world = M @ o.matrix_world
        sc.collection.objects.link(ob)
        out.append(ob)
    for o in new:
        bpy.data.objects.remove(o, do_unlink=True)
    return out


def add(sc, led_images=()):
    if led_images:
        led_screens(sc, led_images)
    for mesh, clip, f, x, y in CAST:
        pose_baked(mesh, clip, f, x, y, sc)
    # follow spots from the front of house truss on Rob and a warm wash over the dancers
    for tgt, en, size, col in (((-56.5, 0, DECK_Z + 1.2), 9000, 9, (1, 0.95, 0.9)),
                               ((-59.5, 0, DECK_Z + 1.0), 6000, 26, (1.0, 0.35, 0.3))):
        L = bpy.data.lights.new("follow", "SPOT")
        L.energy, L.spot_size, L.shadow_soft_size, L.color = en, math.radians(size), 0.3, col
        lo = bpy.data.objects.new("follow", L)
        lo.location = (-20, 0, 16)
        lo.rotation_euler = (Vector(tgt) - lo.location).to_track_quat("-Z", "Y").to_euler()
        sc.collection.objects.link(lo)
    print(f"show preview: Rob and {len(CAST) - 1} dancers on the deck")


# the LED columns of the greybox deck (y, height), as build_band.render_preview makes them at x = -71
COLUMNS = ((-36, 14), (-27, 20), (-18, 26), (-9, 18), (0, 32), (9, 18), (18, 26), (27, 20), (36, 14))


def led_screens(sc, images):
    """Each column's audience face shows a frame of Rob's LED edit (centre column the graphic, the rest the visuals)."""
    mats = []
    for i, path in enumerate(images):
        m = bpy.data.materials.new(f"LEDFrame{i}")
        m.use_nodes = True
        nt = m.node_tree
        nt.nodes.clear()
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = bpy.data.images.load(str(path))
        em = nt.nodes.new("ShaderNodeEmission")
        em.inputs["Strength"].default_value = 3.0
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        nt.links.new(tex.outputs["Color"], em.inputs["Color"])
        nt.links.new(em.outputs["Emission"], out.inputs["Surface"])
        mats.append(m)
    for y, h in COLUMNS:
        w = 6 if abs(y) not in (0, 18) else 8
        me = bpy.data.meshes.new("LEDFace")
        x = -69.98
        me.from_pydata([(x, y - w / 2, 2.5), (x, y + w / 2, 2.5), (x, y + w / 2, 2.5 + h), (x, y - w / 2, 2.5 + h)],
                       [], [(0, 1, 2, 3)])
        uv = me.uv_layers.new()
        # crop the 16:9 frame to the column's shape, centred
        aspect = (w / h) / (16 / 9)
        u0, u1 = 0.5 - aspect / 2, 0.5 + aspect / 2
        for li, (u, v) in enumerate(((u0, 0), (u1, 0), (u1, 1), (u0, 1))):
            uv.data[li].uv = (u, v)
        ob = bpy.data.objects.new("LEDFace", me)
        ob.data.materials.append(mats[0] if y == 0 else mats[1 % len(mats)])
        sc.collection.objects.link(ob)
