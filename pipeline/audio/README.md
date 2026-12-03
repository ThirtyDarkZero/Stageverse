# Crowd sound

The stadium's crowd is synthesised here, person by person, so every second of it belongs to the project (no
recordings, no samples, no licences to track).

| File | What it does |
|---|---|
| `voice_engine.py` | numba kernels: a source-filter voice (glottal pulses, jitter, breath, 4 moving formants, frication), hand claps, whistles |
| `crowd_synth.py` | builds the library: talkers, yells, cheers, applause and clap-alongs placed at distances in the bowl or concourse, then the room (convolution reverb). Writes `unreal/SourceArt/Audio/Crowd/*.wav` and `crowd_sounds.json` |
| `preview_crowd_mix.py` | renders a stereo preview of the crowd under the real songs, with the same cues and levels Unreal uses |

Unreal side: `unreal/Scripts/sv_crowd_sound.py` (cue list + import + placement + sequence keys) and
`unreal/Scripts/build_crowd_sound.py` (the headless entry point). `build_show.py` keys the crowd on every rebuild.

```
pip install numpy scipy numba
python pipeline/audio/crowd_synth.py                 # ~10 min on 4 cores; --quick for a fast test
python pipeline/audio/crowd_synth.py --only bed_high # rebuild one kind
python pipeline/audio/crowd_synth.py --relevel       # only re-work playback volumes after editing TARGET_DB
python pipeline/audio/preview_crowd_mix.py --songs-dir "<folder with the song WAVs>" --out preview.wav
python unreal/Scripts/sv_crowd_sound.py              # writes content/choreo/arizona_rae/crowd_sound_script.md
```

## How it was tuned without ears

Each render was scored with Google's YAMNet AudioSet classifier (521 everyday sound classes). Targets: chatter reads as
Speech in a public space, cheering as Speech / Cheering / Crowd / Shout, applause as Applause, with no Music, Animal,
Vehicle or Engine in the top tags. What that taught us:

- Talk needs micro-prosody (constant small pitch wobble). Without it, five people talking read as a choir.
- A cheering crowd is shouted words ("yeah", "hey", short yells) plus applause. Long synthetic screams and "woo"s read as
  opera or animals, so they are only a seasoning (`CHEER_MIX`).
- Making the far crowd louder to stand for 100k people turns the roar into engine noise; the reverb carries the size.
- Clapping along with thousands of people needs the speed of sound: a clapper 150 m away is heard 0.44 s late, which
  smears the beat into a wash. Synthetic clap-alongs are still the weakest sound in the set.
