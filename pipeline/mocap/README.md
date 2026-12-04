# StageVerse video-to-dance (our own mocap)

Turns a dance video into moves for Arizona Rae and the background dancers, on the same UE4 skeleton as the
Mixamo library, so `make_routines.py` and `build_show.py` use them like any other move. Runs in the cloud on CPU
(no GPU, no Mac needed). Built on NVIDIA GEM-X (body motion from monocular video).

| Step | Script | Runs in |
| --- | --- | --- |
| Video -> 3D body motion (SOMA skeleton, world-grounded, foot contact cleaned) | `gem-infer motion-video` (GEM-X) | GEM-X venv |
| SOMA parameters -> joint transforms per frame | `gemx_to_npz.py` | GEM-X venv |
| Joints -> Arizona / dancer UE4 clips (rotation retarget, faces the audience, feet on the floor) | `mocap_to_clip.py` (+ `soma_source.py`) | Blender (bpy 5) |
| All of the above + clips.json + moves.json | `video_to_moves.py` | any python |
| Side-by-side check against the video | `render_compare.py` | Blender |

## One-time setup (cloud container)

```bash
git clone https://github.com/NVlabs/GEM-X gemx && cd gemx
uv venv .venv --python 3.12
VIRTUAL_ENV=$PWD/.venv uv pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
VIRTUAL_ENV=$PWD/.venv uv pip install './[video]' huggingface_hub
.venv/bin/hf download nvidia/GEM-X body_s240000.ckpt vitpose.pth motion_native77_e774_s292175.ckpt \
    motion_stats_raw.npz body_video_native77.yaml --local-dir weights
.venv/bin/hf download nvidia/SOMA-X SOMA_neutral.npz SOMA_template_rig.usda SOMA_procedural_transforms.json \
    correctives_model.pt --revision v0.3.3 --local-dir assets/soma
curl -fL https://download.openmmlab.com/mmpose/v1/projects/rtmposev1/onnx_sdk/yolox_x_8xb8-300e_humanart-a39d44ed.zip \
    -o weights/yolox.zip && unzip -p weights/yolox.zip '*/end2end.onnx' > weights/yolox_humanart.onnx
```

Network hosts needed: huggingface.co, us.aws.cdn.hf.co, cas-server.xethub.hf.co, cas-bridge.xethub.hf.co,
download.openmmlab.com, download.pytorch.org. About 8 GB of weights.

## Capture a move

```bash
python pipeline/mocap/video_to_moves.py --video "<class video>.mp4" --start 18.5 --duration 10 --name Telephone \
    --gem gemx --gem-python gemx/.venv/bin/python --blender-python <bpy venv>/bin/python \
    --style pop --energy 4 --tags chorus hook signature --source "Telephone class video (Nakyung)"
```

- Writes `unreal/SourceArt/Characters/ArizonaRae/Anims/A_ArizonaRae_<Name>.fbx`,
  `unreal/SourceArt/Characters/Dancers/Anims/A_Dancer_<Name>.fbx`, both `clips.json`, and the move in
  `content/choreo/moves.json` (its own beat measured from the hips' bounce).
- Then `python pipeline/tools/make_routines.py` to put it into routines, and in Unreal `build_show.py` as usual.
- Speed on 4 CPU cores: about 2.5 minutes per second of video (most of it the two ViT-H models). Clips up to 60 s.
- `--music-beat` times the move to the class music (librosa beat track; records `beat0_s` so routines start
  phrases on an 8-count). `--keep N` uses only the first N seconds (where the tracker stays on the right dancer).
- Nakyung's Telephone routine is captured in three back-to-back takes (class video 5-18.5 s TelephoneA,
  18.5-28.5 s Telephone, 28.5-34.6 s TelephoneC; after that she goes behind other dancers). `make_routines.py`
  plays them in order as the Digital Halo hooks.
- The tracker follows the dancer with the biggest box over the clip: crop the video first (`ffmpeg -vf crop=...`)
  if the one you want is not the front dancer. Camera moves are handled (background feature tracking).
- Fingers are not captured by the body model (hands stay relaxed); GEM-X's hand model (EgoHand) is gated and
  separate.

## Licences

- GEM-X code: Apache-2.0. GEM-X weights: NVIDIA Open Model License (commercial use allowed; we own what we make
  with it). If we ever ship the model itself (not just the animations), include the licence and the notice
  "Licensed by NVIDIA Corporation under the NVIDIA Open Model License".
- SOMA-X code and assets: Apache-2.0.
- Only capture choreography we have permission to use (Rob has the Telephone choreographer's permission).
