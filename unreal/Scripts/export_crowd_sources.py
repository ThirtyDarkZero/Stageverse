"""Export the City Sample crowd pieces the stadium crowd is baked from (UE 5.3). Reads the pack, changes nothing.

For every body type (male / female x normal / over / under weight) it exports the body and the casual outfit pieces
(tops, bottoms, shoes; no ties, vests or blazers: this is a concert crowd), plus the low-poly hair "helmets" of the
12 characters, as FBX (LOD0, skeleton included) into unreal/SourceArt/Crowd/CitySample/, and writes
crowd_sources.json there: each file's material slots and the material instance on each slot (the crowd builder
reuses those materials' textures in Unreal), the skeletons, and each character's head and hair materials.

The updated City Sample Crowds pack also carries the characters' own heads. When they are there, each head
(LOD0, skeleton included) goes to Heads/ and its skin colour maps to Textures/ as PNG (at most 2048 px), so the crowd
can wear the pack's own faces instead of the scanned ones. The pack is found by itself wherever it was installed, and
pack_assets.json lists every asset in it (class and path, read from the registry).

Run (editor closed):
    UnrealEditor-Cmd "<project>.uproject" -run=pythonscript -script="<repo>/unreal/Scripts/export_crowd_sources.py"
Another pack, every mesh in it (skipping the _Mobile copies) plus the scanned people's colour maps (*_dif, as PNG,
for the crowd's skin tones and previews), e.g. the scanned people whose heads the crowd uses (the City Sample Crowds
install has no head meshes):
    ... -script="<repo>/unreal/Scripts/export_crowd_sources.py --pack /Game/Scanned3DPeoplePack"
"""
import json
import os
import re
import sys

import unreal

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
PACK = "/Game/CitySampleCrowd"
OUT = os.path.join(REPO, "unreal/SourceArt/Crowd/CitySample")
SKIP = re.compile(r"tie|vest|blazer|_base$", re.I)          # office wear, and the 3-vertex placeholder meshes
HELMET = re.compile(r"/Hair/Helmets/.*_LOD5$")               # ~500-vertex hair shells made for far crowds
PERSON = re.compile(r"/Character/(Male|Female)/([mf]_\d{3})/")  # one character's own folder (head, hair, materials)
HEAD = re.compile(r"head|face", re.I)
SKIN_MAP = re.compile(r"colou?r|albedo|diffuse|basecol", re.I)  # a head material's colour maps, by parameter name
BLANK = re.compile(r"/Default/|1x1_|/Engine/|/DefaultTexture|/T_FlatNormal", re.I)  # placeholders: nothing to export
MAX_PX = 2048


def find_pack(reg):
    """The folder the crowd pack lives in: the default, or wherever an update put it (most crowd characters wins)."""
    roots = {}
    for ad in reg.get_assets_by_path("/Game", recursive=True):
        pkg = str(ad.package_name)
        if cls_of(ad) == "SkeletalMesh" and "/Character/" in pkg and re.search(r"crowd|citysample", pkg, re.I):
            root = pkg.split("/Character/")[0]
            roots[root] = roots.get(root, 0) + 1
    for root, k in sorted(roots.items(), key=lambda kv: -kv[1]):
        log(f"crowd pack candidate: {root} ({k} skeletal meshes)")
    return max(roots, key=roots.get) if roots else None


ATLAS = re.compile(r"/Shared/Textures/Atlases/(Face|Body)ColorAtlas$")   # every character's skin, as a sheet of tiles
ATLAS_PX = 4096


def shrink(path, px=MAX_PX):
    """Keep an exported colour map to px on its long side (macOS sips; left as it is anywhere else)."""
    try:
        import subprocess
        subprocess.run(["sips", "-Z", str(px), path], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        pass


def log(m):
    unreal.log(f"[StageVerse] {m}")


def cls_of(ad):
    try:
        return str(ad.asset_class_path.asset_name)
    except Exception:
        return str(ad.asset_class)


def export(obj, path, fbx=True):
    task = unreal.AssetExportTask()
    task.set_editor_property("object", obj)
    task.set_editor_property("filename", path)
    task.set_editor_property("automated", True)
    task.set_editor_property("prompt", False)
    task.set_editor_property("replace_identical", True)
    if not fbx:
        ok = unreal.Exporter.run_asset_export_task(task)
        if not ok:
            unreal.log_warning(f"[StageVerse] export failed: {obj.get_path_name()}")
        return ok
    opt = unreal.FbxExportOption()
    for k, v in (("level_of_detail", False), ("collision", False), ("export_morph_targets", False),
                 ("vertex_color", True), ("ascii", False), ("export_local_time", True)):
        try:
            opt.set_editor_property(k, v)
        except Exception:
            pass
    task.set_editor_property("options", opt)
    ok = unreal.Exporter.run_asset_export_task(task)
    if not ok:
        unreal.log_warning(f"[StageVerse] export failed: {obj.get_path_name()}")
    return ok


def slots(mesh):
    out = []
    if isinstance(mesh, unreal.SkeletalMesh):
        for m in mesh.get_editor_property("materials"):
            mi = m.get_editor_property("material_interface")
            out.append({"slot": str(m.get_editor_property("material_slot_name")), "material": mi.get_path_name() if mi else None})
    else:
        for m in mesh.get_editor_property("static_materials"):
            mi = m.get_editor_property("material_interface")
            out.append({"slot": str(m.get_editor_property("material_slot_name")), "material": mi.get_path_name() if mi else None})
    return out


def textures(mi):
    """A material instance's texture and colour parameters (so the crowd material can reuse them)."""
    out = {}
    if not isinstance(mi, unreal.MaterialInstance):
        return out
    try:
        for p in mi.get_editor_property("texture_parameter_values"):
            v = p.get_editor_property("parameter_value")
            out[str(p.get_editor_property("parameter_info").get_editor_property("name"))] = v.get_path_name() if v else None
        for p in mi.get_editor_property("vector_parameter_values"):
            c = p.get_editor_property("parameter_value")
            out[str(p.get_editor_property("parameter_info").get_editor_property("name"))] = [c.r, c.g, c.b, c.a]
        for p in mi.get_editor_property("scalar_parameter_values"):
            out[str(p.get_editor_property("parameter_info").get_editor_property("name"))] = p.get_editor_property("parameter_value")
        par = mi.get_editor_property("parent")
        out["_parent"] = par.get_path_name() if par else None
    except Exception as exc:
        out["_error"] = str(exc)
    return out


def main():
    global PACK, OUT
    argv = sys.argv[1:]
    if len(argv) == 1 and " " in argv[0]:
        argv = argv[0].split()
    every = False
    if "--pack" in argv:
        PACK = argv[argv.index("--pack") + 1]
        OUT = os.path.join(REPO, "unreal/SourceArt/Crowd", PACK.rstrip("/").rsplit("/", 1)[-1])
        every = True
    reg = unreal.AssetRegistryHelpers.get_asset_registry()
    if not every:
        found = find_pack(reg)
        if found and found != PACK:
            log(f"crowd pack: using {found} (not {PACK})")
            PACK = found
    assets = reg.get_assets_by_path(PACK, recursive=True)
    os.makedirs(OUT, exist_ok=True)
    if not every:
        json.dump({"pack": PACK, "assets": sorted([cls_of(a), str(a.package_name)] for a in assets)},
                  open(os.path.join(OUT, "pack_assets.json"), "w"), indent=0)
    man = {"pack": PACK, "units": "FBX exported by Unreal (cm)", "meshes": [], "characters": {}, "materials": {}}
    mats = set()
    n = 0
    for ad in sorted(assets, key=lambda a: str(a.package_name)):
        pkg, c = str(ad.package_name), cls_of(ad)
        name = pkg.rsplit("/", 1)[-1]
        if every and c == "Texture2D" and re.search(r"_dif$", name) and "mobile" not in name.lower():
            tex = unreal.EditorAssetLibrary.load_asset(pkg)
            rel = f"Textures/{name}.png"
            os.makedirs(os.path.join(OUT, "Textures"), exist_ok=True)
            if tex and export(tex, os.path.join(OUT, rel), fbx=False):
                man.setdefault("textures", []).append({"file": rel, "asset": pkg})
            continue
        if every:
            if c not in ("SkeletalMesh", "StaticMesh") or "mobile" in name.lower() or name == "UE4_Mannequin":
                continue
            kind = "person" if c == "SkeletalMesh" else "posed"
        elif c == "SkeletalMesh" and "/Meshes/" in pkg and not SKIP.search(name) and not PERSON.search(pkg):
            kind = "body" if name.endswith("_body") else "piece"
        elif c == "SkeletalMesh" and (PERSON.search(pkg) or HEAD.search(name)) and not SKIP.search(name):
            kind = "head"                                    # only in the updated pack: a character's own head
        elif c == "StaticMesh" and HELMET.search(pkg):
            kind = "hair"
        else:
            continue
        mesh = unreal.EditorAssetLibrary.load_asset(pkg)
        if not mesh:
            continue
        sub = {"hair": "Hair", "person": "People", "posed": "Posed", "head": "Heads"}.get(kind) or ("Female" if name.startswith("f_") else "Male")
        who = PERSON.search(pkg)
        rel = f"{sub}/{who.group(2)}_{name}.fbx" if kind == "head" and who and not name.startswith(who.group(2)) else f"{sub}/{name}.fbx"
        path = os.path.join(OUT, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if not export(mesh, path):
            continue
        row = {"file": rel, "asset": pkg, "kind": kind, "slots": slots(mesh)}
        if kind == "head" and who:
            row["character"] = who.group(2)
        if c == "SkeletalMesh":
            sk = mesh.get_editor_property("skeleton")
            row["skeleton"] = sk.get_path_name() if sk else None
        man["meshes"].append(row)
        mats.update(s["material"] for s in row["slots"] if s["material"])
        n += 1
        if n % 10 == 0:
            log(f"exported {n} meshes")
    # each character folder (m_001 ... f_006): its head and hair materials
    for ad in assets:
        pkg, c = str(ad.package_name), cls_of(ad)
        m = re.search(r"/Character/(Male|Female)/([mf]_\d{3})/Materials/([^/]+)$", pkg)
        if m and c == "MaterialInstanceConstant":
            man["characters"].setdefault(m.group(2), []).append(pkg)
            mats.add(pkg)
    for p in sorted(mats):
        mi = unreal.EditorAssetLibrary.load_asset(p)
        if mi:
            man["materials"][p] = textures(mi)
    # the heads' skin colour maps (the bake reads the face from them; Unreal keeps using the pack's own textures)
    heads = [r for r in man["meshes"] if r["kind"] == "head"]
    done = {}
    if heads:
        wanted = {s["material"].split(".")[0] for r in heads for s in r["slots"] if s["material"]}
        wanted |= {p for p in mats if PERSON.search(p) and HEAD.search(p.rsplit("/", 1)[-1])}
        for p in sorted(wanted):
            pars = man["materials"].get(p) or man["materials"].get(p + "." + p.rsplit("/", 1)[-1]) or {}
            for par, tex in pars.items():
                if not isinstance(tex, str) or par.startswith("_") or not SKIN_MAP.search(par) or BLANK.search(tex):
                    continue
                tpkg = tex.split(".")[0]
                if tpkg not in done:
                    obj = unreal.EditorAssetLibrary.load_asset(tpkg)
                    rel = f"Textures/{tpkg.rsplit('/', 1)[-1]}.png"
                    os.makedirs(os.path.join(OUT, "Textures"), exist_ok=True)
                    done[tpkg] = rel if isinstance(obj, unreal.Texture2D) and export(obj, os.path.join(OUT, rel), fbx=False) else None
                    if done[tpkg]:
                        shrink(os.path.join(OUT, rel))
        man["textures"] = [{"file": f, "asset": a} for a, f in sorted(done.items()) if f]
    else:
        unreal.log_warning("[StageVerse] crowd sources: this pack has no head meshes, so the crowd keeps the scanned heads")
    # City Sample keeps every character's skin in two shared sheets and picks a tile at run time (the head and body
    # materials only hold placeholders), so the sheets themselves are what the bake needs
    if not every:
        for ad in assets:
            pkg = str(ad.package_name)
            if not ATLAS.search(pkg):
                continue
            obj = unreal.EditorAssetLibrary.load_asset(pkg)
            rel = f"Textures/{pkg.rsplit('/', 1)[-1]}.png"
            os.makedirs(os.path.join(OUT, "Textures"), exist_ok=True)
            if isinstance(obj, unreal.Texture2D) and export(obj, os.path.join(OUT, rel), fbx=False):
                size = [int(obj.blueprint_get_size_x()), int(obj.blueprint_get_size_y())]
                shrink(os.path.join(OUT, rel), ATLAS_PX)
                man.setdefault("atlases", []).append({"file": rel, "asset": pkg, "source_px": size})
                log(f"crowd sources: skin sheet {rel} ({size[0]} x {size[1]} in the pack)")
            else:
                unreal.log_warning(f"[StageVerse] crowd sources: could not export the skin sheet {pkg} ({type(obj).__name__})")
    json.dump(man, open(os.path.join(OUT, "crowd_sources.json"), "w"), indent=1)
    log(f"crowd sources: {len(heads)} heads, {len(done)} head colour maps ({sum(1 for f in done.values() if f)} exported)")
    size = sum(os.path.getsize(os.path.join(dp, f)) for dp, _, fs in os.walk(OUT) for f in fs)
    log(f"crowd sources: {n} meshes, {len(man['characters'])} characters, {len(man['materials'])} materials, "
        f"{size / 1e6:.0f} MB in {OUT}")


main()
