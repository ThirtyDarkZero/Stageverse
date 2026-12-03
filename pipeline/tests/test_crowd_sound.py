"""The crowd sound cue list (unreal/Scripts/sv_crowd_sound.py) for the Arizona Rae set."""
import os
import sys

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(REPO, "unreal/Scripts"))
import sv_crowd_sound as cs  # noqa: E402

SETLIST = os.path.join(REPO, "content/choreo/arizona_rae/setlist.json")


def test_every_song_starts_with_a_scream_and_ends_with_a_roar():
    songs, _ = cs.songs_from_setlist(SETLIST)
    beds, events, claps, end = cs.cue_list(songs)
    kinds = [e[1] for e in events]
    assert kinds.count("cheer") == len(songs)
    assert kinds.count("roar") == len(songs) - 1 and kinds[-1] == "ovation"
    assert events[-1][0] < end


def test_beds_cover_every_section_and_claps_sit_on_the_beat():
    songs, _ = cs.songs_from_setlist(SETLIST)
    beds, events, claps, end = cs.cue_list(songs)
    assert len(beds) == sum(len(p["sections"]) for p, _ in songs)
    assert {b[2] for b in beds} <= {"low", "mid", "high"}
    for t0, t1, bpm, song, _ in claps:
        off = next(o for p, o in songs if p["song"] == song)
        beats = (t0 - off) / (60000.0 / bpm)
        assert abs(beats - round(beats)) < 1e-6 and t1 > t0


def test_quiet_ballad_bridge_stays_hushed():
    songs, _ = cs.songs_from_setlist(SETLIST)
    beds, *_ = cs.cue_list(songs)
    closer = songs[-1][0]["song"]
    assert all(b[2] == "low" for b in beds if b[3] == closer and b[4] == "bridge")
