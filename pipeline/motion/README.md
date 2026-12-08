# Dance moves from video

Rough motion capture from an ordinary video, for blocking choreography onto a StageVerse performer.

1. `track_dancer.py` finds every person with YOLOv8, keeps the chosen dancer (colour cue on the torso
   plus frame-to-frame continuity), and runs MediaPipe Pose on her crop only. Output: 33 3D landmarks
   per frame, plus an overlay video to check that it stayed on the right dancer.
2. `retarget_meshy.py` (Blender/bpy) turns those landmarks into bone rotations on a Meshy-rigged
   character, keeps the lower foot on the floor, smooths and loops the clip, and exports an FBX animation.
3. In Unreal: `unreal/Scripts/apply_dance.py` imports it onto the performer's skeleton and plays it on loop.

Environment: Python 3.11 with `mediapipe==0.10.14 opencv-python-headless ultralytics`; bpy 5.0.1 for step 2.

Limits: single camera, so depth is estimated; class videos with crowds, cuts and camera moves give rough
results (feet slide, hands have no fingers). For show quality, record each routine solo, full body,
locked-off camera, front view (side view as a bonus).

Clips:
- `A_ArizonaRae_Telephone`: "Telephone" choreography by Nakyung (1MILLION class video, 0:18.5-0:28.5).
  Rob says the choreographer gave permission (2026-11-24); keep her written OK on file.

# Her rig and moves on the UE4 mannequin skeleton (2026-12-03)

The landmark route above aims bones at joint positions, which loses the twist about each bone: in spins her head
ended up facing backwards, wrists could not turn and she had no fingers. Arizona Rae now uses the same skeleton as
the player, the fans and the scanned dancers, and every move is a rotation retarget of the real mocap:

1. `pipeline/characters/rig_ue4.py` (bpy): her Meshy mesh on the UE4 mannequin skeleton (a scanned person's rig as
   the template: same bone names and axes), fingers fitted to her hands, skin weights carried over from Meshy with the
   sleeve/hip bleed removed (a raised arm used to leave a piece of sleeve on her hip) and seams welded.
   -> `unreal/SourceArt/Characters/ArizonaRae/SK_ArizonaRae_UE4.fbx`
2. `build_moves.py` (bpy, uses `retarget_rot.py`): every Mixamo move (`mixamo_moves.MOVES`, Rob's files stay out of
   the repo) and the clips that only exist on the old Meshy rig (Telephone, the Meshy walks), onto her rig
   (`A_ArizonaRae_*`) and onto the scanned people's rig (`unreal/SourceArt/Characters/Dancers/Anims/A_Dancer_*`), with
   clips.json (travel speed, the move's own beat) and content/choreo/moves.json.
3. `pipeline/tools/make_routines.py`: routines in the choreo plans (one move per 8- or 16-count, in time with the
   song, Telephone on the Digital Halo hooks, dancers in unison on hooks).
4. `preview_routine.py` (bpy): renders a section with her and four scanned dancers, timed and blended like the show.

```
PY=<python 3.11 with bpy 5.0.1>
$PY pipeline/characters/rig_ue4.py --meshy <old SK_ArizonaRae.fbx> --template unreal/SourceArt/Crowd/Scanned3DPeoplePack/People/rp_sophia_rigged_003_ue4.fbx --out unreal/SourceArt/Characters/ArizonaRae/SK_ArizonaRae_UE4.fbx
$PY pipeline/motion/build_moves.py --rig unreal/SourceArt/Characters/ArizonaRae/SK_ArizonaRae_UE4.fbx --prefix A_ArizonaRae_ --out unreal/SourceArt/Characters/ArizonaRae/Anims --mixamo <Mixamo folder> --meshy-clips <old Meshy-rig clips> --library
$PY pipeline/motion/build_moves.py --rig unreal/SourceArt/Crowd/Scanned3DPeoplePack/People/rp_sophia_rigged_003_ue4.fbx --prefix A_Dancer_ --out unreal/SourceArt/Characters/Dancers/Anims --mixamo <Mixamo folder> --meshy-clips <old Meshy-rig clips>
python pipeline/tools/make_routines.py
```
