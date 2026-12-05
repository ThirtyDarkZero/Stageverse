"""The IMAG camera: a long-lens camera at the front-of-house camera riser that follows the performer all show.

Its picture (a Scene Capture into the render target RT_IMAG) plays on the sky board, the side IMAG towers and any
LED face with a camera window (M_Prod_LED). In the show's Level Sequence the capture actor is keyed to stand a fixed
distance from the performer on the line back to the riser, at eye height, aimed at her body: on screen that reads as
the riser camera's long lens, and it stays framed whichever deck she is on.

Used by build_production.py (adds the camera to a show that is already built) and build_show.py (re-adds it whenever
the show is rebuilt). Unreal space throughout: centimetres, yaw toward +Y.
"""
import math

import unreal

CAMERA_LABEL = "Prod_IMAG_Camera"
RISER_TAG = "imag_riser:"
DIST_CM = 900.0    # camera to performer
EYE_CM = 160.0     # camera height above her feet
AIM_CM = 105.0     # aim point above her feet (frames her whole body, 16:9)
FOV_DEG = 26.0     # horizontal field of view of the capture


def find_camera(actors):
    return next((a for a in actors if a.get_actor_label() == CAMERA_LABEL), None)


def riser_of(cam):
    """The riser lens position stored on the camera actor as a tag (cm)."""
    for t in cam.get_editor_property("tags") or []:
        s = str(t)
        if s.startswith(RISER_TAG):
            x, y, z = (float(v) for v in s[len(RISER_TAG):].split(","))
            return x, y, z
    loc = cam.get_actor_location()
    return loc.x, loc.y, loc.z


def camera_keys(perf_keys, riser):
    """perf_keys: [(ms, x, y, z)] of the performer actor (feet) -> [(ms, x, y, z, pitch, yaw)] of the camera."""
    rx, ry, rz = riser
    out, prev_yaw = [], None
    for ms, x, y, z in perf_keys:
        dx, dy = rx - x, ry - y
        d = math.hypot(dx, dy)
        if d < 1.0:
            dx, dy, d = 1.0, 0.0, 1.0
        dist = min(DIST_CM, d)
        cx, cy, cz = x + dx / d * dist, y + dy / d * dist, z + EYE_CM
        ax, ay, az = x, y, z + AIM_CM
        yaw = math.degrees(math.atan2(ay - cy, ax - cx))
        if prev_yaw is not None:  # no spins through 360
            while yaw - prev_yaw > 180:
                yaw -= 360
            while yaw - prev_yaw < -180:
                yaw += 360
        prev_yaw = yaw
        pitch = math.degrees(math.atan2(az - cz, math.hypot(ax - cx, ay - cy)))
        out.append((ms, cx, cy, cz, pitch, yaw))
    return out


def _frame(ms, fps):
    return unreal.FrameNumber(int(round(ms / 1000.0 * fps)))


def _key(ch, ms, v, fps):
    try:
        ch.add_key(_frame(ms, fps), v, interpolation=unreal.MovieSceneKeyInterpolation.LINEAR)
    except TypeError:
        ch.add_key(_frame(ms, fps), v)


def bind(seq, cam, perf_keys, end_frame, fps):
    """(Re)key the camera in a show sequence from the performer's location keys."""
    for b in list(seq.get_bindings()):
        if str(b.get_display_name()) == CAMERA_LABEL:
            b.remove()
    keys = camera_keys(perf_keys, riser_of(cam))
    if not keys:
        return 0
    b = seq.add_possessable(cam)
    tt = b.add_track(unreal.MovieScene3DTransformTrack)
    sec = tt.add_section()
    sec.set_range(0, end_frame)
    ch = sec.get_all_channels()
    for ms, x, y, z, pitch, yaw in keys:
        for i, v in ((0, x), (1, y), (2, z), (4, pitch), (5, yaw)):
            _key(ch[i], ms, v, fps)
    _key(ch[3], 0, 0.0, fps)
    for i in (6, 7, 8):
        _key(ch[i], 0, 1.0, fps)
    return len(keys)


def _fps(seq):
    r = seq.get_display_rate()
    return r.numerator / max(r.denominator, 1)


def performer_keys(seq):
    """Read the performer's location keys back out of a built show: the binding with both an animation track and a
    transform track that is not a dancer or a lift."""
    fps = _fps(seq)
    for b in seq.get_bindings():
        name = str(b.get_display_name())
        if name.startswith("SV_Dancer_") or name == CAMERA_LABEL:
            continue
        tracks = list(b.get_tracks())
        if not any(isinstance(t, unreal.MovieSceneSkeletalAnimationTrack) for t in tracks):
            continue
        tt = next((t for t in tracks if isinstance(t, unreal.MovieScene3DTransformTrack)), None)
        if not tt or not tt.get_sections():
            continue
        ch = tt.get_sections()[0].get_all_channels()
        per = []
        for i in range(3):
            ks = []
            for k in ch[i].get_keys():
                t = k.get_time()
                f = t.frame_number.value if hasattr(t, "frame_number") else t.value
                ks.append((f * 1000.0 / fps, float(k.get_value())))
            per.append(sorted(ks))
        times = sorted({t for ks in per for t, _ in ks})

        def at(ks, t):
            if not ks:
                return 0.0
            if t <= ks[0][0]:
                return ks[0][1]
            for (t0, v0), (t1, v1) in zip(ks, ks[1:]):
                if t0 <= t <= t1:
                    return v0 + (v1 - v0) * (t - t0) / max(t1 - t0, 1e-6)
            return ks[-1][1]
        return name, [(t, at(per[0], t), at(per[1], t), at(per[2], t)) for t in times]
    return None, []


def follow_in_show(seq, cam):
    """Add the camera to an already built show. Returns (performer name, number of keys)."""
    name, keys = performer_keys(seq)
    if not keys:
        return None, 0
    fps = _fps(seq)
    end = max(int(round(keys[-1][0] / 1000.0 * fps)) + 1, 1)
    try:
        end = max(end, seq.get_playback_end())
    except Exception:
        pass
    return name, bind(seq, cam, keys, end, fps)
