"""The artist's LED reels on the stage screens, in time with the songs (build_show.py --led-reels).

pipeline/show/make_led_reels.py cuts each song's edit of the artist's visual package (LED_<Song>.mp4, exactly the
song's length) and lists them in LED_<Id>.json. This puts them in the show:

- each reel is copied under the project's Content/Movies/StageVerse/<Id>/ (where Unreal packages movies from) and gets
  a File Media Source, FMS_<Song>, in /Game/Show/Media/<Id>
- one Media Player (MP_ShowLED) and its Media Texture (MT_ShowLED, /Game/Show/Media): the screens' materials sample
  MT_ShowLED when MPC_ShowLights' ReelOn is up (M_Prod_LED, build_production.py)
- a Media track in the show sequence plays each song's reel from the song's first sample to its last, so scrubbing or
  playing the sequence keeps picture and music locked
- the plans of songs with a reel get "ledReel": true, which the lighting desk (sv_lights.py) turns into ReelOn keys

Image sequences (2026-12-11): an MP4 on a Media track does not render in Movie Render Queue (every screen showed the
engine's grey checkerboard). pipeline/show/reels_to_frames.py turns each reel into JPG frames under
Content/Movies/StageVerse/<Id>/<reel>/; when they are there each song plays an Img Media Source (IMS_<Song>), the
frame-accurate source for rendering, with two seconds of pre-roll; else the MP4 as before.

Songs with no reel keep the generated looks. The reels carry no sound (the song is on the audio track).
"""
from __future__ import annotations

import json
import os
import shutil

import unreal

FOLDER = "/Game/Show/Media"
PLAYER = f"{FOLDER}/MP_ShowLED"
TEXTURE = f"{FOLDER}/MT_ShowLED"


def _tools():
    return unreal.AssetToolsHelpers.get_asset_tools()


def _asset(path, cls, factory, log):
    if unreal.EditorAssetLibrary.does_asset_exist(path):
        a = unreal.EditorAssetLibrary.load_asset(path)
        if isinstance(a, cls):
            return a
        unreal.EditorAssetLibrary.delete_asset(path)
    folder, name = path.rsplit("/", 1)
    a = _tools().create_asset(name, folder, cls, factory)
    log(f"media: created {path}")
    return a


def player_and_texture(log=print):
    mp = _asset(PLAYER, unreal.MediaPlayer, unreal.MediaPlayerFactoryNew(), log)
    mp.set_editor_property("play_on_open", True)
    mp.set_editor_property("loop", False)
    unreal.EditorAssetLibrary.save_loaded_asset(mp)
    mt = _asset(TEXTURE, unreal.MediaTexture, unreal.MediaTextureFactoryNew(), log)
    mt.set_editor_property("media_player", mp)
    # new-style output: the Media Texture is an ordinary (sRGB) texture the screens sample as Color, not an
    # "External" texture (the old style: a material sampling it the wrong way fails to compile and Unreal draws the
    # surface with its grey checker grid)
    try:
        mt.set_editor_property("new_style_output", True)
    except Exception as exc:
        log(f"media: new-style output not available ({exc}); the screens sample it as External")
    try:
        mt.set_editor_property("auto_clear", True)
        mt.set_editor_property("clear_color", unreal.LinearColor(0, 0, 0, 1))
    except Exception:
        pass
    unreal.EditorAssetLibrary.save_loaded_asset(mt)
    return mp, mt


def img_source(movie, ident, log, fps=24):
    """An Img Media Source on the reel's JPG frames (pipeline/show/reels_to_frames.py), or None if not made yet."""
    name = os.path.splitext(os.path.basename(movie))[0]
    frames = os.path.join(unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_content_dir()),
                          "Movies", "StageVerse", ident, name)
    if not os.path.isfile(os.path.join(frames, "f_000001.jpg")):
        return None
    path = f"{FOLDER}/{ident}/IMS_{name[4:] if name.startswith('LED_') else name}"
    src = None
    for factory in ("ImgMediaSourceFactoryNew",):
        f = getattr(unreal, factory, None)
        if f is not None:
            try:
                src = _asset(path, unreal.ImgMediaSource, f(), log)
            except Exception:
                src = None
    if src is None:
        try:
            if unreal.EditorAssetLibrary.does_asset_exist(path):
                src = unreal.EditorAssetLibrary.load_asset(path)
            else:
                folder, nm = path.rsplit("/", 1)
                src = _tools().create_asset(nm, folder, unreal.ImgMediaSource, None)
        except Exception as exc:
            log(f"media: could not make an Img Media Source for {name} ({exc}); the MP4 plays instead")
            return None
    # the path of the sequence's first image, not its folder: UE 5.3 takes the folder of whatever it is given, so a
    # folder pointed one level up ("RobHayes/ does not contain any image files", 2026-12-11) and the screens stayed black
    src.set_sequence_path(os.path.join(frames, "f_000001.jpg"))
    try:
        src.set_editor_property("frame_rate_override", unreal.FrameRate(fps, 1))
    except Exception:
        pass
    # only_if_is_dirty=False: a path set from Python does not mark the asset changed, so the default save skipped it and
    # the render (a fresh editor) loaded the old path ("RobHayes/ does not contain any image files", 2026-12-11)
    unreal.EditorAssetLibrary.save_loaded_asset(src, False)
    return src


def file_source(movie, ident, log):
    """Copy the reel into Content/Movies/StageVerse/<Id>/ and point a File Media Source at it."""
    name = os.path.splitext(os.path.basename(movie))[0]
    dst_dir = os.path.join(unreal.Paths.project_content_dir(), "Movies", "StageVerse", ident)
    os.makedirs(dst_dir, exist_ok=True)
    dst = os.path.join(dst_dir, os.path.basename(movie))
    if not os.path.isfile(dst) or os.path.getsize(dst) != os.path.getsize(movie):
        shutil.copyfile(movie, dst)
    src = _asset(f"{FOLDER}/{ident}/FMS_{name[4:] if name.startswith('LED_') else name}", unreal.FileMediaSource,
                 unreal.FileMediaSourceFactoryNew(), log)
    src.set_file_path(dst)
    unreal.EditorAssetLibrary.save_loaded_asset(src)
    return src


def bind(seq, reels_json, repo, songs, offsets, fr, log=print):
    """seq: the show sequence; songs: [(plan, audio)]; offsets: each song's start (ms) in the show; fr(ms) -> frame.
    Marks plans that got a reel ("ledReel") and returns how many songs have one."""
    by_title = {}  # one LED_<Id>.json, or a list of them (a concert: each act's own reels)
    for rj in ([reels_json] if isinstance(reels_json, str) else reels_json):
        ident = os.path.basename(os.path.dirname(os.path.abspath(rj)))
        for v in json.load(open(rj))["songs"].values():
            by_title[v["title"].lower()] = {**v, "_ident": ident}
    mp, mt = player_and_texture(log)
    for tr in list((getattr(seq, "get_tracks", None) or getattr(seq, "get_master_tracks"))()):
        if isinstance(tr, unreal.MovieSceneMediaTrack):
            getattr(seq, "remove_track", getattr(seq, "remove_master_track", None))(tr)
    add_track = getattr(seq, "add_track", None) or seq.add_master_track
    track = add_track(unreal.MovieSceneMediaTrack)
    try:
        track.set_display_name("LED reels")
    except Exception:
        pass
    n = 0
    for (plan, _), off in zip(songs, offsets):
        r = by_title.get(plan["song"].lower())
        if not r:
            log(f"media: no LED reel for {plan['song']} (generated looks)")
            continue
        movie = os.path.join(repo, r["video"])
        if not os.path.isfile(movie) or os.path.getsize(movie) < 1000:
            log(f"media: {r['video']} missing (git lfs pull?): {plan['song']} keeps the generated looks")
            continue
        src = img_source(movie, r["_ident"], log)
        kind = "image sequence"
        if src is None:
            src, kind = file_source(movie, r["_ident"], log), "MP4 (run pipeline/show/reels_to_frames.py to render it)"
        sec = track.add_section()
        sec.set_range(fr(off).value, fr(off + plan["sections"][-1]["endMs"]).value)
        for k, v in (("media_source", src), ("use_external_media_player", True), ("external_media_player", mp),
                     ("media_texture", mt), ("looping", False)):
            try:
                sec.set_editor_property(k, v)
            except Exception as exc:  # property names moved between engine versions
                if k in ("media_source", "external_media_player"):
                    log(f"media: {plan['song']}: could not set {k} ({exc})")
        try:  # load the first frames before the song starts
            sec.set_pre_roll_frames(fr(2000).value)
        except Exception:
            pass
        plan["ledReel"] = True
        n += 1
        log(f"media: {plan['song']} -> {r['video']} as {kind} ({len(r.get('shots', []))} shots, {r.get('package', '')})")
    unreal.EditorAssetLibrary.save_loaded_asset(seq)
    log(f"media: {n} of {len(songs)} songs play their LED reel on {TEXTURE}")
    return n
