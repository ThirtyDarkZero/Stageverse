"""Export the City Sample crowd pieces the stadium crowd is baked from (UE 5.3). Reads the pack, changes nothing.

For every body type (male / female x normal / over / under weight) it exports the body and the casual outfit pieces
(tops, bottoms, shoes; no ties, vests or blazers: this is a concert crowd), plus the low-poly hair "helmets" of the
12 characters, as FBX (LOD0, skeleton included) into unreal/SourceArt/Crowd/CitySample/, and writes
crowd_sources.json there: each file's material slots and the material instance on each slot (the crowd builder
reuses those materials' textures in Unreal), the skeletons, and each character's head and hair materials.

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
    assets = reg.get_assets_by_path(PACK, recursive=True)
    os.makedirs(OUT, exist_ok=True)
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
        elif c == "SkeletalMesh" and "/Meshes/" in pkg and not SKIP.search(name):
            kind = "body" if name.endswith("_body") else "piece"
        elif c == "StaticMesh" and HELMET.search(pkg):
            kind = "hair"
        else:
            continue
        mesh = unreal.EditorAssetLibrary.load_asset(pkg)
        if not mesh:
            continue
        sub = {"hair": "Hair", "person": "People", "posed": "Posed"}.get(kind) or ("Female" if name.startswith("f_") else "Male")
        rel = f"{sub}/{name}.fbx"
        path = os.path.join(OUT, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if not export(mesh, path):
            continue
        row = {"file": rel, "asset": pkg, "kind": kind, "slots": slots(mesh)}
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
    json.dump(man, open(os.path.join(OUT, "crowd_sources.json"), "w"), indent=1)
    size = sum(os.path.getsize(os.path.join(dp, f)) for dp, _, fs in os.walk(OUT) for f in fs)
    log(f"crowd sources: {n} meshes, {len(man['characters'])} characters, {len(man['materials'])} materials, "
        f"{size / 1e6:.0f} MB in {OUT}")


main()
