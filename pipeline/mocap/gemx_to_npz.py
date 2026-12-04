"""GEM-X motion-video output (.pt) -> plain skeleton animation (.npz) that Blender can read.

Runs in the GEM-X venv (torch + py-soma-x). Poses SOMA with the world-grounded parameters and saves, per frame,
every public SOMA joint's world transform, plus the rest (T-pose) transforms, joint names and parents.

    python pipeline/mocap/gemx_to_npz.py motion.pt --soma-assets <SOMA-X v0.3.3 dir> --out motion.npz [--incam]
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import torch
from gem.common.soma import SomaFixedGs1BodyAdapter, SomaRuntimeConfig


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("pt", type=Path)
    ap.add_argument("--soma-assets", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--incam", action="store_true", help="camera-space instead of world-grounded")
    a = ap.parse_args()
    d = torch.load(a.pt, weights_only=False, map_location="cpu")
    p = d["pred_soma_params_incam" if a.incam else "pred_soma_params_global"]
    model = SomaFixedGs1BodyAdapter(SomaRuntimeConfig(data_root=a.soma_assets, device="cpu", lod="xlo",
                                                      apply_correctives=False, enable_procedural_transforms=True))
    rt = model.runtime
    names = list(rt.public_joint_names)
    parents = rt.output_joint_parent_ids.cpu().numpy().tolist()
    T = p["global_orient"].shape[1]
    ident = p["identity_coeffs"][0].mean(0)   # one body shape for the whole clip
    scale = p["scale_params"][0].mean(0)

    def run(go, bp, tr):
        n = go.shape[0]
        with torch.inference_mode():
            out = model(global_orient=go, body_pose=bp, identity_coeffs=ident.expand(n, -1),
                        scale_params=scale.expand(n, -1), transl=tr, pose2rot=True, repose_to_bind_pose=True)
        return out["transforms"].numpy(), out["joints"].numpy()

    frames, joints = [], []
    for s in range(0, T, 32):
        e = min(T, s + 32)
        tf, jn = run(p["global_orient"][0, s:e], p["body_pose"][0, s:e], p["transl"][0, s:e])
        frames.append(tf)
        joints.append(jn)
    rest, rest_j = run(torch.zeros(1, 3), torch.zeros(1, 228), torch.zeros(1, 3))
    fps = float(d.get("sampling_fps", 30.0))
    np.savez_compressed(a.out, names=np.array(names), parents=np.array(parents), fps=fps,
                        world=np.concatenate(frames), joints=np.concatenate(joints), rest=rest[0], rest_joints=rest_j[0])
    print(f"{T} frames at {fps} fps, {len(names)} joints -> {a.out}")


if __name__ == "__main__":
    main()
