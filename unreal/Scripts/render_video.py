"""Render a video sequence made by build_video.py with Movie Render Queue (UE 5.3). Runs inside the full editor:

    UnrealEditor <project> -ExecutePythonScript="<repo>/unreal/Scripts/render_video.py --quality preview"

(render_video.sh does this for you.) Movie Render Queue plays the sequence in a play-in-editor world with its own
game mode, so no player character or HUD is in shot, and writes one JPEG per frame to
<project>/Saved/MovieRenders/<Name>_<Quality>/. The editor quits when the render is done.

  --quality preview   1280x720, one sample per frame, no motion blur: to check the cut (fast)
  --quality final     the cut's resolution (1920x1080), 8 temporal samples, motion blur, cinematic settings
  --seconds 0-60      render only part of it (a quick look)
"""
import argparse
import json
import os
import shlex
import sys

import unreal

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
_KEEP = []


def log(msg):
    unreal.log(f"[StageVerse] {msg}")


def args():
    argv = sys.argv[1:]
    if len(argv) == 1 and " " in argv[0]:
        argv = shlex.split(argv[0])
    ap = argparse.ArgumentParser()
    ap.add_argument("--level", default="/Game/Venues/Stadium_Main/Stadium_Main_Blockout")
    ap.add_argument("--cut", default="content/video/preshow_dj.cut.json")
    ap.add_argument("--name", default="PreshowDJ")
    ap.add_argument("--quality", choices=("preview", "final"), default="preview")
    ap.add_argument("--seconds", help="a part only, e.g. 0-60")
    ap.add_argument("--samples", type=int, help="temporal samples per frame for final (default 8; 1 = 8x faster, "
                    "motion blur from the post-process instead)")
    ap.add_argument("--res", help="final resolution, e.g. 3840x2160 for 4K (default: the cut's, 1920x1080)")
    ap.add_argument("--no-quit", action="store_true")
    return ap.parse_known_args(argv)[0]


def main():
    a = args()
    cut = json.load(open(a.cut if os.path.isabs(a.cut) else os.path.join(REPO, a.cut)))
    final = a.quality == "final"
    seq_path = f"/Game/Video/{a.name}/LS_{a.name}"
    if not unreal.EditorAssetLibrary.does_asset_exist(seq_path):
        raise RuntimeError(f"no {seq_path}: run build_video.py first")
    subsys = unreal.get_editor_subsystem(unreal.MoviePipelineQueueSubsystem)
    queue = subsys.get_queue()
    for j in list(queue.get_jobs()):
        queue.delete_job(j)
    job = queue.allocate_new_job(unreal.MoviePipelineExecutorJob)
    job.job_name = f"{a.name}_{a.quality}"
    job.sequence = unreal.SoftObjectPath(seq_path)
    lvl = a.level.split(".")[0]
    job.map = unreal.SoftObjectPath(f"{lvl}.{lvl.rsplit('/', 1)[-1]}")
    cfg = job.get_configuration()
    w, h = cut.get("resolution", [1920, 1080]) if final else (1280, 720)
    if final and a.res:
        w, h = (int(x) for x in a.res.lower().split("x"))
    out = cfg.find_or_add_setting_by_class(unreal.MoviePipelineOutputSetting)
    out.output_resolution = unreal.IntPoint(w, h)
    out.output_directory = unreal.DirectoryPath(os.path.join(unreal.Paths.project_saved_dir(), "MovieRenders",
                                                             f"{a.name}_{a.quality}"))
    out.file_name_format = "{frame_number}"
    out.zero_pad_frame_numbers = 5
    out.use_custom_frame_rate = True
    out.output_frame_rate = unreal.FrameRate(cut["fps"], 1)
    out.override_existing_output = True
    if a.seconds:
        s0, s1 = (float(x) for x in a.seconds.split("-"))
        out.use_custom_playback_range = True
        out.custom_start_frame = int(s0 * cut["fps"])
        out.custom_end_frame = int(s1 * cut["fps"])
    cfg.find_or_add_setting_by_class(unreal.MoviePipelineDeferredPassBase)
    cfg.find_or_add_setting_by_class(unreal.MoviePipelineImageSequenceOutput_JPG)
    aa = cfg.find_or_add_setting_by_class(unreal.MoviePipelineAntiAliasingSetting)
    aa.spatial_sample_count = 1
    aa.temporal_sample_count = (a.samples or 8) if final else 1
    aa.override_anti_aliasing = True
    aa.anti_aliasing_method = unreal.AntiAliasingMethod.AAM_TEMPORAL_AA
    aa.engine_warm_up_count = 32
    aa.render_warm_up_count = 32
    game = cfg.find_or_add_setting_by_class(unreal.MoviePipelineGameOverrideSetting)
    game.cinematic_quality_settings = final
    cv = cfg.find_or_add_setting_by_class(unreal.MoviePipelineConsoleVariableSetting)
    for k, v in (("r.MotionBlurQuality", 4 if final else 0), ("r.DepthOfFieldQuality", 4 if final else 1),
                 ("r.ScreenPercentage", 100)):
        try:
            cv.add_or_update_console_variable(k, v)
        except Exception:
            pass
    executor = unreal.MoviePipelinePIEExecutor()

    def done(ex, ok):
        log(f"render {'finished' if ok else 'FAILED'}: {out.output_directory.path}")
        if not a.no_quit:
            unreal.SystemLibrary.quit_editor()
    executor.on_executor_finished_delegate.add_callable_unique(done)
    _KEEP.extend([executor, done, subsys])
    log(f"rendering {seq_path} ({a.quality}, {w}x{h}{', ' + a.seconds + ' s' if a.seconds else ''}) "
        f"to {out.output_directory.path}")
    subsys.render_queue_with_executor_instance(executor)


main()
