# Putting an artist on the StageVerse stage

Everything we built by hand for Arizona Rae now runs from one artist file and one command. A new artist
(Rob as the headliner is next) uploads four kinds of things. The pipeline does the rest.

## What the artist uploads

| Upload | What makes it work well | Required? |
| --- | --- | --- |
| **Avatar** | A rigged 3D model (FBX). A Meshy auto-rigged FBX from one full-body photo works. A model already on the Unreal mannequin skeleton is best. | Yes |
| **Songs** | WAV masters, one per song, in set order. | Yes, 1 or more |
| **Dance videos** (optional) | Solo, full body in frame head to toe, camera on a tripod, 10 to 15 s per take, the song playing so the beat can be read. Say which seconds to use. | No: the move library covers it |
| **Notes** (optional) | Song order and the job of each song (opener, runway, dance break, closer), styles they dance, anything they never do. | No |

They also confirm they own the songs and the likeness, and have permission for any choreography in their videos.

## The artist file

`content/artists/<slug>/artist.json`. Arizona's is the worked example
([content/artists/arizona_rae/artist.json](../content/artists/arizona_rae/artist.json)). The smallest one:

```json
{"schemaVersion": 1, "name": "Rob", "slug": "rob", "id": "Rob",
 "avatar": {"meshy_fbx": "/mnt/project-files/uploads/rob_avatar.fbx"},
 "songs": [{"key": "first_song", "title": "First Song", "audio": "/mnt/project-files/uploads/first_song.wav",
            "job": "opener"}]}
```

Add `dance_videos` (name, video, start, duration, style, energy, tags) and `signature` (the move names that
make their hook routine, in order) when they have their own choreography.

## The command

```bash
python pipeline/artist/onboard.py content/artists/<slug>/artist.json \
    --blender-python <bpy python> --audio-python <librosa python> \
    --mixamo <Mixamo pack folder> [--gem <GEM-X dir> --gem-python <GEM-X python>]
```

It runs these steps in order and skips anything already done (`--force <step>` redoes one;
`--steps` runs only some; `--dry-run` shows the plan):

| Step | What happens | Time (cloud, 4 CPUs) |
| --- | --- | --- |
| avatar | Model put on the Unreal mannequin skeleton (fingers, same bones as the player, fans and dancers) | about 1 min |
| library | The 60-move library retargeted onto the avatar | about 1 min |
| videos | Each dance video turned into the artist's own moves, on them and on the dancers, timed to the music | about 2.5 min per second of video |
| songs | Songs copied in and analysed: tempo, bars, sections, energy | under 1 min each |
| plans | A first-draft show for every song: pose intro, verses, hooks on the signature routine, downstage on the second hook, dancers from the first pre-chorus | seconds |
| setlist | The running order | seconds |
| routines | Every section broken into 8-count phrases of real moves, each played in time with the song | seconds |
| unreal | Prints the two Unreal commands: put the artist on stage, build the show. The show opens with the artist in the backstage dressing room, walking the tunnel to centre stage (`"walkOn": false` skips it) | - |

Then, on the Mac with Unreal closed, run the two printed commands (Claude Code can run them for you), open
the level and press Play.

## Making it theirs

- The draft plans are a starting point. The tour-choreographer skill rewrites a plan to the song like a
  touring choreographer (runway walks, B-stage, lifts, camera moments); `make_routines.py` refreshes the moves.
- Moves captured from an artist's own videos stay theirs (`"only": ["<slug>"]` in `content/choreo/moves.json`).
- Check a capture against its video with `pipeline/mocap/render_compare.py`, and a show section on stage with
  `pipeline/motion/preview_routine.py`.

## The band and DJ

`"band": "content/band/stadium_horizon.json"` in artist.json puts a live band and DJ behind the artist: two
stepped LED riser terraces with the DJ and drummer on the tall towers either side of the walk-on gap, keys, bass and
two guitars stepping down to the wings, all in the Thirty Dark Zero FC home kit. `pipeline/band/build_band.py`
(Blender) makes the risers, the gear, the dressed players and their playing loops into `unreal/SourceArt/Band`;
`build_show.py --band` places them and plays every loop in time with each song (`--preview out.png` renders the
band in the cloud first). Edit the layout file to move risers or swap who plays what.

## Under the hood

`pipeline/artist/` (onboard, auto_plan), `pipeline/characters/rig_ue4.py`, `pipeline/motion/` (retarget,
library, previews), `pipeline/mocap/` (video to dance, see its README for setup and licences),
`pipeline/tools/` (analyze_song, make_routines), `pipeline/band/` (band, DJ, club kit), `unreal/Scripts/`
(place_performer, build_show, sv_band).
