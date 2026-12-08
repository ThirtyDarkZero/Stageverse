"""Pack Stadium_Main and the show production into one FBX for Twinmotion (look development outside the game).

Twinmotion is a drag-and-drop renderer with a library of scanned materials. It cannot run the show, so it is used to
choose finishes by eye: every surface in the file carries one material per finish, named as the game names it
(the shell finishes of unreal/SourceArt/Look/look.json, the production slots of build_floor_assets.SLOTS), so a
material dropped on one wall changes every surface of that finish, and the picks map straight back to the game.

What goes in: the stadium shell (every part but the purchased seats and the pitch markings), the pitch as the
concrete-look show floor, every bowl seat as the far-distance seat (12 triangles), the stage steel, PA, decks, front
of house, camera riser, floor chairs, barricade, and the LED ribbons, sky board and their frames. No crowd, no
lights, no performer: those live in Unreal.

All surfaces get box-projected UVs at 1 UV unit = 1 m, so a tiling material keeps its real size on every wall.
Kit frame throughout: metres, field centre at the origin, stage at -x, z up.

    bpyenv/bin/python -I pipeline/venues/twinmotion_pack.py [--out <file.fbx>] [--no-chairs] [--no-seats] [--dressed]
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[2]
VENUE = REPO / "unreal/SourceArt/Venues/Stadium_Main"
PROD = REPO / "unreal/SourceArt/Production/stadium_horizon"
sys.path.insert(0, str(REPO / "pipeline/production"))

SKIP_PARTS = {"Seats", "FieldMarkings"}                   # seats are placed from seats.json; no pitch lines or goalposts
# shell parts the look table does not cover: (part) -> finish, colour, roughness, metallic, alpha
OTHER = {
    "Field": ("ShowFloor", (0.33, 0.33, 0.32), 0.82, 0.0, 1.0),
    "FieldSurround": ("ShowFloor", (0.33, 0.33, 0.32), 0.82, 0.0, 1.0),
    "CanopyGlass": ("RoofGlass", (0.72, 0.78, 0.82), 0.12, 0.0, 0.35),
    "Glass2": ("Glass", (0.55, 0.65, 0.70), 0.06, 0.0, 0.30),
    "InteriorGlass": ("Glass", (0.55, 0.65, 0.70), 0.06, 0.0, 0.30),
    "Ground": ("Ground", (0.22, 0.22, 0.22), 0.9, 0.0, 1.0),
    "Landscape": ("Landscape", (0.10, 0.16, 0.07), 0.95, 0.0, 1.0),
    "LandscapeFeatures": ("Paving", (0.52, 0.51, 0.49), 0.8, 0.0, 1.0),
}
# production slots: colour, roughness, metallic (the flat values the game starts from)
SURF = {
    "ChairPlastic": ((0.80, 0.80, 0.78), 0.45, 0.0), "Steel": ((0.30, 0.30, 0.32), 0.38, 1.0), "Aluminium": ((0.78, 0.79, 0.80), 0.32, 1.0),
    "DeckBlack": ((0.015, 0.015, 0.015), 0.70, 0.0), "TentFabric": ((0.012, 0.012, 0.013), 0.90, 0.0), "Drape": ((0.006, 0.006, 0.006), 0.97, 0.0),
    "Console": ((0.035, 0.035, 0.04), 0.45, 0.2), "Glass": ((0.55, 0.65, 0.70), 0.06, 0.0), "SteelBlack": ((0.020, 0.020, 0.022), 0.45, 0.6),
    "Ballast": ((0.35, 0.35, 0.34), 0.85, 0.0), "Chain": ((0.30, 0.30, 0.30), 0.40, 1.0), "Motor": ((0.030, 0.030, 0.035), 0.50, 0.3),
    "PABox": ((0.012, 0.012, 0.012), 0.75, 0.0), "PAGrille": ((0.030, 0.030, 0.032), 0.40, 0.7), "Skirt": ((0.008, 0.008, 0.008), 0.95, 0.0),
    "Tape": ((0.85, 0.85, 0.82), 0.60, 0.0), "CableRamp": ((0.55, 0.42, 0.02), 0.60, 0.0), "Fixture": ((0.020, 0.020, 0.022), 0.45, 0.3),
    "SeatPlastic": ((0.035, 0.05, 0.075), 0.42, 0.0), "SeatFrame": ((0.05, 0.05, 0.055), 0.5, 0.6),
    "Screen": ((0.02, 0.05, 0.09), 0.2, 0.0), "LedFace": ((0.01, 0.012, 0.016), 0.25, 0.0),
    "WorkLight": ((0.25, 0.45, 1.0), 0.4, 0.0), "EdgeLight": ((1.0, 0.62, 0.30), 0.4, 0.0),
    "BrandBanner": ((0.03, 0.03, 0.03), 0.85, 0.0), "BrandScrim": ((0.03, 0.03, 0.03), 0.85, 0.0),
}


def plain(name):
    return re.sub(r"[^a-z0-9]", "", str(name).lower())


STYLED = set()


def finish(bpy, name, color, rough, metal, alpha=1.0):
    """The one material of a finish. Styled once, also when an import or a builder made the name first."""
    m = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    if name not in STYLED:
        STYLED.add(name)
        m.use_nodes = True
        bs = m.node_tree.nodes["Principled BSDF"]
        bs.inputs["Base Color"].default_value = (*color, 1.0)
        bs.inputs["Roughness"].default_value = rough
        bs.inputs["Metallic"].default_value = metal
        bs.inputs["Alpha"].default_value = alpha
        m.diffuse_color = (*color, alpha)
    return m


def box_uv(me):
    """World-aligned box UVs, 1 UV unit = 1 m (the mesh is already in kit metres)."""
    n = len(me.loops)
    vi = np.empty(n, np.int32)
    me.loops.foreach_get("vertex_index", vi)
    co = np.empty(len(me.vertices) * 3, np.float32)
    me.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)[vi]
    nrm = np.empty(len(me.polygons) * 3, np.float32)
    me.polygons.foreach_get("normal", nrm)
    tot = np.empty(len(me.polygons), np.int32)
    me.polygons.foreach_get("loop_total", tot)
    ax = np.repeat(np.argmax(np.abs(nrm.reshape(-1, 3)), 1), tot)
    u = np.where(ax == 0, co[:, 1], co[:, 0])
    v = np.where(ax == 2, co[:, 1], co[:, 2])
    while me.uv_layers:
        me.uv_layers.remove(me.uv_layers[0])
    layer = me.uv_layers.new(name="UVMap")
    layer.data.foreach_set("uv", np.c_[u, v].astype(np.float32).ravel())


def shell(bpy, table):
    """The stadium model's parts, each surface on the finish the game gives it."""
    rows = {(r["part"], plain(r["slot"])): r for r in table.get("shell", [])}
    out, missed = [], []
    for f in sorted(VENUE.glob("SM_Stadium_Main_*.fbx")):
        part = f.stem[len("SM_Stadium_Main_"):]
        if part in SKIP_PARTS:
            continue
        before = set(bpy.data.objects)
        bpy.ops.import_scene.fbx(filepath=str(f))
        for ob in set(bpy.data.objects) - before:
            if ob.type != "MESH":
                bpy.data.objects.remove(ob)
                continue
            me = ob.data
            me.transform(ob.matrix_world)                    # bake the import rotation: vertices in kit metres
            ob.matrix_world.identity()
            me.update()
            for i, slot in enumerate(ob.material_slots):
                old = slot.material
                key = plain(re.sub(r"\.\d{3}$", "", old.name)) if (part, plain(old.name)) not in rows else plain(old.name)
                r = rows.get((part, plain(old.name))) or rows.get((part, key))
                if r:
                    slot.material = finish(bpy, r["name"], r["color"], r["roughness"], r["metallic"])
                elif part in OTHER:
                    slot.material = finish(bpy, *OTHER[part])
                else:
                    missed.append(f"{part}: {old.name}")
                    slot.material = finish(bpy, f"Shell_{part}", (0.4, 0.4, 0.4), 0.7, 0.0)
                if old and old.users == 0:
                    bpy.data.materials.remove(old)
            if part in ("Field", "FieldSurround"):
                pass
            box_uv(me)
            ob.name = me.name = f"Shell_{part}"
            out.append(ob)
    if missed:
        print("shell surfaces without a finish in look.json:", ", ".join(sorted(set(missed))))
    return out


def seats(bpy, tread_m):
    """Every bowl seat as the far-distance seat mesh, in one object (seats.json is in Unreal space: cm, y flipped)."""
    before = set(bpy.data.objects)
    bpy.ops.import_scene.fbx(filepath=str(PROD / "SM_Prod_StadiumSeat_LOD2.fbx"))
    src = next(o for o in set(bpy.data.objects) - before if o.type == "MESH")
    sm = src.data
    sm.transform(src.matrix_world)
    V = np.empty(len(sm.vertices) * 3, np.float32)
    sm.vertices.foreach_get("co", V)
    V = V.reshape(-1, 3)
    F = np.array([list(p.vertices) for p in sm.polygons], np.int32)
    assert F.shape[1] == 3, "seat LOD2 is expected to be triangles"
    data = json.loads((VENUE / "seats.json").read_text())
    rows = np.array([s[:4] for sec in data["sections"] for s in sec["seats"]], np.float64)
    pos = np.c_[rows[:, 0] / 100.0, -rows[:, 1] / 100.0, rows[:, 2] / 100.0 - tread_m]
    yaw = -np.radians(rows[:, 3])
    c, s = np.cos(yaw)[:, None], np.sin(yaw)[:, None]
    x = V[None, :, 0] * c - V[None, :, 1] * s + pos[:, 0:1]
    y = V[None, :, 0] * s + V[None, :, 1] * c + pos[:, 1:2]
    z = V[None, :, 2] + pos[:, 2:3]
    allv = np.stack([x, y, z], -1).reshape(-1, 3).astype(np.float32)
    allf = (F[None] + (np.arange(len(pos), dtype=np.int64) * len(V))[:, None, None]).reshape(-1, 3).astype(np.int32)
    bpy.data.objects.remove(src)
    me = bpy.data.meshes.new("Bowl_Seats")
    me.vertices.add(len(allv))
    me.vertices.foreach_set("co", allv.ravel())
    me.loops.add(len(allf) * 3)
    me.loops.foreach_set("vertex_index", allf.ravel())
    me.polygons.add(len(allf))
    me.polygons.foreach_set("loop_start", (np.arange(len(allf)) * 3).astype(np.int32))
    me.polygons.foreach_set("loop_total", np.full(len(allf), 3, np.int32))
    me.update(calc_edges=True)
    me.materials.append(finish(bpy, "SeatPlastic", *SURF["SeatPlastic"]))
    box_uv(me)
    ob = bpy.data.objects.new("Bowl_Seats", me)
    bpy.context.scene.collection.objects.link(ob)
    print(f"seats: {len(pos):,} seats, {len(allf):,} tris")
    return [ob]


def production(bpy, chairs=True):
    """Stage steel, PA, decks, front of house, camera riser, floor chairs and barricade, built as the game builds them."""
    import build_floor_assets as FL  # type: ignore
    import build_steel_assets as ST  # type: ignore
    kit = json.loads((REPO / "content/stages/stadium/stadium_horizon.json").read_text())
    floor = json.loads((REPO / "content/stages/stadium/stadium_horizon.floor.json").read_text())
    seat_map = json.loads((VENUE / "seats.json").read_text())
    out = []

    def put(name, mesh):
        ob, tris = FL.to_blender(name, mesh)
        used = sorted({p.material_index for p in ob.data.polygons})
        keep = [ob.data.materials[i] for i in used]
        remap = {old: new for new, old in enumerate(used)}
        idx = np.array([remap[p.material_index] for p in ob.data.polygons], np.int32)
        ob.data.materials.clear()
        for m in keep:
            c, r, me_ = SURF.get(m.name, ((0.3, 0.3, 0.3), 0.6, 0.0))
            ob.data.materials.append(finish(bpy, m.name, c, r, me_))
        ob.data.polygons.foreach_set("material_index", idx)
        ob.data.update()
        out.append(ob)
        print(f"{name}: {tris:,} tris")
        return ob

    steel, pa, deck, _kills, _g = ST.build(kit, seat_map)
    put("Stage_Steel", steel)
    put("Stage_PA", pa)
    put("Stage_Dressing", deck)
    dk = FL.Mesh()
    for e in kit["elements"]:
        if e["kind"] == "deck" and e["shape"] == "rect":
            dk.box((e["x"], e["y"], e["z"] / 2), (e["w"], e["d"], e["z"]), "DeckBlack")
        elif e["kind"] == "deck":
            dk.cyl((e["x"], e["y"], 0), e["r"], e["z"], "DeckBlack", 48)
        elif e["kind"] == "led_surface":
            dk.box((e["x"] + e["w"] / 2 + 0.02, e["y"], e["z"] + e["h"] / 2), (0.04, e["d"], e["h"]), "Screen")
    put("Stage_Decks", dk)
    items = {i["kind"]: i for i in floor["items"]}
    put("Floor_FOH", FL.foh((items["foh_riser"]["x"], items["foh_riser"]["y"])))
    put("Floor_CameraRiser", FL.cam_riser((items["camera_riser"]["x"], items["camera_riser"]["y"])))
    if chairs:
        ch = FL.Mesh()
        ch.merge(FL.folding_chair(), [(x, y, 0.0, 0.0) for x, y, _ in floor["chairs"]])
        put("Floor_Chairs", ch)
    bar, sec, xf = FL.Mesh(), FL.barricade_section(), []
    for b in floor["barricade"]:
        if "pts" in b:
            (x0, y0), (x1, y1) = b["pts"]
            length = math.hypot(x1 - x0, y1 - y0)
            ang = 0.0 if x0 == x1 else (90.0 if (y0 + y1) / 2 > 0 else -90.0)
            for k in range(int(length)):
                f = (k + 0.5) / max(int(length), 1)
                xf.append((x0 + (x1 - x0) * f, y0 + (y1 - y0) * f, 0.0, ang))
    bar.merge(sec, xf)
    put("Floor_Barricade", bar)
    return out


def led(bpy):
    """The bowl's LED ribbons, the sky board and their frames (the game's own meshes, already in venue metres)."""
    out = []
    for name in ("RibbonLED", "RibbonFrame", "SkyBoardLED", "SkyBoardFrame"):
        f = PROD / f"SM_Prod_{name}.fbx"
        if not f.exists() or f.stat().st_size < 1000:
            print(f"led: {f.name} is not here (LFS pointer), left out")
            continue
        before = set(bpy.data.objects)
        bpy.ops.import_scene.fbx(filepath=str(f))
        for ob in set(bpy.data.objects) - before:
            if ob.type != "MESH":
                bpy.data.objects.remove(ob)
                continue
            me = ob.data
            me.transform(ob.matrix_world)
            ob.matrix_world.identity()
            for slot in ob.material_slots:
                old = slot.material
                nm = "LedFace" if name.endswith("LED") else re.sub(r"\.\d{3}$", "", old.name)
                c, r, m_ = SURF.get(nm, ((0.012, 0.012, 0.014), 0.42, 0.0))
                slot.material = finish(bpy, nm if nm in SURF else "LedCabinet", c, r, m_)
            while len(me.uv_layers) > 1:
                me.uv_layers.remove(me.uv_layers[-1])
            ob.name = me.name = f"Led_{name}"
            out.append(ob)
    return out


# finishes the look table's word rules do not reach: finish -> kind of surface detail
KIND_OF = {"ShowFloor": "concrete", "Ground": "concrete", "Paving": "tile", "Landscape": "carpet", "SeatPlastic": "plastic",
           "ChairPlastic": "plastic", "Aluminium": "brushed", "TentFabric": "fabric", "BrandBanner": "fabric",
           "BrandScrim": "fabric", "Ballast": "concrete", "Tape": "plastic"}
GLOW = {"Screen": ((0.10, 0.32, 0.85), 2.5), "LedFace": ((0.10, 0.32, 0.85), 2.5), "WorkLight": ((0.25, 0.45, 1.0), 4.0),
        "EdgeLight": ((1.0, 0.62, 0.30), 4.0)}
LOOK = REPO / "unreal/SourceArt/Look"


# slab joints drawn into the colour map: finish -> joint width in metres (one joint around every tile)
JOINTS = {"ShowFloor": 0.03, "Ground": 0.03, "Paving": 0.02, "BowlSealed": 0.02}
# finishes whose flat colour is too pale to read under a bright sky: the colour they are dressed in instead
SHOW_COLOR = {"ShowFloor": (0.20, 0.20, 0.195), "ChairPlastic": (0.03, 0.03, 0.032), "Ground": (0.10, 0.10, 0.10)}


def dress(bpy, obs, table, tex_dir, px=512, bold=2.4):
    """Arrive dressed: every finish gets the game's own surface detail as real textures (a colour map with the
    finish's tone break-up, and its kind's bump as a normal map), and each surface's UVs are scaled so one tile is the
    kind's real size. The file then opens in Twinmotion looking like concrete, steel and fabric with nothing to drag."""
    from PIL import Image
    tex_dir.mkdir(parents=True, exist_ok=True)
    kinds, rows = table["kinds"], {r["name"]: r["kind"] for r in table.get("shell", [])}
    detail, normal_img, tile, made = {}, {}, {}, []

    def srgb(c):
        c = np.clip(c, 0.0, 1.0)
        return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)

    for m in bpy.data.materials:
        if not m.users or not m.node_tree:
            continue
        bs = m.node_tree.nodes["Principled BSDF"]
        if m.name in GLOW:
            col, strength = GLOW[m.name]
            bs.inputs["Emission Color"].default_value = (*col, 1.0)
            bs.inputs["Emission Strength"].default_value = strength
            continue
        low = m.name.lower()
        kind = rows.get(m.name) or KIND_OF.get(m.name) or next((k for w, k in table["rules"] if w in low), None)
        if not kind or kind in ("none", "marble") or "glass" in low:
            continue
        k = kinds[kind]
        if kind not in detail:
            d = Image.open(LOOK / f"{k['tex']}.png").convert("RGB").resize((px, px), Image.LANCZOS)
            detail[kind] = np.asarray(d, np.float32) / 255.0
            d = detail[kind]
            nx, ny = -(d[..., 1] - 0.5) * 2.0 * k["bump"] * 3.0, -(d[..., 2] - 0.5) * 2.0 * k["bump"] * 3.0
            n = np.stack([nx, ny, np.ones_like(nx)], -1)
            n /= np.linalg.norm(n, axis=-1, keepdims=True)
            f = tex_dir / f"TM_{kind}_Normal.png"
            Image.fromarray(np.uint8(np.round((n * 0.5 + 0.5) * 255))).save(f)
            normal_img[kind] = bpy.data.images.load(str(f))
            normal_img[kind].colorspace_settings.name = "Non-Color"
        col = np.array(SHOW_COLOR.get(m.name, bs.inputs["Base Color"].default_value[:3]), np.float32)
        bs.inputs["Base Color"].default_value = (*col, 1.0)
        m.diffuse_color = (*col, 1.0)
        # bold: the break-up is pushed well past the game's, because here nothing else (no show light, no crowd)
        # gives the surfaces life
        tone = np.clip(1.0 + max(k["tone"], 0.06) * bold * 2.0 * (detail[kind][..., 0:1] - 0.5) * 2.0, 0.35, 1.9)
        if m.name in JOINTS:
            w = max(2, int(round(JOINTS[m.name] / k["tile_m"] * px)))
            tone = tone.copy()
            tone[:w] *= 0.45
            tone[:, :w] *= 0.45
        f = tex_dir / f"TM_{m.name}_Color.png"
        Image.fromarray(np.uint8(np.round(srgb(col[None, None] * tone) * 255))).save(f)
        nt = m.node_tree
        ct = nt.nodes.new("ShaderNodeTexImage")
        ct.image = bpy.data.images.load(str(f))
        nt.links.new(ct.outputs["Color"], bs.inputs["Base Color"])
        if k["bump"] > 0:
            ni = nt.nodes.new("ShaderNodeTexImage")
            ni.image = normal_img[kind]
            nm = nt.nodes.new("ShaderNodeNormalMap")
            nt.links.new(ni.outputs["Color"], nm.inputs["Color"])
            nt.links.new(nm.outputs["Normal"], bs.inputs["Normal"])
        tile[m.name] = float(k["tile_m"])
        made.append(f"{m.name}={kind}")
    for ob in obs:                              # one tile = the kind's real size (the LED meshes keep their own UVs)
        me = ob.data
        if ob.name.startswith("Led_") or not me.uv_layers:
            continue
        per_slot = np.array([1.0 / tile.get(m.name, 1.0) if m else 1.0 for m in me.materials] or [1.0], np.float32)
        mi = np.empty(len(me.polygons), np.int32)
        me.polygons.foreach_get("material_index", mi)
        tot = np.empty(len(me.polygons), np.int32)
        me.polygons.foreach_get("loop_total", tot)
        uv = np.empty(len(me.loops) * 2, np.float32)
        me.uv_layers[0].data.foreach_get("uv", uv)
        uv = uv.reshape(-1, 2) * np.repeat(per_slot[np.clip(mi, 0, len(per_slot) - 1)], tot)[:, None]
        me.uv_layers[0].data.foreach_set("uv", uv.ravel())
    print(f"dressed {len(made)} finishes:", ", ".join(sorted(made)))
    return sorted(made)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(REPO / "build/twinmotion/StageVerse_Stadium.fbx"))
    ap.add_argument("--no-chairs", action="store_true")
    ap.add_argument("--no-seats", action="store_true")
    ap.add_argument("--dressed", action="store_true", help="textured finishes built in: it opens in Twinmotion already dressed")
    a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:])
    import bpy  # type: ignore
    bpy.ops.wm.read_factory_settings(use_empty=True)
    table = json.loads((REPO / "unreal/SourceArt/Look/look.json").read_text())
    bowl = json.loads((PROD / "bowl_manifest.json").read_text())
    obs = shell(bpy, table)
    if not a.no_seats:
        obs += seats(bpy, bowl["seat"]["tread_below_seat_m"])
    obs += production(bpy, chairs=not a.no_chairs)
    obs += led(bpy)
    for m in list(bpy.data.materials):
        if m.users == 0:
            bpy.data.materials.remove(m)
    tris = 0
    for ob in obs:
        tris += sum(len(p.vertices) - 2 for p in ob.data.polygons)
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    dressed = dress(bpy, obs, table, out.parent / "textures") if a.dressed else []
    bpy.ops.object.select_all(action="DESELECT")
    for ob in obs:
        ob.select_set(True)
    bpy.ops.export_scene.fbx(filepath=str(out), use_selection=True, apply_unit_scale=True, mesh_smooth_type="FACE",
                             add_leaf_bones=False, path_mode="COPY" if a.dressed else "RELATIVE", embed_textures=bool(a.dressed),
                             object_types={"MESH"})
    finishes = sorted(m.name for m in bpy.data.materials if m.users)
    (out.with_suffix(".json")).write_text(json.dumps({
        "file": out.name, "frame": "kit metres, field centre at the origin, stage at -x, z up",
        "objects": [ob.name for ob in obs], "tris": tris, "finishes": finishes, "dressed": dressed,
        "note": "one material per finish, named as the game names it; UVs are box-projected at 1 unit = 1 m"}, indent=1) + "\n")
    print(f"packed {len(obs)} objects, {tris:,} tris, {len(finishes)} finishes -> {out} ({out.stat().st_size / 1e6:.0f} MB)")
    print("finishes:", ", ".join(finishes))


if __name__ == "__main__":
    main()
