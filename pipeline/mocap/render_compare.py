"""Render a captured move on a rig (Cycles CPU) for a side-by-side check against the source video.

    <blender python> pipeline/mocap/render_compare.py --rig SK_ArizonaRae_UE4.fbx --clip A_ArizonaRae_X.npz --out frames/
Then (the script prints it): ffmpeg the source clip next to the frames.
"""
from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

import bpy  # type: ignore

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "motion"))
import retarget_rot as rr  # noqa: E402


def main() -> None:
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    ap = argparse.ArgumentParser()
    ap.add_argument("--rig", required=True, type=Path)
    ap.add_argument("--clip", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--res", type=int, nargs=2, default=[480, 640])
    ap.add_argument("--samples", type=int, default=8)
    ap.add_argument("--frames", type=int, help="only the first N frames")
    a = ap.parse_args(argv)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    rig = rr.load_rig(a.rig)
    clip = rr.load_npz(a.clip)
    rr.apply_clip(rig, clip, "cmp")
    scn = bpy.context.scene
    scn.render.engine = "CYCLES"
    scn.cycles.device = "CPU"
    scn.cycles.samples = a.samples
    scn.cycles.use_denoising = True
    scn.render.resolution_x, scn.render.resolution_y = a.res
    scn.view_settings.view_transform = "AgX"
    w = bpy.data.worlds.new("w")
    w.use_nodes = True
    w.node_tree.nodes["Background"].inputs[0].default_value = (0.12, 0.12, 0.13, 1)
    scn.world = w
    bpy.ops.mesh.primitive_plane_add(size=20)
    for rot, e in (((50, 0, -30), 3.0), ((70, 0, 150), 1.2)):
        s = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
        s.data.energy = e
        s.rotation_euler = [math.radians(x) for x in rot]
        scn.collection.objects.link(s)
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    scn.collection.objects.link(cam)
    cam.location = (0, -5.2, 1.0)
    cam.rotation_euler = (math.radians(88), 0, 0)
    cam.data.lens = 55
    scn.camera = cam
    a.out.mkdir(parents=True, exist_ok=True)
    F = min(len(clip.quat), a.frames or len(clip.quat))
    for f in range(1, F + 1):
        scn.frame_set(f)
        scn.render.filepath = str(a.out / f"f_{f:05d}.png")
        bpy.ops.render.render(write_still=True)
        if f % 30 == 0:
            print(f"FRAME {f}/{F}", flush=True)
    print(f"DONE; ffmpeg -i <source clip> -framerate {clip.fps:g} -i {a.out}/f_%05d.png -filter_complex "
          f"\"[0:v]scale=-1:{a.res[1]},fps={clip.fps:g}[a];[a][1:v]hstack\" -c:v libx264 -pix_fmt yuv420p cmp.mp4")


if __name__ == "__main__":
    main()
