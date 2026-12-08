"""Crowd preview: a stadium section of baked fans, posed from the VAT files the way Unreal reads them (UV 1
addresses, the EXR offsets, the same palette and temperament rules as M_CrowdVAT), lit like a show.
Run with a Python that has bpy:  python pipeline/crowd/preview_crowd.py -- out.png <crowd energy 0..1> [lineup]
(lineup: one of each fan in two rows, women in front, in white light)
"""
import json, math, os, random, sys
import bpy
import numpy as np
REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, os.path.join(REPO, "unreal/Scripts"))
import sv_crowd as C  # noqa: E402  (palette and roles, shared with the Unreal material)
B = os.path.join(REPO, "unreal/SourceArt/Crowd") + "/"
out = sys.argv[sys.argv.index("--") + 1]
energy = float(sys.argv[sys.argv.index("--") + 2])
bake = json.load(open(B + "Baked/crowd_bake.json"))
clips = bake["clips"]
bpy.ops.wm.read_factory_settings(use_empty=True)
scn = bpy.context.scene
photos = {}
def photo(name):
    if name not in photos:
        photos[name] = bpy.data.images.load(B + f"Scanned3DPeoplePack/Textures/{name}_dif.png")
    return photos[name]
fans = {}
for v in bake["variants"]:
    before = set(bpy.data.objects)
    bpy.ops.import_scene.fbx(filepath=B + "Baked/" + v["lods"][0]["file"])
    o = [x for x in bpy.data.objects if x not in before and x.type == "MESH"][0]
    me = o.data
    n = len(me.vertices)
    co = np.empty(n * 3, np.float32); me.vertices.foreach_get("co", co); co = co.reshape(-1, 3)
    M = np.array(o.matrix_world); co = co @ M[:3, :3].T + M[:3, 3]
    uv = np.empty(len(me.loops) * 2, np.float32); me.uv_layers["VAT"].data.foreach_get("uv", uv); uv = uv.reshape(-1, 2)
    li = np.empty(len(me.loops), np.int32); me.loops.foreach_get("vertex_index", li)
    addr = np.zeros((n, 2), np.int32); addr[li, 0] = np.round(uv[:, 0]); addr[li, 1] = np.round(1 - uv[:, 1])
    img = bpy.data.images.load(B + "Baked/" + v["pos"]); w, h = img.size
    px = np.array(img.pixels[:], np.float32).reshape(h, w, 4)[::-1]; bpy.data.images.remove(img)
    fans[v["id"]] = (o, co, addr, px, v)
    o.hide_render = True
rng = random.Random(7)
ids = list(fans)
def pal(role, r):
    cols = C.PALETTE.get(role)
    return cols[min(int(r * len(cols)), len(cols) - 1)] if cols else (0.02, 0.02, 0.02)
k = 0
lineup = "lineup" in sys.argv        # one of each fan, women in front, in white light
if lineup:
    wm, mn = [i for i in ids if i.startswith("F")], [i for i in ids if not i.startswith("F")]
    spots = [(i, j, vid) for j, group in enumerate((wm, mn)) for i, vid in enumerate(group)]
else:
    spots = [(seat, row, ids[rng.randrange(len(ids))]) for row in range(7) for seat in range(18)]
for seat, row, vid in spots:
    if True:
        o, co, addr, px, v = fans[vid]
        rnd = rng.random()
        r1, r2, r3 = (rnd * 13.17 + 0.37) % 1, (rnd * 71.31 + 0.11) % 1, (rnd * 37.93 + 0.53) % 1
        lvl = energy * 3.4 - 0.2 + (r1 - 0.5) * 1.1
        band = int(min(3, max(0, math.floor(lvl + 0.5))))
        ids_b = [i for i, c in enumerate(clips) if c["band"] == band]
        c = clips[ids_b[min(int(r3 * len(ids_b)), len(ids_b) - 1)]]
        f = int(rng.random() * c["frames"])
        rows = (c["start"] + f) * v["rowsPerFrame"] + addr[:, 1]
        off = px[rows, addr[:, 0], :3] / 100.0
        p = co + np.stack([off[:, 0], -off[:, 1], off[:, 2]], 1)
        me = o.data.copy(); me.vertices.foreach_set("co", p.ravel()); me.update()
        ob = bpy.data.objects.new(f"fan{k}", me); scn.collection.objects.link(ob)
        # the section rises away from the stage (stage at -Y in Blender: fans face -Y)
        ob.location = (seat * 0.52 - 4.4 + rng.uniform(-0.05, 0.05), row * 0.86, row * 0.42)
        if lineup:
            ob.location = ((seat - (len(wm if row == 0 else mn) - 1) / 2) * 0.78, row * 1.6, row * 0.85)
        ob.rotation_euler = (0, 0, math.radians(rng.uniform(-9, 9)))
        s = rng.uniform(0.95, 1.05); ob.scale = (s, s, s)
        for si, sl in enumerate(v["slots"]):
            role = sl["role"]
            m = bpy.data.materials.new(f"m{k}_{si}"); m.use_nodes = True
            bs = m.node_tree.nodes["Principled BSDF"]; bs.inputs["Roughness"].default_value = C.ROUGH.get(role, 0.75)
            if role == "scan":
                t = m.node_tree.nodes.new("ShaderNodeTexImage"); t.image = photo(sl["name"].replace("_mat", ""))
                u = m.node_tree.nodes.new("ShaderNodeUVMap"); u.uv_map = "UVMap"
                m.node_tree.links.new(u.outputs[0], t.inputs[0]); m.node_tree.links.new(t.outputs[0], bs.inputs["Base Color"])
            elif role == "skin":
                tone = v.get("skinRGB") or (0.45, 0.3, 0.22)
                bs.inputs["Base Color"].default_value = tuple(tone if v.get("skinExact") else C.skin_tone(tone)) + (1,)
            else:
                rr = (rnd * (17.0 + C.ROLES[role] * 7.31) + C.ROLES[role] * 0.173) % 1
                bs.inputs["Base Color"].default_value = pal(role, rr) + (1,)
            me.materials[si] = m
        k += 1
# a dark bowl, stage light washing the section, haze-free
floor = bpy.data.meshes.new("steps"); verts, faces = [], []
for row in range(8):
    y0, z = row * 0.86 - 0.5, row * 0.42
    b = len(verts); verts += [(-6, y0, z), (6, y0, z), (6, y0 + 0.86, z), (-6, y0 + 0.86, z), (-6, y0 + 0.86, z + 0.42), (6, y0 + 0.86, z + 0.42)]
    faces += [(b, b + 1, b + 2, b + 3), (b + 3, b + 2, b + 5, b + 4)]
floor.from_pydata(verts, [], faces); fo = bpy.data.objects.new("steps", floor); scn.collection.objects.link(fo)
fm = bpy.data.materials.new("conc"); fm.use_nodes = True; fm.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.03, 0.03, 0.035, 1); floor.materials.append(fm)
w = bpy.data.worlds.new("w"); w.use_nodes = True; w.node_tree.nodes["Background"].inputs[0].default_value = (0.01, 0.012, 0.02, 1); w.node_tree.nodes["Background"].inputs[1].default_value = 1.0; scn.world = w
for (x, col, en) in ((-6, (0.4, 0.6, 1.0), 2500), (6, (1.0, 0.35, 0.6), 2500), (0, (1, 0.95, 0.9), 1800)):
    L = bpy.data.lights.new("spot", "SPOT"); L.energy = en; L.color = col; L.spot_size = math.radians(70)
    lo = bpy.data.objects.new("spot", L); scn.collection.objects.link(lo); lo.location = (x, -9, 5)
    d = np.array([0, 3.0, 1.5]) - np.array(lo.location); lo.rotation_euler = (math.atan2(math.hypot(d[0], d[1]), -d[2]), 0, math.atan2(d[1], d[0]) - math.pi / 2)
cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam")); scn.collection.objects.link(cam)
cam.data.lens = 32; cam.location = (2.2, -6.5, 1.9); cam.rotation_euler = (math.radians(84), 0, math.radians(17)); scn.camera = cam
scn.render.engine = "CYCLES"; scn.cycles.device = "CPU"; scn.cycles.samples = 48; scn.cycles.use_denoising = True
scn.render.resolution_x, scn.render.resolution_y = 1280, 720
scn.view_settings.view_transform = "AgX" if "AgX" in [i.name for i in bpy.types.ColorManagedViewSettings.bl_rna.properties["view_transform"].enum_items] else "Filmic"
if lineup:
    for o_ in [x for x in scn.objects if x.type == "LIGHT"]:
        o_.data.color = (1, 0.97, 0.94); o_.data.energy *= 2.2; o_.data.spot_size = math.radians(110)
    cam.data.lens = 50; cam.location = (0, -15.5, 2.3); cam.rotation_euler = (math.radians(87), 0, 0)
    scn.render.resolution_x, scn.render.resolution_y = 1920, 900
scn.render.filepath = out; bpy.ops.render.render(write_still=True)
print("SHOT", out, k)
