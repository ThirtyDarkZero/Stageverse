# Making a show video (YouTube)

The first one is the pre-show: the DJ plays Rob Hayes' **My Situation Critical** then **Lift Me Up** and works the
crowd before Arizona Rae comes out. A fan in the **TDZ Golf Club polo set** starts in the Obsidian showroom on the
main concourse, walks to his suite (P5W-18, level 5), and from his balcony the video turns into a live multi-camera
concert cut.

## The one step (on the Mac, editor closed)

```
cd ~/Documents/Unreal\ Projects/StageVerse_Import/Stageverse
git pull && git lfs pull
unreal/Scripts/render_video.sh preview 0-60     # the first minute at 720p, to check it
unreal/Scripts/render_video.sh final            # the whole 5:51 at 1080p (leave it overnight)
```

The MP4 lands next to the repo folder (`PreshowDJ_final.mp4`). Needs ffmpeg once: `brew install ffmpeg`.
Before the first render, the level needs the band: run build_show.py with `--band unreal/SourceArt/Band` (the
DJ actor `SV_Band_DJ` comes from it).

## What the script does

1. `pipeline/video/plan_cut.py` reads the brief `content/video/preshow_dj.json` and writes the cut
   (`preshow_dj.cut.json`) and a readable shot list (`preshow_dj.cut.md`).
2. `unreal/Scripts/build_video.py` builds `/Game/Video/PreshowDJ/LS_PreshowDJ`: the songs, the fan, the DJ's
   loops on the downbeats, Arizona / dancers / the rest of the band hidden, one camera per rig, the cut, the lights.
   Its log says if the fan's route walks through a wall ("route blocked ..."): nudge the route in the brief.
3. `unreal/Scripts/render_video.py` renders it with Movie Render Queue (the editor opens and closes by itself).
4. `pipeline/video/mux_video.py` puts the frames and the songs together into an H.264 MP4.

## The cut (scorsese-shot-language, live-concert version)

| Time | Shots |
|---|---|
| 0:00 to 0:23 | Insert on the Obsidian turning; the fan admiring it across the car; a oner leading him out of the showroom; following him to the stair tower; low lead down the suite corridor |
| 0:23 to 0:31 | The fan's perspective: over his shoulder on the balcony, the camera pushes past him and the lens tightens on the DJ |
| 0:31 to 0:38 | The artist's perspective: over the DJ's shoulder at 70,000 people, then his POV pushing out into the drop |
| 0:38 | The drop: a drone flies off the crowd at the stage; a high drone along the crowd |
| then | Live coverage cut on the bar: 2-bar cuts in choruses with a crash zoom on the first downbeat and a cut to the fan cheering; 4-bar shots in verses; god's-eye overhead and a push-in in the breakdown; a drone pull-back to the whole stadium at the end |

Change the shots by editing `plan_cut.py` (the rigs) or the brief (route, seed for a different coverage mix),
then run `render_video.sh` again.

## The fan's outfit

`pipeline/band/build_fan.py` repaints a scanned person's texture in the merch (kit_texture.py, outfit `golf`:
black GOLF CLUB polo with the TIME TO GOLF back print, camel joggers, short sleeves) from the label store's photos
in `content/band/kit/golf/`.

## Before posting publicly

- The venue's roof and centre board still follow the real stadium's design: restyle them first.
- Check the Fab / Scanned People pack licences allow use in a published video.
- The songs are Rob's own masters.

## The concert special (the whole night)

Obsidian Stadium Live: the DJ's Lift Me Up (Arizona Rae walks on from her dressing room in its outro), her four
songs, the DJ's I Feel It Tonight changeover (she walks off, Rob Hayes walks on in its outro), Rob's thirteen songs.
About 59 minutes with no dead air.

```
unreal/Scripts/render_concert.sh preview 1060-1130   # Rob's walk-on and the top of Authority intro at 720p
unreal/Scripts/render_concert.sh final 1100-1360     # one song at 1080p
unreal/Scripts/render_concert.sh final all           # the whole show in one command and one MP4 (runs for days, resumes after a crash)
```

1. `unreal/Scripts/build_concert.py` builds every act into one sequence (`/Game/Shows/Concerts/LS_ObsidianStadiumLive`)
   from `content/show/obsidian_live.setlist.json`: each artist's walk-on, songs, dancers and walk-off, then the band,
   pyro, lighting and every act's LED reels over the whole night. Both performer actors must be placed first.
2. `pipeline/video/plan_concert.py` plans the broadcast cut over it (about 600 shots on 24 rigs); the readable shot
   list with the running order and timings is `content/video/obsidian_live.cut.md`.
3. `build_video.py` plays the concert sequence underneath and keys the cameras; render and mux as above.

### No bad shot gets through

`render_concert.sh final all` re-shoots bad shots by itself. Before rendering, `build_video.py` traces each shot's
line from the lens to the artist about once a second; a shot blocked for a quarter of its length goes into
`content/video/obsidian_live.retakes.json` and `plan_concert.py --retakes` moves only that shot to another rig. After
each 2-minute part, `pipeline/video/qc_frames.py` checks every frame (missing, black, or flat: a lens inside
something); a bad shot is re-planned, its frames deleted and rendered again (up to 3 rigs, then the best is kept).
Everything is written to `ObsidianLive_final_qc.txt` next to the repo.
