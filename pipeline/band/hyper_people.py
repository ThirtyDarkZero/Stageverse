"""Hyper3D (Rodin Gen-2.5 High) people in Blender: the shared clean-up for the fan, the band and Arizona.

  normalize(fbx, height)   import a Rodin-rigged FBX (UE4-mannequin bone names), scale to a real height, feet on the
                           floor, root bone at the origin, and re-skin on the body bones (reweight)
  texels(mesh, W, H, keep) the texture texels of the triangles keep() picks, with their 3D rest positions
  project(...)             put a product photo's print onto the texture (front seen from -Y, back from +Y)
  skin_alpha(rgb)          skin mask for the M_SV_Person look (alpha = skin)
The people face -Y like the scanned people, so placing and yaw maths elsewhere are unchanged.
"""
from __future__ import annotations

from pathlib import Path

import bpy  # type: ignore
import numpy as np
from mathutils import Vector  # type: ignore
from mathutils.bvhtree import BVHTree  # type: ignore
from PIL import Image


def normalize(src, height=1.80, faces=None, split=False):
    """faces: decimate the mesh to about this many triangles first (Rodin's are 250k-500k; a player seen across a
    stadium needs far fewer, and Rob's Intel Mac draws six of them plus Arizona and the crowd)."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.fbx(filepath=str(src))
    arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    mesh = next(o for o in bpy.data.objects if o.type == "MESH")
    zs = [(mesh.matrix_world @ v.co).z for v in mesh.data.vertices]
    s = height / (max(zs) - min(zs))
    pel = arm.matrix_world @ arm.data.bones["pelvis"].head_local
    arm.scale = [c * s for c in arm.scale]
    arm.location = (arm.location - Vector((pel.x, pel.y, min(zs)))) * s
    bpy.context.view_layer.update()
    for o in (arm, mesh):
        o.select_set(True)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    bpy.ops.object.mode_set(mode="EDIT")
    root = arm.data.edit_bones["root"]
    root.head, root.tail = (0, 0, 0), (0, 0.25, 0)
    bpy.ops.object.mode_set(mode="OBJECT")
    zs = [(mesh.matrix_world @ v.co).z for v in mesh.data.vertices]
    print(f"person: {max(zs) - min(zs):.3f} m tall, feet at {min(zs):.3f}")
    if faces:
        decimate(mesh, faces)
    reweight(arm, mesh, split)
    return arm, mesh


def decimate(mesh, faces):
    n0 = sum(len(p.vertices) - 2 for p in mesh.data.polygons)
    if n0 <= faces:
        return
    d = mesh.modifiers.new("dec", "DECIMATE")
    d.ratio = faces / n0
    bpy.context.view_layer.objects.active = mesh
    bpy.ops.object.modifier_apply(modifier=d.name)
    print(f"person: {n0:,} -> {len(mesh.data.polygons):,} triangles")


def reweight(arm, mesh, split=False):
    """Rodin skins to every bone, the root and the IK bones too (on the fan: a whole patch of the polo front on
    ik_hand_r, thighs up to the chest). Nothing animates those in Unreal, so that cloth stayed behind when he moved.
    Skin again with Blender's bone-heat weights on the body bones only."""
    for b in arm.data.bones:
        b.use_deform = not (b.name == "root" or b.name.startswith("ik_"))
    mesh.vertex_groups.clear()
    for m in list(mesh.modifiers):
        if m.type == "ARMATURE":
            mesh.modifiers.remove(m)
    mw = mesh.matrix_world.copy()
    mesh.parent = None
    mesh.matrix_world = mw
    bpy.ops.object.select_all(action="DESELECT")
    mesh.select_set(True)
    arm.select_set(True)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.parent_set(type="ARMATURE_AUTO")
    if split:
        split_limbs(arm, mesh)
    empty = sum(1 for v in mesh.data.vertices if not v.groups)
    print(f"person: re-skinned on {len(mesh.vertex_groups)} body bones, {empty} vertices left unweighted")


ARM = ("upperarm", "lowerarm", "hand", "thumb", "index", "middle", "ring", "pinky")


def limb_side(arm, P):
    """Each point's side, l / r arm or b body, by its distance to the arm bones and to the hip and torso bones, each
    in units of that part's thickness (an arm is about 9 cm across, the hips and thighs much wider): where the arm
    rests on the hip the hip's surface is nearer the forearm's bone than the thigh's in metres, but not in widths."""
    mw = arm.matrix_world

    def pt(b):
        return np.array(mw @ arm.data.bones[b].head_local)

    def dist(chain, r):
        d = np.full(len(P), np.inf)
        for a, b in zip(chain, chain[1:]):
            a, b = pt(a), pt(b)
            ab = b - a
            t = np.clip(((P - a) @ ab) / max(ab @ ab, 1e-9), 0, 1)
            d = np.minimum(d, np.linalg.norm(P - (a + t[:, None] * ab), axis=1) / r)
        return d
    body = np.minimum.reduce([dist(["pelvis", "spine_01", "spine_02", "spine_03", "neck_01"], 0.13),
                              dist(["thigh_l", "calf_l", "foot_l"], 0.10), dist(["thigh_r", "calf_r", "foot_r"], 0.10)])
    dl = np.minimum(dist(["upperarm_l", "lowerarm_l"], 0.055), dist(["lowerarm_l", "hand_l", "middle_02_l"], 0.042))
    dr = np.minimum(dist(["upperarm_r", "lowerarm_r"], 0.055), dist(["lowerarm_r", "hand_r", "middle_02_r"], 0.042))
    return np.array(list("lrb"))[np.argmin(np.stack([dl, dr, body], 1), 1)]


def split_limbs(arm, mesh):
    """Opt-in (normalize(split=True)). Tried on Arizona's lace model 2026-12-06: it ends the webs but leaves holes in
    the hip and scraps of hip on the forearm, because her arms are modelled fused to her sides. The real fix is a
    model generated with the arms held away from the body; this stays for small contacts.
Rodin models stand with their arms against their sides, fused into one surface, so bone heat gives the hip
    some arm weight and the sleeve some hip weight: when she raises an arm a web of lace stretches down to her hip.
    As rig_ue4.fix_parts does for the Meshy model: every vertex goes to one side, an arm (most of its weight on it)
    or the body. Arm vertices lose body weights (the clavicle/chest blend high up stays); body vertices lose arm
    weights, except upper-arm weight around the armpit. Copies of a vertex split along a UV seam decide together."""
    names = [g.name for g in mesh.vertex_groups]
    n = len(mesh.data.vertices)
    W = {g: np.zeros(n) for g in names}
    for v in mesh.data.vertices:
        for ge in v.groups:
            W[names[ge.group]][v.index] = ge.weight
    lab = {g: (g[-1] if g.split("_")[0] in ARM else "b") for g in names}
    co = np.array([tuple(v.co) for v in mesh.data.vertices])
    _, weld = np.unique(np.round(co / 1e-5).astype(np.int64), axis=0, return_inverse=True)
    weld = weld.ravel()
    mw = arm.matrix_world
    best = limb_side(arm, co @ np.array(mesh.matrix_world)[:3, :3].T + np.array(mesh.matrix_world)[:3, 3])
    # copies of a vertex along a UV seam: the majority decides
    for k, ch in enumerate("lrb"):
        frac = np.bincount(weld, weights=(best == ch).astype(float)) / np.bincount(weld)
        if k == 0:
            top, arg = frac.copy(), np.zeros_like(frac, dtype=int)
        else:
            arg[frac > top] = k
            top = np.maximum(top, frac)
    best = np.array(list("lrb"))[arg[weld]]
    changed = 0
    for sd in "lr":
        armpit = (mw @ arm.data.bones[f"upperarm_{sd}"].head_local).z - 0.12
        on_arm, on_body = best == sd, best == "b"
        for g in names:
            if lab[g] == "b":
                keep_hi = g in (f"clavicle_{sd}", "spine_03", "spine_02")
                cut = on_arm & (W[g] > 0) & (~keep_hi | (co[:, 2] < armpit - 0.06))
            elif lab[g] != sd:
                cut = on_arm & (W[g] > 0)
            else:
                cut = on_body & (W[g] > 0) & ((not g.startswith("upperarm_")) | (co[:, 2] < armpit))
            changed += int(cut.sum())
            W[g][cut] = 0
    tot = sum(W.values())
    orphan = tot < 1e-6
    for i in np.flatnonzero(orphan):  # nothing left: the nearest joint on its own side
        cands = [g for g in names if lab[g] == best[i]] or names
        g = min(cands, key=lambda k: np.linalg.norm(co[i] - np.array(mw @ arm.data.bones[k].head_local)))
        W[g][i] = 1.0
    tot = sum(W.values())
    for g in names:
        vg = mesh.vertex_groups[g]
        vg.remove(list(range(n)))
        w = W[g] / tot
        for i in np.flatnonzero(w > 1e-4):
            vg.add([int(i)], float(w[i]), "REPLACE")
    # the surface is fused where the arm rests on the hip: the triangles joining an arm vertex to a body vertex
    # below the armpit would stretch into that web however they are weighted, so they go (a small hidden gap)
    import bmesh
    armpit = min((mw @ arm.data.bones[f"upperarm_{sd}"].head_local).z for sd in "lr") - 0.18
    bm = bmesh.new()
    bm.from_mesh(mesh.data)
    bm.verts.ensure_lookup_table()
    bridge = [f for f in bm.faces if len({best[v.index] for v in f.verts}) > 1
              and min(co[v.index][2] for v in f.verts) < armpit]
    bmesh.ops.delete(bm, geom=bridge, context="FACES_ONLY")
    bm.to_mesh(mesh.data)
    bm.free()
    print(f"person: {int((best == 'l').sum())}/{int((best == 'r').sum())} arm vertices, {changed} arm/body weight "
          f"entries removed, {int(orphan.sum())} re-homed, {len(bridge)} arm-to-hip triangles cut")


def seg_dist(P,a,b):
    d=b-a; t=np.clip(((P-a)@d)/(d@d),0,1); return np.linalg.norm(P-(a+np.outer(t,d)),axis=1)
def tuck_flaps(arm, mesh, z=(0.5,0.98), inset=0.004, arm_clear=0.11):
    """Fold stray flaps that hang off her thighs (Rodin's leftover of the clutch we asked it to drop) flat onto her
    leg: a point is part of a flap when a ray from the thigh's centre out to it meets her leg surface first. Folding
    keeps the mesh closed (cutting left holes). Sleeves and hands near the hips are left alone. Re-skin afterwards."""
    mw=arm.matrix_world; me=mesh.data
    co=np.array([v.co[:] for v in me.vertices])
    bvh=BVHTree.FromObject(mesh, bpy.context.evaluated_depsgraph_get())
    near_arm=np.zeros(len(co),bool)
    for b in arm.data.bones:
        if b.name.split("_")[0] in ("upperarm","lowerarm","hand","thumb","index","middle","ring","pinky"):
            near_arm|=seg_dist(co,np.array(mw@b.head_local),np.array(mw@b.tail_local))<arm_clear
    axes={sd:(np.array(mw@arm.data.bones[f"thigh_{sd}"].head_local),np.array(mw@arm.data.bones[f"thigh_{sd}"].tail_local)) for sd in "lr"}
    cand=np.where((co[:,2]>z[0])&(co[:,2]<z[1])&(np.abs(co[:,0])>0.12)&~near_arm)[0]
    moved=[]
    def test(ids, margin):
      out=[]
      for i in ids:
        h,t=axes["l" if co[i,0]>0 else "r"]
        s=(co[i,2]-h[2])/(t[2]-h[2]); a=h+s*(t-h); a[2]=co[i,2]
        d=a-co[i]; L=np.linalg.norm(d)
        if L<1e-4: continue
        d/=L
        hit=bvh.ray_cast(Vector(a),Vector(-d),L)  # from the thigh's centre outwards: the first surface is her leg
        if hit[0] is not None and hit[3] < L-margin:
            out.append((i,np.array(hit[0])+d*inset))
      return out
    moved=test(cand, 0.012)
    nb=[[] for _ in co]
    for e in me.edges:
        a_,b_=e.vertices; nb[a_].append(b_); nb[b_].append(a_)
    ok=set(cand.tolist()); done={i for i,_ in moved}
    for _ in range(4):  # the flaps' edge rows: neighbours of folded points that are still outside her leg
        ring={j for i in done for j in nb[i] if j in ok and j not in done}
        more=test(sorted(ring), 0.003)
        if not more: break
        moved+=more; done|={i for i,_ in more}
    for i,p in moved: co[i]=p
    # the stubs where a flap joined her leg: clamp points past the leg's usual radius at their height and angle
    zone=np.zeros(len(co),bool); zone[cand]=True
    for sd,sg in (("l",1),("r",-1)):
        h,t=axes[sd]
        m=zone&(np.sign(co[:,0])==sg)&(co[:,2]>min(h[2],t[2]))&(co[:,2]<max(h[2],t[2]))
        idx=np.where(m)[0]
        sc=(co[idx,2]-h[2])/(t[2]-h[2]); A=h+sc[:,None]*(t-h); A[:,2]=co[idx,2]
        v=co[idx]-A; r=np.hypot(v[:,0],v[:,1]); ang=np.arctan2(v[:,1],v[:,0])
        zb=((co[idx,2]-co[idx,2].min())/0.03).astype(int); ab=((ang+np.pi)/(2*np.pi)*16).astype(int)%16
        key=zb*16+ab
        for k in np.unique(key):
            j=np.where(key==k)[0]
            if len(j)<4: continue
            lim=np.percentile(r[j],35)*1.06+0.003
            big=j[r[j]>lim]
            co[idx[big],:2]=A[big,:2]+v[big,:2]*(lim/r[big])[:,None]
            moved+=[(int(idx[b]),None) for b in big]
    me.vertices.foreach_set("co",co.ravel()); me.update()
    print(f"person: folded {len({i for i,_ in moved}):,} flap points onto the legs")
    return [i for i,_ in moved]


def texels(mesh, W, H, keep):
    """Rasterise the UV triangles kept by keep(centroid, normal): texel rows, cols, 3D positions and normals."""
    me = mesh.data
    me.calc_loop_triangles()
    uv = np.zeros(len(me.loops) * 2)
    me.uv_layers.active.data.foreach_get("uv", uv)
    uv = uv.reshape(-1, 2)
    co = np.zeros(len(me.vertices) * 3)
    me.vertices.foreach_get("co", co)
    M = np.array(mesh.matrix_world)
    co = co.reshape(-1, 3) @ M[:3, :3].T + M[:3, 3]
    lt = me.loop_triangles
    tv = np.zeros(len(lt) * 3, dtype=np.int64)
    tl = np.zeros(len(lt) * 3, dtype=np.int64)
    lt.foreach_get("vertices", tv)
    lt.foreach_get("loops", tl)
    tv, tl = tv.reshape(-1, 3), tl.reshape(-1, 3)
    P = co[tv]
    n = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
    n /= np.linalg.norm(n, axis=1, keepdims=True) + 1e-12
    sel = np.nonzero(keep(P.mean(1), n))[0]
    rows, cols, pos, nor = [], [], [], []
    for t in sel:
        q = uv[tl[t]] * (W, H)
        q[:, 1] = H - q[:, 1]
        c0, r0 = np.floor(q.min(0)).astype(int)
        c1, r1 = np.ceil(q.max(0)).astype(int)
        cc, rr_ = np.meshgrid(np.arange(c0, c1 + 1), np.arange(r0, r1 + 1))
        pts = np.stack([cc.ravel() + 0.5, rr_.ravel() + 0.5], 1)
        a, b, c = q
        d = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
        if abs(d) < 1e-12:
            continue
        w0 = ((b[1] - c[1]) * (pts[:, 0] - c[0]) + (c[0] - b[0]) * (pts[:, 1] - c[1])) / d
        w1 = ((c[1] - a[1]) * (pts[:, 0] - c[0]) + (a[0] - c[0]) * (pts[:, 1] - c[1])) / d
        w2 = 1 - w0 - w1
        ins = (w0 >= -0.02) & (w1 >= -0.02) & (w2 >= -0.02)
        if not ins.any():
            continue
        w = np.stack([w0, w1, w2], 1)[ins]
        rows.append(rr_.ravel()[ins])
        cols.append(cc.ravel()[ins])
        pos.append(w @ P[t])
        nor.append(np.repeat(n[t][None], ins.sum(), 0))
    rows, cols = np.concatenate(rows), np.concatenate(cols)
    ok = (rows >= 0) & (rows < H) & (cols >= 0) & (cols < W)
    return rows[ok], cols[ok], np.concatenate(pos)[ok], np.concatenate(nor)[ok]


def project(arm, mesh, img, photo, side, cx, top, k, box, clear=False, hem_below_pelvis=0.15, chest_half=0.22):
    """Paint the print inside box (x0, y0, x1, y1, photo pixels) of a product photo onto img (H, W, 3 float, 0-255).
    The photo is laid flat on the body: its collar row `top` on neck_01, column cx on the body centre line, k metres
    per pixel. Only what differs from the photo's own fabric (measured just around the box) is laid on, so the print
    sits on the model's own cloth. clear=True first paints out anything bright or coloured on the chest (a made-up
    print the generator invented)."""
    H, W = img.shape[:2]
    sign = -1.0 if side == "front" else 1.0
    head = lambda b: (arm.matrix_world @ arm.data.bones[b].head_local)  # noqa: E731
    collar, pelvis = head("neck_01").z, head("pelvis").z
    keep = lambda c, n: (n[:, 1] * sign > 0.3) & (c[:, 2] > pelvis - hem_below_pelvis) & (c[:, 2] < collar + 0.02) \
        & (np.abs(c[:, 0]) < 0.3)  # noqa: E731
    r, c, p, _ = texels(mesh, W, H, keep)
    if clear:
        px = img[r, c]
        lum = px.mean(1)
        fabric = np.median(px[lum < 60], 0) if (lum < 60).any() else np.array([30.0, 30.0, 30.0])
        sat = px.max(1) - px.min(1)
        chest = (p[:, 2] > pelvis + 0.02) & (p[:, 2] < collar - 0.06) & (np.abs(p[:, 0]) < chest_half)
        off = chest & ((lum > fabric.mean() + 25) | (sat > 30))
        img[r[off], c[off]] = fabric + (lum[off, None] - lum[off].mean()) * 0.05
    ph = np.asarray(Image.open(photo).convert("RGB")).astype(np.float32)
    x0, y0, x1, y1 = box
    ring = np.concatenate([ph[y0 - 6:y0 - 2, x0:x1], ph[y0:y1, x0 - 6:x0 - 2], ph[y0:y1, x1 + 2:x1 + 6]], None)
    shirt = np.median(ring.reshape(-1, 3), 0)  # the photo's fabric just around the print
    u = cx - sign * p[:, 0] / k
    v = top + (collar - p[:, 2]) / k
    inb = (u >= x0) & (u < x1) & (v >= y0) & (v < y1)
    src = ph[v[inb].astype(int), u[inb].astype(int)]
    a = np.clip((np.abs(src - shirt).max(1) - 14) / 26, 0, 1)[:, None]
    rr_, cc = r[inb], c[inb]
    img[rr_, cc] = img[rr_, cc] * (1 - a) + src * a
    return int((a > 0.5).sum())


def skin_alpha(rgb):
    """Skin mask (0-255) from colour, any skin tone: warm hue, some saturation, not too dark (alpha = skin for the
    M_SV_Person look: subsurface scattering there, cloth everywhere else)."""
    x = rgb / 255.0
    r, g, b = x[..., 0], x[..., 1], x[..., 2]
    mx, mn = x.max(-1), x.min(-1)
    sat = (mx - mn) / np.maximum(mx, 1e-3)
    m = (r > g) & (g >= b * 0.85) & (sat > 0.18) & (sat < 0.75) & (mx > 0.16) & (r - b > 0.06)
    return (m * 255).astype(np.uint8)


def save_rgba(img, alpha, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    rgba = np.dstack([np.clip(img, 0, 255).astype(np.uint8), alpha])
    Image.fromarray(rgba, "RGBA").save(path)
    return path


# ---------------------------------------------------------------- the band: prep once, build_band.py loads the result
KIT = Path(__file__).resolve().parents[2] / "content/band/kit"
# the club jersey photos (750 px): crest + THIRTY DARK ZERO FOOTBALL CLUB on the front, the TDZ badge and 85 on the back
KIT_PRINTS = (("front", "front.png", (262, 196, 498, 412)), ("back", "back.png", (288, 186, 462, 372)))
KIT_PHOTO = {"cx": 375.0, "top": 138.0, "k": 0.00128}
BAND = {  # role: (Rodin rigged FBX, its texture, height in metres)
    "DJ": ("dj", 1.80), "Keys": ("keys", 1.66), "Guitar": ("guitar", 1.82), "Drums": ("drums", 1.86),
    "Bass": ("bass", 1.70), "Lead": ("lead", 1.68),
}
PEOPLE_SRC = Path(__file__).resolve().parents[2] / "unreal/SourceArt/Band/Source/People"


MAX_TEX = 4096  # Gen-2.5-Max albedo comes at 6144; 4K stays sharp on stage and loads on Rob's Intel Mac


def save_texture(src, dst, img=None):
    """Write a texture (from a file, or an (H, W, 3) 0-255 array) no bigger than MAX_TEX."""
    im = Image.open(src).convert("RGB") if img is None else Image.fromarray(np.clip(img, 0, 255).astype(np.uint8))
    if max(im.size) > MAX_TEX:
        im = im.resize((MAX_TEX, MAX_TEX), Image.LANCZOS)
    im.save(dst)
    return dst


def person_material(name, albedo, normal=None, roughness=0.6):
    """A Principled material with the albedo and (when given) Hyper3D's normal map through a Normal Map node, which
    the FBX export embeds and Unreal's import wires to Normal (sv_band.person_look keeps it). Images are named after
    their files, so name them T_<Who>.png and T_<Who>_N.png."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    t = nt.nodes.new("ShaderNodeTexImage")
    t.image = bpy.data.images.load(str(albedo))
    nt.links.new(t.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = roughness
    if normal and Path(normal).exists():
        tn = nt.nodes.new("ShaderNodeTexImage")
        tn.image = bpy.data.images.load(str(normal))
        tn.image.colorspace_settings.name = "Non-Color"
        nm = nt.nodes.new("ShaderNodeNormalMap")
        nt.links.new(tn.outputs["Color"], nm.inputs["Color"])
        nt.links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])
    return m


def export_person(arm, mesh, path, embed=False):
    for o in bpy.context.view_layer.objects:
        o.select_set(o in (arm, mesh))
    bpy.ops.export_scene.fbx(filepath=str(path), use_selection=True, apply_unit_scale=True,
                             apply_scale_options="FBX_SCALE_ALL", object_types={"ARMATURE", "MESH"},
                             add_leaf_bones=False, bake_anim=False, path_mode="COPY" if embed else "STRIP",
                             embed_textures=embed, primary_bone_axis="Y", secondary_bone_axis="X",
                             # smoothing groups: without them Unreal warns on import, and a headless import
                             # (UnrealEditor-Cmd, place_performer.py) crashes opening the Message Log for the warning
                             mesh_smooth_type="FACE")


def prep_band(raw: Path, out: Path = PEOPLE_SRC, only=(), faces=60000):
    """raw: folder with <name>_rig.fbx and <name>_diffuse.png from Hyper3D. Writes <Role>.fbx (1 material
    M_Person_<Role>, re-skinned, real height) and T_<Role>.png (club prints on, alpha = skin) to out."""
    out.mkdir(parents=True, exist_ok=True)
    for role, (name, h) in BAND.items():
        if only and role not in only:
            continue
        arm, mesh = normalize(raw / f"{name}_rig.fbx", h, faces)
        img = np.asarray(Image.open(raw / f"{name}_diffuse.png").convert("RGB")).astype(np.float32)
        for side, photo, box in KIT_PRINTS:
            n = project(arm, mesh, img, KIT / photo, side, box=box, **KIT_PHOTO)
            print(f"person: {role} {side} club print on {n} texels")
        save_rgba(img, skin_alpha(img), out / f"T_{role}.png")
        m = bpy.data.materials.new(f"M_Person_{role}")
        mesh.data.materials.clear()
        mesh.data.materials.append(m)
        mesh.name = f"SK_Band_{role}"
        export_person(arm, mesh, out / f"{role}.fbx")
        print(f"person: {role} -> {out / (role + '.fbx')}")


# ---------------------------------------------------------------- Arizona Rae (Rob 2026-12-05: the lace look)
AZ_DIR = Path(__file__).resolve().parents[2] / "unreal/SourceArt/Characters/ArizonaRae"


def prep_arizona(raw: Path, height=1.76, faces=200000, moves=True, anims_from: Path | None = None):
    """Her Hyper3D model (black faux-fur off-shoulder top, sheer floral-lace catsuit over a black bodysuit, clear
    heels) -> SK_ArizonaRae_UE4.fbx with her texture embedded (place_performer imports it from the FBX), then every
    move in Anims/ carried onto her new skeleton (the old clips are on the same UE4 bone names: rotation retarget).
    anims_from: read the clips from this folder instead (e.g. the committed originals, if Anims/ was overwritten)."""
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "motion"))
    import retarget_rot as rr
    arm, mesh = normalize(raw / "arizona_rig.fbx", height, faces)
    tuck_flaps(arm, mesh)
    reweight(arm, mesh)
    tex, nrm = AZ_DIR / "T_ArizonaRae.png", AZ_DIR / "T_ArizonaRae_N.png"
    save_texture(raw / "arizona_diffuse.png", tex)
    if (raw / "arizona_normal.png").exists():
        save_texture(raw / "arizona_normal.png", nrm)
    m = person_material("M_ArizonaRae", tex, nrm)
    mesh.data.materials.clear()
    mesh.data.materials.append(m)
    mesh.name = "SK_ArizonaRae"
    import hyper_face as hf
    print(f"arizona: jaw {hf.add_jaw(arm, mesh)}")  # for lip sync (pipeline/show/lip_sync.py)
    sk = AZ_DIR / "SK_ArizonaRae_UE4.fbx"
    export_person(arm, mesh, sk, embed=True)
    print(f"arizona: {sk}")
    if not moves:
        return
    anims = sorted((anims_from or AZ_DIR / "Anims").glob("A_ArizonaRae_*.fbx"))
    for f in anims:  # read each old clip before its file is replaced by the new one
        bpy.ops.wm.read_factory_settings(use_empty=True)
        rig = rr.load_rig(sk)
        clip = rr.retarget(rig, f, in_place=False)  # the old clips are already in place where they should be
        rr.write_fbx(rig, clip, AZ_DIR / "Anims" / f.name, name=f.stem)
        print(f"arizona: {f.stem} {len(clip.quat)} frames")


def main():
    import argparse
    import sys
    ap = argparse.ArgumentParser()
    ap.add_argument("--prep", type=Path, required=True, help="folder of the Hyper3D downloads")
    ap.add_argument("--only", nargs="*", default=())
    ap.add_argument("--arizona", action="store_true", help="Arizona Rae instead of the band")
    ap.add_argument("--no-moves", action="store_true")
    ap.add_argument("--anims-from", type=Path, help="Arizona: read her clips from this folder")
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    a = ap.parse_args(argv)
    if a.arizona:
        prep_arizona(a.prep, moves=not a.no_moves, anims_from=a.anims_from)
    else:
        prep_band(a.prep, only=a.only)


if __name__ == "__main__":
    main()
