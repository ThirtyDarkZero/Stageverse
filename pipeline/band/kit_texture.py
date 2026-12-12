"""Dress a scanned person in the Thirty Dark Zero FC home kit by repainting their texture.

The scan's clothes stay as geometry; their colours become the club kit:
  - top (torso and arms): the authentic player jersey, black with the club crest, the THIRTY DARK ZERO / FOOTBALL
    CLUB wordmark and the white piping, projected from the store's front photo onto the chest and from the back
    photo (the 85) onto the back; sides and sleeves black with a white piping stripe along the top of the arm;
  - bottom (hips and legs): black track pants with a white stripe down the outside of each leg;
  - skin, hair, hands, face and shoes are kept as scanned.
The scan's own light and folds are kept: every repainted texel is the kit colour times how light or dark the scan
was there, so the fabric still creases where the scan creased.

Kit photos (Rob's label store, the TDZ Kit Authentic Player Jersey) live in content/band/kit/ (front.png, back.png).

outfit="golf" dresses them in the TDZ Golf Club polo set instead (content/band/kit/golf/): the black oversized polo
(the GOLF CLUB arch print on the chest, TIME TO GOLF on the back) with short sleeves (forearms become bare skin in the
person's own skin tone), and the black golf club joggers with the thigh patch and the back-pocket badge (Rob 2026-12-05: all black), each leg
mapped from the store photo along the leg so the print lands on the thigh.
"""
from __future__ import annotations

import colorsys  # noqa: F401  (kept for quick experiments)
from pathlib import Path

import numpy as np
from mathutils import Vector  # type: ignore
from PIL import Image

KIT = Path(__file__).resolve().parents[2] / "content/band/kit"
UPPER = ("spine_01", "spine_02", "spine_03", "clavicle", "upperarm", "lowerarm")
LOWER = ("pelvis", "thigh", "calf")
ARMS = ("upperarm", "lowerarm")
# photo frame (750 px product shots): shirt centre column, collar top row, metres per pixel (chest ~0.38 m)
PHOTO = {"cx": 375.0, "top": 138.0, "k": 0.00118}
# golf set photos (500 px): polo centre column, collar row, metres per pixel across (ky: down); pants waist and hem rows, and each
# leg's centre column at the crotch and at the hem (image-left leg is the wearer's right)
GOLF = {"polo": {"cx": 250.0, "top": 90.0, "k": 0.0022, "ky": 0.00184, "hem": 0.14, "front": "golf/polo_front.png", "back": "golf/polo_back.png"},
        "pants": {"cx": 250.0, "waist": 52.0, "crotch": 208.0, "hem": 446.0, "k": 0.00262,
                  "legs": {"r": (201.0, 168.0), "l": (299.0, 325.0)},
                  "front": "golf/pants_black_front.png", "back": "golf/pants_black_back.png"}}


def _cat(bone: str) -> str:
    base = bone.rsplit("_", 1)[0] if bone[-2:] in ("_l", "_r") else bone
    base = base.replace("_twist_01", "")
    if base in ARMS:
        return "arm"
    if base in UPPER:
        return "upper"
    if base in LOWER:
        return "lower"
    return "keep"


def _skin_mask(rgb):
    """Rough skin test on scan colours (any skin tone): warm hue, some saturation, not too dark."""
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    mx = np.maximum(np.maximum(r, g), b)
    mn = np.minimum(np.minimum(r, g), b)
    sat = (mx - mn) / np.maximum(mx, 1e-3)
    return (r > g) & (g >= b * 0.85) & (sat > 0.18) & (sat < 0.75) & (mx > 0.16) & (r - b > 0.06)


def _photo(name):
    im = np.asarray(Image.open(KIT / name).convert("RGB"), np.float32) / 255.0
    return im


def _sample(img, u, v):
    h, w = img.shape[:2]
    ui = np.clip(u.astype(int), 0, w - 1)
    vi = np.clip(v.astype(int), 0, h - 1)
    return img[vi, ui]


def make(arm, meshes, src_png, out_png, number="85", res=None, outfit="fc"):
    src = Image.open(src_png).convert("RGBA")
    S = np.asarray(src, np.float32) / 255.0
    H, W = S.shape[:2]
    out = S.copy()
    painted = np.zeros((H, W), bool)
    bare = np.zeros((H, W), bool)  # repainted as skin (the polo's short sleeves leave the forearms bare)
    golf = outfit == "golf"
    if golf:
        front, back = _photo(GOLF["polo"]["front"]), _photo(GOLF["polo"]["back"])
        pfront, pback = _photo(GOLF["pants"]["front"]), _photo(GOLF["pants"]["back"])
        sk = _skin_mask(S[..., :3])
        skin_tone = np.median(S[..., :3][sk], 0) if sk.any() else np.array([0.62, 0.45, 0.36], np.float32)
        polo_cloth = np.median(front[front.min(2) < 0.9], 0) * 0.55
        pants_cloth = np.median(pfront[pfront.min(2) < 0.9], 0) * 0.7
    else:
        front, back = _photo("front.png"), _photo("back.png")
    neck = arm.matrix_world @ arm.data.bones["neck_01"].head_local
    neck_z = neck.z + 0.02
    waist_z = (arm.matrix_world @ arm.data.bones["pelvis"].head_local).z + 0.1
    J = lambda b: np.array(tuple(arm.matrix_world @ arm.data.bones[b].head_local))  # noqa: E731
    limbs = {("arm", s): (J(f"upperarm_{s}"), J(f"hand_{s}")) for s in "lr"}
    limbs.update({("leg", s): (J(f"thigh_{s}"), J(f"foot_{s}")) for s in "lr"})

    def stripe(p, kind, width):
        """True where p lies on the limb's piping line: the top of the arm, the outside of the leg."""
        side = np.where(p[:, 0] > 0, 0, 1)
        out = np.zeros(len(p), bool)
        for k, s_ in enumerate("lr"):
            sel = side == k
            if not sel.any():
                continue
            a, b = limbs[(kind, s_)]
            ax = (b - a) / np.linalg.norm(b - a)
            r = p[sel] - a
            r = r - np.outer(r @ ax, ax)
            ref = np.array([0, 0, 1.0]) if kind == "arm" else np.array([1.0 if s_ == "l" else -1.0, 0, 0])
            ref = ref - ax * (ref @ ax)
            ref /= np.linalg.norm(ref)
            rn = np.linalg.norm(r, axis=1) + 1e-9
            ang = np.arccos(np.clip((r @ ref) / rn, -1, 1))
            out[sel] = ang * rn < width
        return out
    for ob in meshes:
        me = ob.data
        me.calc_loop_triangles()
        mw = ob.matrix_world
        Vw = np.array([tuple(mw @ v.co) for v in me.vertices])
        names = {g.index: g.name for g in ob.vertex_groups}
        dom = []
        for v in me.vertices:
            best = max(v.groups, key=lambda g: g.weight, default=None)
            dom.append(_cat(names.get(best.group, "")) if best else "keep")
        dom = np.array(dom)
        uvl = me.uv_layers.active.data
        tris = np.array([t.vertices[:] for t in me.loop_triangles])
        loops = np.array([t.loops[:] for t in me.loop_triangles])
        UV = np.array([tuple(uvl[i].uv) for i in range(len(uvl))])
        for ti in range(len(tris)):
            vs = tris[ti]
            cats = dom[vs]
            cat = max(set(cats), key=list(cats).count)
            if cat == "keep":
                continue
            P = Vw[vs]
            uv = UV[loops[ti]] * [W, H]
            uv[:, 1] = H - uv[:, 1]
            x0, y0 = np.floor(uv.min(0)).astype(int)
            x1, y1 = np.ceil(uv.max(0)).astype(int)
            x0, y0, x1, y1 = max(x0, 0), max(y0, 0), min(x1, W - 1), min(y1, H - 1)
            if x1 < x0 or y1 < y0:
                continue
            gx, gy = np.meshgrid(np.arange(x0, x1 + 1) + 0.5, np.arange(y0, y1 + 1) + 0.5)
            a, b, c = uv
            den = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
            if abs(den) < 1e-9:
                continue
            l0 = ((b[1] - c[1]) * (gx - c[0]) + (c[0] - b[0]) * (gy - c[1])) / den
            l1 = ((c[1] - a[1]) * (gx - c[0]) + (a[0] - c[0]) * (gy - c[1])) / den
            l2 = 1 - l0 - l1
            inside = (l0 >= -0.02) & (l1 >= -0.02) & (l2 >= -0.02)
            if not inside.any():
                continue
            pos = l0[..., None] * P[0] + l1[..., None] * P[1] + l2[..., None] * P[2]
            n = np.cross(P[1] - P[0], P[2] - P[0])
            n = n / (np.linalg.norm(n) + 1e-12)
            ys, xs = np.nonzero(inside)
            px, py = xs + x0, ys + y0
            col = S[py, px, :3]
            skin = _skin_mask(col)
            lum = col @ [0.3, 0.59, 0.11]
            shade = np.clip(lum / max(np.median(lum) if len(lum) else 0.3, 0.05), 0.55, 1.35)[:, None]
            p = pos[ys, xs]
            # top or bottom: arms are always top; the torso splits at the waist per texel (no zig-zag hem)
            hem = waist_z - (GOLF["polo"]["hem"] if golf else 0.0)  # the oversized polo hangs over the hips
            top = np.ones(len(p), bool) if cat == "arm" else (p[:, 2] > hem)
            new = np.empty((len(p), 3), np.float32)
            if golf:
                new, sleeve_skin = _golf(p, top, cat, n, shade, neck_z, waist_z, limbs, front, back, pfront, pback,
                                         polo_cloth, pants_cloth, skin_tone, arm)
                keep = skin[:, None]
                out[py, px, :3] = np.where(keep, col, new)
                painted[py[~skin], px[~skin]] = True
                bare[py[sleeve_skin & ~skin], px[sleeve_skin & ~skin]] = True
                continue
            if top.any():
                pt = p[top]
                kit = np.full((len(pt), 3), 0.03, np.float32)
                kit += 0.012 * (np.sin(pt[:, 0] * 2 * np.pi / 0.03) > 0.6)[:, None]  # subtle jacquard pin-stripe
                if cat == "arm":  # white piping along the top of the arm
                    kit[stripe(pt, "arm", 0.006)] = 0.85
                else:
                    u = PHOTO["cx"] + pt[:, 0] / PHOTO["k"]
                    v = PHOTO["top"] + (neck_z - pt[:, 2]) / PHOTO["k"]
                    ph = None
                    if n[1] < -0.25:  # front: the store photo of the jersey front
                        ph = _sample(front, u, v)
                    elif n[1] > 0.25:  # back: mirrored (seen from behind)
                        ph = _sample(back, PHOTO["cx"] - pt[:, 0] / PHOTO["k"], v)
                    if ph is not None:
                        bg = ph.min(1) > 0.93  # outside the shirt in the photo: plain black
                        bright = ph.mean(1) > 0.45  # crest, wordmark, piping stay white; the cloth goes deep black
                        ph = np.where(bright[:, None], ph, ph * 0.55)
                        kit = np.where(bg[:, None], kit, ph)
                new[top] = np.clip(kit * shade[top], 0, 1)
            if (~top).any():  # track pants
                pb = p[~top]
                kit = np.full((len(pb), 3), 0.025, np.float32)
                legs = pb[:, 2] < waist_z - 0.12
                kit[legs & stripe(pb, "leg", 0.011)] = 0.85
                new[~top] = np.clip(kit * shade[~top], 0, 1)
            keep = skin[:, None]
            out[py, px, :3] = np.where(keep, col, new)
            painted[py[~skin], px[~skin]] = True
    # alpha = skin (the Unreal material gives skin subsurface scattering and a softer sheen there)
    out[..., 3] = ((_skin_mask(S[..., :3]) & ~painted) | bare).astype(np.float32)
    img = Image.fromarray((np.clip(out, 0, 1) * 255).astype(np.uint8), "RGBA")
    if res:
        img = img.resize((res, res), Image.LANCZOS)
    img.save(out_png)
    print(f"KIT texture {Path(out_png).name}")
    return out_png


def _golf(p, top, cat, n, shade, neck_z, waist_z, limbs, front, back, pfront, pback, polo_cloth, pants_cloth,
          skin_tone, arm):
    """The TDZ Golf Club set on one triangle's texels: (colours, which texels became bare forearm skin)."""
    new = np.empty((len(p), 3), np.float32)
    bare = np.zeros(len(p), bool)
    G, Pn = GOLF["polo"], GOLF["pants"]

    def cloth_from(ph, base):
        bg = ph.min(1) > 0.93  # outside the garment in the photo: plain cloth
        return np.where(bg[:, None], base, ph)
    if top.any():
        pt = p[top]
        kit = np.tile(polo_cloth, (len(pt), 1)).astype(np.float32)
        if cat == "arm":
            # short oversized sleeves end a little above the elbow; below that the forearm is bare skin
            fore = np.zeros(len(pt), bool)
            for s_ in "lr":
                a_, h_ = limbs[("arm", s_)]
                el = np.array(tuple(arm.matrix_world @ arm.data.bones[f"lowerarm_{s_}"].head_local))
                ax = (h_ - a_) / np.linalg.norm(h_ - a_)
                cut = (el - a_) @ ax - 0.04
                sel = (pt[:, 0] > 0) == (s_ == "l")
                fore |= sel & ((pt - a_) @ ax > cut)
            kit[fore] = skin_tone
            bare[np.nonzero(top)[0][fore]] = True
        else:
            v = G["top"] + (neck_z - pt[:, 2]) / G["ky"]  # a little squashed so GOLF CLUB fits above the waist
            if n[1] < -0.25:
                kit = cloth_from(_sample(front, G["cx"] + pt[:, 0] / G["k"], v), kit)
            elif n[1] > 0.25:
                kit = cloth_from(_sample(back, G["cx"] - pt[:, 0] / G["k"], v), kit)
            kit = np.where((kit.mean(1) < 0.45)[:, None], kit * 0.55, kit)  # cloth deep black, prints stay bright
        new[top] = np.clip(kit * shade[top], 0, 1)
    if (~top).any():
        pb = p[~top]
        kit = np.tile(pants_cloth, (len(pb), 1)).astype(np.float32)
        if abs(n[1]) > 0.25:
            ph_img = pfront if n[1] < 0 else pback
            mirror = 1.0 if n[1] < 0 else -1.0
            u = np.empty(len(pb))
            v = np.empty(len(pb))
            hip = waist_z - 0.12
            for s_ in "lr":
                a_, f_ = limbs[("leg", s_)]
                sel = (pb[:, 0] > 0) == (s_ == "l")
                if not sel.any():
                    continue
                q = pb[sel]
                L = np.linalg.norm(f_ - a_)
                ax = (f_ - a_) / L
                t = np.clip(((q - a_) @ ax) / L, 0, 1.05)
                axis_x = a_[0] + t * (f_[0] - a_[0])
                c0, c1 = Pn["legs"][s_ if mirror > 0 else ("r" if s_ == "l" else "l")]
                row = Pn["crotch"] + t * (Pn["hem"] - Pn["crotch"])
                col = c0 + t * (c1 - c0) + mirror * (q[:, 0] - axis_x) / Pn["k"]
                above = q[:, 2] > hip  # hips and seat: straight projection about the centre
                col = np.where(above, Pn["cx"] + mirror * q[:, 0] / Pn["k"], col)
                row = np.where(above, Pn["waist"] + (waist_z + 0.05 - q[:, 2]) / Pn["k"], row)
                u[sel], v[sel] = col, row
            kit = cloth_from(_sample(ph_img, u, v), kit)
            kit = np.where((kit.mean(1) < 0.45)[:, None], kit * 0.7, kit)  # cloth deep black, the badges stay bright
        new[~top] = np.clip(kit * shade[~top], 0, 1)
    return new, bare
