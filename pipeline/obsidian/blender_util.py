"""Small Blender helpers shared by the Obsidian builders: triangle soup to object, export, preview materials."""
import math

import numpy as np


def to_object(name, soup, uv_scale=1.0, merge=0.0004):
    import bpy  # type: ignore
    V = np.asarray(soup.v, np.float32)
    n = len(soup.f)
    me = bpy.data.meshes.new(name)
    me.vertices.add(len(V))
    me.vertices.foreach_set("co", V.ravel())
    me.loops.add(n * 3)
    me.loops.foreach_set("vertex_index", np.asarray(soup.f, np.int32).ravel())
    me.polygons.add(n)
    me.polygons.foreach_set("loop_start", (np.arange(n) * 3).astype(np.int32))
    me.polygons.foreach_set("loop_total", np.full(n, 3, np.int32))
    names = sorted(set(soup.m), key=soup.m.index)
    idx = {m: i for i, m in enumerate(names)}
    me.polygons.foreach_set("material_index", np.array([idx[m] for m in soup.m], np.int32))
    uvs = getattr(soup, "uv", None)
    uv = me.uv_layers.new(name="UVMap")
    if uvs is not None and len(uvs) == len(V):
        uv.data.foreach_set("uv", np.asarray(uvs, np.float32).ravel())
    else:  # world box projection, 1 UV = uv_scale m
        F = np.asarray(soup.f)
        co = V[F.ravel()]
        nrm = np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]])
        ax = np.repeat(np.argmax(np.abs(nrm), 1), 3)
        u = np.where(ax == 0, co[:, 1], co[:, 0]) / uv_scale
        v = np.where(ax == 2, co[:, 1], co[:, 2]) / uv_scale
        uv.data.foreach_set("uv", np.c_[u, v].astype(np.float32).ravel())
    me.update(calc_edges=True)
    me.validate()
    for m in names:
        me.materials.append(bpy.data.materials.get(m) or bpy.data.materials.new(m))
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    if merge:
        activate(ob)
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.select_all(action="SELECT")
        bpy.ops.mesh.remove_doubles(threshold=merge)
        bpy.ops.object.mode_set(mode="OBJECT")
    return ob


def activate(ob):
    import bpy  # type: ignore
    for o in bpy.context.scene.objects:
        o.select_set(o == ob)
    bpy.context.view_layer.objects.active = ob


def smooth(ob, angle_deg=35.0):
    import bpy  # type: ignore
    activate(ob)
    bpy.ops.object.shade_smooth_by_angle(angle=math.radians(angle_deg))


def export(ob, path):
    import bpy  # type: ignore
    activate(ob)
    bpy.ops.export_scene.fbx(filepath=str(path), use_selection=True, apply_unit_scale=True, axis_forward="-Y",
                             axis_up="Z", mesh_smooth_type="FACE", add_leaf_bones=False, embed_textures=False,
                             use_mesh_modifiers=True)


def tris(ob):
    ob.data.calc_loop_triangles()
    return len(ob.data.loop_triangles)


def look(materials):
    """Preview (Cycles) looks per material name prefix: {prefix: dict(color, rough, metal, emit, alpha, image)}."""
    import bpy  # type: ignore
    imgs = {}
    for mat in bpy.data.materials:
        key = max((k for k in materials if mat.name.startswith(k)), key=len, default=None)
        if not key:
            continue
        spec = materials[key]
        mat.use_nodes = True
        nt = mat.node_tree
        b = nt.nodes.get("Principled BSDF")
        if b is None:
            continue
        col = spec.get("color", (0.5, 0.5, 0.5))
        b.inputs["Base Color"].default_value = (*col, 1)
        b.inputs["Roughness"].default_value = spec.get("rough", 0.5)
        b.inputs["Metallic"].default_value = spec.get("metal", 0.0)
        if "spec" in spec:
            b.inputs["Specular IOR Level"].default_value = spec["spec"]
        if "coat" in spec:
            b.inputs["Coat Weight"].default_value = spec["coat"]
        if "emit" in spec:
            b.inputs["Emission Color"].default_value = (*spec.get("emit_color", col), 1)
            b.inputs["Emission Strength"].default_value = spec["emit"]
        if "alpha" in spec:
            b.inputs["Alpha"].default_value = spec["alpha"]
        if "transmission" in spec:
            b.inputs["Transmission Weight"].default_value = spec["transmission"]
        if "image" in spec:
            path = spec["image"]
            img = imgs.get(path) or bpy.data.images.load(str(path))
            imgs[path] = img
            t = nt.nodes.new("ShaderNodeTexImage")
            t.image = img
            nt.links.new(t.outputs["Color"], b.inputs["Base Color"])
            if spec.get("emit_image"):
                nt.links.new(t.outputs["Color"], b.inputs["Emission Color"])
            if spec.get("alpha_image"):
                nt.links.new(t.outputs["Alpha"], b.inputs["Alpha"])


def camera(name, eye, target, lens=35):
    import bpy  # type: ignore
    import mathutils  # type: ignore
    cam = bpy.data.objects.new(name, bpy.data.cameras.new(name))
    bpy.context.scene.collection.objects.link(cam)
    cam.location = eye
    d = mathutils.Vector(target) - mathutils.Vector(eye)
    cam.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
    cam.data.lens = lens
    return cam


def light(kind, name, loc, energy, size=1.0, color=(1, 1, 1), rot=None, spot=None):
    import bpy  # type: ignore
    L = bpy.data.objects.new(name, bpy.data.lights.new(name, kind))
    L.data.energy = energy
    L.data.color = color
    if kind == "AREA":
        L.data.size = size
    if kind == "SPOT" and spot:
        L.data.spot_size = math.radians(spot)
        L.data.spot_blend = 0.4
    L.location = loc
    L.visible_camera = False
    if rot:
        L.rotation_euler = rot
    bpy.context.scene.collection.objects.link(L)
    return L
