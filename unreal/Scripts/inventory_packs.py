"""List what the Fab packs put in the Unreal project, so the crowd and crowd sound can be built on them (UE 5.3).

Reads the asset registry only (nothing is loaded or changed) and writes content/inventory/fab_packs.json:
  - every top-level /Game folder with its asset counts by type;
  - for the crowd, people and sound folders (or any folder named with --match words): every skeletal mesh and its
    skeleton, every skeleton, every animation (length, skeleton), every sound (duration, channels), and counts of
    static meshes, materials, textures, Niagara systems and Blueprints.

Run (editor closed):
    UnrealEditor-Cmd "<project>.uproject" -run=pythonscript -script="<repo>/unreal/Scripts/inventory_packs.py"
"""
import json
import os
import re
import sys

import unreal

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
MATCH = r"crowd|people|person|human|scan|cheer|applause|audience|spectat|fan|citysample|mass|anim|sound|audio|sfx"
DETAIL = ("SkeletalMesh", "Skeleton", "AnimSequence", "AnimMontage", "BlendSpace", "SoundWave", "SoundCue",
          "MetaSoundSource", "AnimToTextureDataAsset")


def log(m):
    unreal.log(f"[StageVerse] {m}")


def cls_of(ad):
    try:
        return str(ad.asset_class_path.asset_name)
    except Exception:
        return str(ad.asset_class)


def tag(ad, name):
    try:
        v = ad.get_tag_value(name)
        return str(v) if v not in (None, "") else None
    except Exception:
        return None


def num(v):
    try:
        return round(float(v), 2)
    except Exception:
        return None


def main():
    argv = sys.argv[1:]
    match = re.compile(MATCH if not argv else "|".join(argv), re.I)
    reg = unreal.AssetRegistryHelpers.get_asset_registry()
    try:
        reg.search_all_assets(True)
    except Exception:
        pass
    assets = reg.get_assets_by_path("/Game", recursive=True)
    folders = {}
    for ad in assets:
        pkg = str(ad.package_name)
        parts = pkg.split("/")
        top = "/".join(parts[:3]) if len(parts) > 3 else "/Game"
        c = cls_of(ad)
        f = folders.setdefault(top, {"assets": 0, "byType": {}})
        f["assets"] += 1
        f["byType"][c] = f["byType"].get(c, 0) + 1
    packs = {}
    for ad in assets:
        pkg = str(ad.package_name)
        parts = pkg.split("/")
        top = "/".join(parts[:3]) if len(parts) > 3 else "/Game"
        if not match.search(top) and not match.search("/".join(parts[3:5])):
            continue
        c = cls_of(ad)
        if c not in DETAIL:
            continue
        p = packs.setdefault(top, {})
        row = {"path": pkg}
        if c in ("SkeletalMesh", "AnimSequence", "AnimMontage", "BlendSpace"):
            row["skeleton"] = tag(ad, "Skeleton")
        if c == "AnimSequence":
            row["seconds"] = num(tag(ad, "SequenceLength"))
            row["frames"] = num(tag(ad, "Number of Frames") or tag(ad, "NumberOfSampledFrames"))
        if c == "SkeletalMesh":
            row["vertices"] = num(tag(ad, "Vertices"))
            row["lods"] = num(tag(ad, "LODs"))
        if c in ("SoundWave", "SoundCue", "MetaSoundSource"):
            row["seconds"] = num(tag(ad, "Duration"))
            row["channels"] = num(tag(ad, "NumChannels") or tag(ad, "Channels"))
        p.setdefault(c, []).append(row)
    plugins = []
    try:
        uproj = unreal.Paths.get_project_file_path()
        plugins = [p["Name"] for p in json.load(open(uproj)).get("Plugins", []) if p.get("Enabled")]
    except Exception as exc:
        log(f"could not read the project's plugins: {exc}")
    out = {"project": unreal.Paths.get_project_file_path(), "engine": unreal.SystemLibrary.get_engine_version(),
           "folders": dict(sorted(folders.items())), "packs": packs, "enabledPlugins": plugins}
    path = os.path.join(REPO, "content/inventory/fab_packs.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    json.dump(out, open(path, "w"), indent=1)
    for top, f in sorted(folders.items()):
        log(f"{top}: {f['assets']} assets {dict(sorted(f['byType'].items(), key=lambda kv: -kv[1])[:5])}")
    for top, p in packs.items():
        log(f"pack {top}: " + ", ".join(f"{len(v)} {k}" for k, v in p.items()))
    log(f"inventory written: {path}")


main()
