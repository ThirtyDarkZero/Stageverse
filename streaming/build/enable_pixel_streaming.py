#!/usr/bin/env python3
"""Turn on Pixel Streaming in a StageVerse Unreal project (UE 5.3+).

Run with Unreal closed. It enables the PixelStreaming plugin (it ships with
the engine from the Epic launcher) in <Project>.uproject and keeps a .bak copy.
Stream settings (frame rate, resolution, server address) are launch options,
set by the host or by streaming/selfhost/start_stream.ps1, so the editor is
not affected.

Usage (on Rob's Mac):
  python3 streaming/build/enable_pixel_streaming.py \
      "$HOME/Documents/Unreal Projects/MyProject2"

Undo: python3 streaming/build/enable_pixel_streaming.py <project> --undo
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

PLUGIN = "PixelStreaming"

def find_uproject(project_dir: Path) -> Path:
    found = sorted(project_dir.glob("*.uproject"))
    if not found:
        sys.exit(f"No .uproject file in {project_dir}")
    if len(found) > 1:
        sys.exit(f"More than one .uproject in {project_dir}: {[p.name for p in found]}")
    return found[0]


def backup(path: Path) -> None:
    bak = path.with_name(path.name + ".bak")
    if path.exists() and not bak.exists():
        shutil.copy2(path, bak)


def restore(path: Path) -> bool:
    bak = path.with_name(path.name + ".bak")
    if bak.exists():
        shutil.copy2(bak, path)
        bak.unlink()
        return True
    return False


def enable_plugin(uproject: Path) -> bool:
    data = json.loads(uproject.read_text(encoding="utf-8-sig"))
    plugins = data.setdefault("Plugins", [])
    for p in plugins:
        if p.get("Name") == PLUGIN:
            if p.get("Enabled") is True:
                return False
            p["Enabled"] = True
            break
    else:
        plugins.append({"Name": PLUGIN, "Enabled": True})
    backup(uproject)
    # Unreal writes .uproject with tabs; match it so diffs stay small.
    uproject.write_text(json.dumps(data, indent="\t") + "\n", encoding="utf-8")
    return True


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("project_dir", type=Path, help="Folder holding the .uproject")
    ap.add_argument("--undo", action="store_true", help="Put the .uproject back as it was")
    args = ap.parse_args(argv)

    project_dir = args.project_dir.expanduser()
    uproject = find_uproject(project_dir)

    if args.undo:
        print(f"Restored {uproject.name}" if restore(uproject) else "Nothing to restore")
        return 0

    changed_plugin = enable_plugin(uproject)
    print(f"Pixel Streaming plugin: {'turned on' if changed_plugin else 'already on'} in {uproject.name}")
    print("Done. Open the project in Unreal; it may ask to restart once to load the plugin.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
