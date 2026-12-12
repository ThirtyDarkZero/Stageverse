"""Dry-run an Unreal build script in the cloud with the fake unreal module (fake_unreal.py).

    python unreal/Scripts/tools/dry_run.py build_show.py --setlist content/choreo/rob_hayes/setlist.json \
        --kit content/stages/stadium/stadium_horizon.json --anims unreal/SourceArt/Characters/RobHayes/Anims \
        --level /Game/Venues/Stadium_Main/Stadium_Main --name RobHayes [--performers RobHayes,ArizonaRae]
Prints the script's log. Exit code 1 if the script raised.
"""
import glob
import json
import os
import runpy
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(HERE)
REPO = os.path.dirname(os.path.dirname(SCRIPTS))
sys.path.insert(0, HERE)
sys.path.insert(0, SCRIPTS)
import fake_unreal  # noqa: E402

argv = sys.argv[1:]
performers = ["ArizonaRae"]
if "--performers" in argv:
    i = argv.index("--performers")
    performers = argv[i + 1].split(",")
    del argv[i:i + 2]
for side in glob.glob(os.path.join(REPO, "unreal/SourceArt/Characters/*/*/clips.json")):
    for k, v in json.load(open(side)).items():
        if isinstance(v, dict) and v.get("seconds"):
            fake_unreal.CLIP_SECONDS[k] = float(v["seconds"])
fake_unreal.install(performers)
script = os.path.join(SCRIPTS, argv[0])
sys.argv = [script] + argv[1:]
os.chdir(REPO)
try:
    runpy.run_path(script, run_name="__main__")
    code = 0
except SystemExit as e:
    code = e.code or 0
except Exception:
    traceback.print_exc()
    code = 1
print("\n".join(fake_unreal.LOG if "--full" in os.environ.get("DRY_RUN", "") else fake_unreal.LOG[-60:]))
sys.exit(code)
