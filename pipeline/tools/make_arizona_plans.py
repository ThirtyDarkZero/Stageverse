"""Write the choreo plans for Digital Halo, Velvet Electricity and Cathedral Heart from their analysis (bar numbers -> ms). Hand-curated sections; re-run after editing."""
import json, sys
R = "/home/user/stageverse/content"
CLIPS = {"telephone_a": "A_ArizonaRae_Telephone",
         "walk": "A_ArizonaRae_StageWalk",
         "strut": "A_ArizonaRae_ConfidentStrut",
         "walk_slow": "A_ArizonaRae_RedCarpetWalk",
         "idle": "A_ArizonaRae_Idle",
         "groove": "A_ArizonaRae_PopDance",
         "groove_b": "A_ArizonaRae_HipHopDance",
         "hit": "A_ArizonaRae_HipHopDance",
         "body_roll": "A_ArizonaRae_PopDance",
         "pose": None,
         "point": None,
         "hair": None,
         "turn": None}
CREDIT = ["Hook choreography: Nakyung ('Telephone' class combination), used with permission (written OK to be kept on file)."]

def song(slug, half=False):
    b = json.load(open(f"{R}/analysis/arizona_rae/{slug}.beats.json"))
    dur = b["energy"]["hopMs"] * len(b["energy"]["values"])
    db = b["downbeats"]
    def t(bar):  # 1-based bar -> ms (bar 0 = song start, 'end' = end)
        if bar == 0: return 0
        if bar == "end": return dur
        return db[bar - 1]
    return b, t, dur

def D(count, formation, at, moves, notes=None):
    d = {"count": count, "formation": formation, "at": at, "moves": moves}
    if notes: d["notes"] = notes
    return d

def sec(t, label, b0, b1, energy, performer, dancers=None, camera=None, cues=None, barlen=1):
    s = {"label": label, "startMs": t(b0), "endMs": t(b1), "bars": 0, "energy": energy, "performer": performer}
    s["bars"] = max(1, round((s["endMs"] - s["startMs"]) / barlen))
    if dancers: s["dancers"] = dancers
    if camera: s["camera"] = camera
    if cues: s["cues"] = cues
    return s

def at(mark, moves, notes=None, facing="audience"):
    p = {"at": mark, "facing": facing, "moves": moves}
    if notes: p["notes"] = notes
    return p

def travel(t, a, b, style, b0, b1, moves, notes=None, pauses=None):
    tr = {"from": a, "to": b, "style": style, "startMs": t(b0), "endMs": t(b1)}
    if pauses: tr["pauses"] = [{"atMs": t(x), "forMs": t(y) - t(x), "action": act} for x, y, act in pauses]
    p = {"travel": tr, "facing": "audience", "moves": moves}
    if notes: p["notes"] = notes
    return p

plans = {}

# ---------- 1. Digital Halo: opener ----------
b, t, dur = song("digital_halo"); bar = 240000 / b["bpm"]
S = lambda *a, **k: sec(t, *a, barlen=bar, **k)
plans["digital_halo"] = {
    "song": "Digital Halo", "bpm": b["bpm"], "showJob": "opener",
    "summary": "The opener is a statement. Arizona Rae is a still silhouette centre stage inside the LED halo while the track builds; on the bar-9 downbeat the lights hit and she moves. Eight dancers fill the main stage in shapes that change every phrase, the first hook is pure unison, and she only steps forward to the downstage edge once the crowd is hers. The breakdown strips to one spot, then the last hook explodes back at centre with everyone and pyro. She never leaves the main stage: the runway is saved for song two.",
    "photoMoment": "Bar 9: the first light hit, Arizona Rae framed in the LED halo with eight dancers frozen behind her.",
    "sections": [
        S("intro", 0, 9, 0.3, at("center", ["pose"], "Still silhouette inside the LED halo, back to the house until bar 7, then a slow turn to face front."),
          D(8, "line", "center", ["pose"], "Upstage line in silhouette."), "Wide from FOH, slow push in on the halo.",
          ["LED halo draws on over 8 bars", "low CO2 haze", "blackout to backlight only"]),
        S("verse", 9, 13, 0.6, at("center", ["hit", "groove"], "First move on the bar-9 downbeat, then grooves while she sings."),
          D(8, "stagger", "center", ["groove"], "Two staggered rows behind her."), "IMAG close on her face for the first line.",
          ["full stage light hit on bar 9", "CO2 jets on bar 9"]),
        S("chorus", 13, 25, 0.9, at("center", ["telephone_a"], "First hook: full unison, signature move on the hook line."),
          D(8, "v", "center", ["telephone_a"], "V with her at the point, unison."), "Wide on the hook, cut to her close-up on the last line.",
          ["LED halo pulse on every downbeat"]),
        S("verse", 25, 33, 0.7, travel(t, "center", "downstage", "strut", 31, 33, ["groove", "strut"], "Grooves at centre for 6 bars, then struts 5 m to the downstage edge to arrive on bar 33."),
          D(6, "split_wings", "center", ["groove"], "Six dancers split to the wings to open the stage for her walk; two leave."), "Low angle as she arrives at the edge."),
        S("prechorus", 33, 41, 0.75, at("downstage", ["point", "hit"], "Plays to both sides of the house from the edge."),
          D(6, "stagger", "downstage", ["groove"], "Dancers gather behind her."), "IMAG close, alternating sides of the house."),
        S("chorus", 41, 49, 0.95, at("downstage", ["telephone_a"], "Second hook on the edge, the closest she gets to the floor in this song."),
          D(6, "diamond", "downstage", ["telephone_a"], "Diamond behind her, unison."), "Wide from the floor, crowd in the foreground.",
          ["flame bars on the hook line"]),
        S("breakdown", 49, 61, 0.4, travel(t, "downstage", "center", "walk", 57, 61, ["pose", "walk"], "Holds the edge in one spot, then walks back up into the halo for the last hook."),
          D(6, "line", "center", ["pose"], "Frozen upstage line, backlit."), "Tight on her face in the single spot.",
          ["strip to one white spot", "LED halo dims to a thin ring"]),
        S("chorus", 61, 69, 1.0, at("center", ["telephone_a"], "Final hook, biggest version."),
          D(8, "flank", "center", ["telephone_a"], "All eight back on, flanking her."), "Wide, then crane over the stage.",
          ["pyro on the bar-61 downbeat", "LED halo full white", "all lights on"]),
        S("outro", 69, "end", 0.3, at("center", ["pose"], "Button pose on the last downbeat."),
          D(8, "v", "center", ["pose"], "Freeze in a V."), "Wide from FOH.", ["blackout on the last beat"]),
    ]}

# ---------- 2. Velvet Electricity: B-stage dance song ----------
b, t, dur = song("velvet_electricity"); bar = 240000 / b["bpm"]
S = lambda *a, **k: sec(t, *a, barlen=bar, **k)
plans["velvet_electricity"] = {
    "song": "Velvet Electricity (5pm Shadow Remix)", "bpm": b["bpm"], "showJob": "dance_break",
    "summary": "She is already out on the B-stage from the end of Heaven in High Heels: the lift comes down in the intro and the far end of the stadium gets its own show. She dances in the round, facing every side, while four dancers run out the runway to circle her. The dance break is theirs, in canon around her. On the bridge she walks back up the runway alone, and the last hook lands halfway home at runway mid with the dancers waiting on the main stage.",
    "photoMoment": "Dance break: four dancers in a ripple circle around her on the B-stage, the whole stadium behind.",
    "sections": [
        S("intro", 0, 5, 0.1, at("bstage", ["pose"], "Lift comes down to deck level with her on it.", "around"),
          None, "Overhead on the B-stage.", ["lift bstage_lift down", "B-stage ring lights on"]),
        S("verse", 5, 17, 0.7, at("bstage", ["groove", "body_roll", "turn"], "Dances in the round, a quarter turn every 4 bars so every side gets her.", "around"),
          D(4, "line", "runway_mid", ["walk"], "Dancers run out along the runway toward her."), "Handheld from the B-stage pit.",
          ["runway edge lights chase toward the B-stage"]),
        S("prechorus", 17, 21, 0.75, at("bstage", ["hit", "point"], None, "around"),
          D(4, "circle", "bstage", ["groove"], "Arrive and open a circle round her on the bar-21 downbeat."), "Overhead."),
        S("chorus", 21, 29, 0.9, at("bstage", ["telephone_a"], None, "around"),
          D(4, "circle", "bstage", ["telephone_a"], "Unison facing out."), "Overhead, then low from the floor.", ["CO2 jets around the B-stage rim"]),
        S("verse", 29, 33, 0.65, at("bstage", ["groove"], None, "around"),
          D(4, "circle", "bstage", ["groove"]), "IMAG close on her."),
        S("chorus", 33, 41, 0.9, at("bstage", ["telephone_a"], None, "around"),
          D(4, "circle", "bstage", ["telephone_a"]), "Wide."),
        S("dance_break", 41, 49, 1.0, at("bstage", ["pose", "groove"], "Frames the dancers' break from the centre of the circle.", "around"),
          D(4, "canon", "bstage", ["telephone_a"], "The dancers' moment: the combination in canon round the circle."), "Overhead spin.",
          ["laser fan from the B-stage through the haze"]),
        S("bridge", 49, 57, 0.4, travel(t, "bstage", "runway_mid", "walk", 49, 61, ["walk"], "Walks back up the runway alone, 35 m over 12 bars (1.3 m/s)."),
          D(4, "line", "downstage", ["walk"], "Dancers run back to the main stage ahead of her."), "Tracking her from behind, the main stage ahead.",
          ["single follow spot", "runway edge lights chase back toward the main stage"]),
        S("prechorus", 57, 65, 0.55, at("runway_mid", ["walk", "pose"], "Still walking until bar 61 (travel set in the bridge), then holds for the build."),
          D(4, "line", "downstage", ["pose"]), "Low angle from the runway edge."),
        S("chorus", 65, 77, 1.0, at("runway_mid", ["telephone_a"], "Last hook halfway home, the floor on both sides of her."),
          D(4, "split_wings", "downstage", ["telephone_a"], "Dancers mirror her on the main stage."), "Wide from the side of the runway.",
          ["flame bars along the runway", "lasers full"]),
        S("outro", 77, "end", 0.1, at("runway_mid", ["pose"], "Freeze, then a slow turn upstage."),
          D(4, "line", "downstage", ["pose"]), "Wide.", ["blackout on the last beat"]),
    ]}

# ---------- 3. Cathedral Heart: closer (half-time feel) ----------
b, t, dur = song("cathedral_heart"); half_bpm = round(b["bpm"] / 2, 2); bar = 240000 / half_bpm
S = lambda *a, **k: sec(t, *a, barlen=bar, **k)
plans["cathedral_heart"] = {
    "song": "Cathedral Heart", "bpm": half_bpm, "showJob": "closer",
    "summary": "The closer is a slow-burn anthem counted in half time (the analyser hears 148, the feel is 74). She starts alone at runway mid in one spot and walks home up the runway through the first verse, arrives on the downstage edge for the pre-chorus while eight dancers fill in behind her, and the first chorus opens the whole rig. The last chorus is everything: centre stage, all dancers, pyro and confetti. The bridge drops to almost nothing; she walks to the edge for the final bow on the last chord.",
    "photoMoment": "Final chorus: Arizona Rae centre stage, eight dancers in a V, pyro and confetti across the whole main stage.",
    "sections": [
        S("intro", 0, 9, 0.05, at("runway_mid", ["pose"], "Alone in one white spot, half way down the runway."), None, "Wide from FOH, she is tiny.", ["one white spot", "all LED black"]),
        S("verse", 9, 25, 0.3, travel(t, "runway_mid", "downstage", "walk", 9, 25, ["walk"], "Walks home up the runway while she sings, 28 m over 8 bars (about 1.1 m/s), arriving on the edge for the pre-chorus."),
          None, "Tracking her face, low and slow.", ["follow spot only", "LED stained-glass panels light one by one"]),
        S("prechorus", 25, 41, 0.45, at("downstage", ["pose", "point"], "Sings from the edge, reaching to the floor."),
          D(8, "line", "center", ["walk", "pose"], "Eight dancers walk on to an upstage line."), "IMAG close.", ["warm wash builds"]),
        S("chorus", 41, 57, 0.8, at("downstage", ["telephone_a"], "First chorus: full rig, she dances on the edge."),
          D(8, "stagger", "downstage", ["telephone_a"], "Staggered rows behind her."), "Wide, crane up.", ["full rig opens on the bar-41 downbeat", "CO2 on the downbeat"]),
        S("verse", 57, 73, 0.6, travel(t, "downstage", "center", "walk", 57, 61, ["walk", "groove"], "Walks back to centre for the last act of the show."),
          D(8, "split_wings", "center", ["groove"], "Open the centre for her."), "IMAG close."),
        S("chorus", 73, 93, 1.0, at("center", ["telephone_a"], "Final chorus, the biggest moment of the night."),
          D(8, "v", "center", ["telephone_a"], "V with her at the point, unison."), "Wide, then crane over the crowd.",
          ["pyro on the bar-73 downbeat", "confetti on the last hook", "all LED full"]),
        S("bridge", 93, 109, 0.1, travel(t, "center", "downstage", "walk", 93, 97, ["walk", "pose"], "Near silence: walks to the edge and holds still."),
          D(8, "line", "downstage", ["pose"], "Dancers kneel in a line behind her."), "Tight on her face.", ["strip to one white spot"]),
        S("outro", 109, "end", 0.2, at("downstage", ["pose"], "Final bow on the last chord."),
          D(8, "line", "downstage", ["pose"], "Bow with her."), "Wide from FOH, the whole bowl.", ["blackout on the last chord", "house lights after 3 s"]),
    ]}

base = {"schemaVersion": 1, "artist": "Arizona Rae", "stageKit": "stadium_horizon", "credits": CREDIT, "clips": CLIPS}
audio = {"digital_halo": "Digital Halo - Arizona Rae.wav", "velvet_electricity": "Velvet Electricity 5pm Shadow Remix - Arizona Rae.wav",
         "cathedral_heart": "Cathedral Heart - Arizona Rae.wav"}
for slug, p in plans.items():
    doc = {**base, "song": p["song"], "audio": audio[slug], "bpm": p["bpm"], "showJob": p["showJob"], "summary": p["summary"],
           "credits": CREDIT, "photoMoment": p["photoMoment"], "clips": CLIPS, "sections": p["sections"]}
    out = f"{R}/choreo/arizona_rae/{slug}.json"
    json.dump(doc, open(out, "w"), indent=2); open(out, "a").write("\n")
    print("wrote", out)
