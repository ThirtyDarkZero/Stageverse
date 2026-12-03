"""Render a preview of a routine from a choreo plan (Blender, Cycles CPU): Arizona Rae with the dancers behind her,
the moves blended and timed exactly as build_show.py plays them (phrase rate, start offset, crossfades).

    python pipeline/motion/preview_routine.py --plan content/choreo/arizona_rae/digital_halo.json --section 2 \
        --rig SK_ArizonaRae_UE4.fbx --cache <npz dir from build_moves.py --cache> \
        --dancer-rig rp_sophia_rigged_003_ue4.fbx --dancer-cache <npz dir> --people a.fbx b.fbx ... \
        --textures <dir of *_dif.png> --out frames/ [--seconds 20] [--fps 24] [--res 960 540]
Then ffmpeg the frames with the song (the script prints the command).
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import bpy  # type: ignore
import numpy as np
from mathutils import Quaternion, Vector  # type: ignore

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import retarget_rot as rr  # noqa: E402

BLEND_MS = 280


class Track:
    """One performer's phrases -> pose at any show time (ms)."""

    def __init__(self, phrases, cache: Path, prefix_from="A_ArizonaRae_", prefix_to="A_ArizonaRae_", lag_ms=0.0):
        self.ph = []
        self.clips = {}
        for p in phrases:
            name = p["clip"].replace(prefix_from, prefix_to)
            if name not in self.clips:
                self.clips[name] = rr.load_npz(cache / f"{name}.npz")
            self.ph.append((p["startMs"], p["endMs"], name, p.get("rate", 1.0), p.get("offsetS", 0.0) - lag_ms * p.get("rate", 1.0) / 1000.0))

    def _sample(self, name, ct):
        c = self.clips[name]
        F = len(c.quat)
        x = (ct * c.fps) % (F - 1)
        i = int(x)
        f = x - i
        q0, q1 = c.quat[i], c.quat[min(i + 1, F - 1)]
        dots = np.sum(q0 * q1, axis=1, keepdims=True)
        q1 = np.where(dots < 0, -q1, q1)
        q = q0 * (1 - f) + q1 * f
        q /= np.linalg.norm(q, axis=1, keepdims=True)
        return q, c.loc[i] * (1 - f) + c.loc[min(i + 1, F - 1)] * f

    def pose(self, t):
        cur = next((p for p in self.ph if p[0] <= t < p[1]), self.ph[-1] if t >= self.ph[-1][1] else self.ph[0])
        s0, s1, name, rate, off = cur
        q, loc = self._sample(name, off + (t - s0) / 1000.0 * rate)
        k = self.ph.index(cur)
        if k + 1 < len(self.ph):  # crossfade into the next phrase over its first BLEND_MS (started early)
            n0, _, nname, nrate, noff = self.ph[k + 1]
            if nname != name and n0 - BLEND_MS <= t < n0:
                w = (t - (n0 - BLEND_MS)) / BLEND_MS
                w = w * w * (3 - 2 * w)
                q2, loc2 = self._sample(nname, noff + (t - n0) / 1000.0 * nrate)
                q2 = np.where(np.sum(q * q2, axis=1, keepdims=True) < 0, -q2, q2)
                q = q * (1 - w) + q2 * w
                q /= np.linalg.norm(q, axis=1, keepdims=True)
                loc = loc * (1 - w) + loc2 * w
        return q, loc


def place(rig, track, t, names):
    for i, n in enumerate(names):
        pb = rig.arm.pose.bones[n]
        pb.rotation_mode = "QUATERNION"
    q, loc = track.pose(t)
    for i, n in enumerate(names):
        pb = rig.arm.pose.bones[n]
        pb.rotation_quaternion = Quaternion(q[i])
        if n == "pelvis":
            pb.location = Vector(loc)


def material_fix(objs, textures: Path | None):
    """Scanned people FBX point at textures that are not here: give each mesh its *_dif.png."""
    if not textures:
        return
    for o in objs:
        if o.type != "MESH":
            continue
        stem = o.name.split(".")[0]
        png = next(iter(textures.glob(f"{stem.replace('_ue4', '')}*_dif.png")), None) or \
            next(iter(textures.glob(f"{'_'.join(stem.split('_')[:4])}*_dif.png")), None)
        if not png:
            continue
        mat = bpy.data.materials.new(stem)
        mat.use_nodes = True
        nt = mat.node_tree
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = bpy.data.images.load(str(png))
        bsdf = nt.nodes["Principled BSDF"]
        nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
        bsdf.inputs["Roughness"].default_value = 0.6
        o.data.materials.clear()
        o.data.materials.append(mat)


def main() -> None:
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", required=True, type=Path)
    ap.add_argument("--section", type=int, required=True)
    ap.add_argument("--rig", required=True, type=Path)
    ap.add_argument("--cache", required=True, type=Path)
    ap.add_argument("--dancer-rig", type=Path)
    ap.add_argument("--dancer-cache", type=Path)
    ap.add_argument("--people", type=Path, nargs="*", default=[])
    ap.add_argument("--textures", type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--seconds", type=float, default=20.0)
    ap.add_argument("--fps", type=int, default=24)
    ap.add_argument("--res", type=int, nargs=2, default=[960, 540])
    ap.add_argument("--samples", type=int, default=12)
    a = ap.parse_args(argv)
    plan = json.loads(a.plan.read_text())
    sec = plan["sections"][a.section]
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scn = bpy.context.scene

    her = rr.load_rig(a.rig)
    her_track = Track(sec["performer"]["routine"], a.cache)
    actors = [(her, her_track)]
    d = sec.get("dancers") or {}
    spots = [(-1.4, 1.6), (1.4, 1.6), (-2.8, 3.0), (2.8, 3.0)]
    if a.people and d.get("routine"):
        canon = d.get("formation") == "canon"
        beat = 60000.0 / plan["bpm"]
        for k, fbx in enumerate(a.people[:len(spots)]):
            before = set(bpy.data.objects)
            r = rr.load_rig(fbx)
            material_fix([o for o in bpy.data.objects if o not in before], a.textures)
            mw = r.arm.matrix_world.copy()
            mw.translation = Vector((spots[k][0], spots[k][1], 0))
            r.arm.matrix_world = mw
            actors.append((r, Track(d["routine"], a.dancer_cache, "A_ArizonaRae_", "A_Dancer_", k * beat if canon else 0.0)))

    # stage: dark gloss deck, LED-ish back wall, warm key, coloured rims, haze-free
    bpy.ops.mesh.primitive_plane_add(size=30, location=(0, 4, 0))
    deck = bpy.context.object
    m = bpy.data.materials.new("deck")
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (0.02, 0.02, 0.025, 1)
    b.inputs["Roughness"].default_value = 0.25
    deck.data.materials.append(m)
    bpy.ops.mesh.primitive_plane_add(size=1, location=(0, 8, 4), rotation=(math.radians(90), 0, 0))
    wall = bpy.context.object
    wall.scale = (18, 8, 1)
    m = bpy.data.materials.new("led")
    m.use_nodes = True
    nt = m.node_tree
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = (0.35, 0.05, 0.6, 1)
    em.inputs["Strength"].default_value = 0.25
    nt.links.new(em.outputs[0], nt.nodes["Material Output"].inputs[0])
    wall.data.materials.append(m)
    def light(kind, loc, rot, energy, color, size=None):
        L = bpy.data.lights.new(kind, kind)
        L.energy, L.color = energy, color
        if kind == "SPOT":
            L.spot_size = math.radians(size or 35)
            L.spot_blend = 0.4
        o = bpy.data.objects.new(kind, L)
        o.location, o.rotation_euler = loc, [math.radians(x) for x in rot]
        scn.collection.objects.link(o)
    light("SPOT", (0, -9, 7), (55, 0, 0), 9000, (1, 0.93, 0.85), 30)     # front key (follow spot)
    light("SPOT", (-6, 6, 6), (-50, 0, -135), 6000, (0.4, 0.3, 1.0), 45)  # rims
    light("SPOT", (6, 6, 6), (-50, 0, 135), 6000, (1.0, 0.25, 0.6), 45)
    light("AREA", (0, -4, 6), (30, 0, 0), 600, (1, 1, 1))
    w = bpy.data.worlds.new("w")
    w.use_nodes = True
    w.node_tree.nodes["Background"].inputs[1].default_value = 0.005
    scn.world = w
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    scn.collection.objects.link(cam)
    cam.location = (0.0, -7.5, 1.6)
    cam.rotation_euler = (math.radians(87), 0, 0)
    cam.data.lens = 35
    scn.camera = cam
    scn.render.engine = "CYCLES"
    scn.cycles.device = "CPU"
    scn.cycles.samples = a.samples
    scn.cycles.use_denoising = True
    try:
        scn.cycles.denoiser = "OPENIMAGEDENOISE"
    except Exception:
        pass
    scn.render.resolution_x, scn.render.resolution_y = a.res
    scn.render.fps = a.fps
    scn.view_settings.view_transform = "AgX"

    a.out.mkdir(parents=True, exist_ok=True)
    t0 = sec["startMs"]
    n = int(min(a.seconds, (sec["endMs"] - t0) / 1000.0) * a.fps)
    for f in range(n):
        t = t0 + f * 1000.0 / a.fps
        for rig, tr in actors:
            place(rig, tr, t, rig.names)
        bpy.context.view_layer.update()
        scn.render.filepath = str(a.out / f"f_{f:05d}.png")
        bpy.ops.render.render(write_still=True)
        if f % 24 == 0:
            print(f"FRAME {f}/{n}", flush=True)
    print(f"DONE {n} frames from {t0 / 1000:.2f} s; ffmpeg -framerate {a.fps} -i {a.out}/f_%05d.png "
          f"-ss {t0 / 1000:.3f} -i <song.wav> -t {n / a.fps:.2f} -c:v libx264 -pix_fmt yuv420p -c:a aac -shortest out.mp4")


if __name__ == "__main__":
    main()
