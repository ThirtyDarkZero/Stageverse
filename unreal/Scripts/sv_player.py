"""The player is one of the fans (UE 5.3), used by make_walkable.py.

A third-person walker built from Unreal's own Third Person template (camera on a boom, WASD + mouse, jump, steps up
stairs) wearing one of the scanned people the crowd is made of, animated by the template's UE4 mannequin walk/run/jump
(the scanned people are rigged to the same UE4 mannequin skeleton; the two skeleton assets are marked compatible).

Needs, copied from the UE 5.3 install (Templates/TP_ThirdPersonBP and TemplateResources) into the project's Content:
  /Game/ThirdPerson (BP_ThirdPersonCharacter, BP_ThirdPersonGameMode, Input), /Game/Characters/Mannequins,
  /Game/Mannequin (UE4 mannequin: ThirdPerson_AnimBP and its walk/run/jump).
Creates /Game/StageVerse/Player/BP_SV_Fan and BP_SV_FanGameMode; returns the game mode class or None.
"""
import unreal

EAL = unreal.EditorAssetLibrary
DEST = "/Game/StageVerse/Player"
TP_CHAR = "/Game/ThirdPerson/Blueprints/BP_ThirdPersonCharacter"
TP_MODE = "/Game/ThirdPerson/Blueprints/BP_ThirdPersonGameMode"
ANIM_BP = "/Game/Mannequin/Animations/ThirdPerson_AnimBP"
ANIM_SKEL = "/Game/Mannequin/Character/Mesh/SK_Mannequin_Skeleton"
FAN_DIR = "/Game/Scanned3DPeoplePack/RP_Character"
IMC = "/Game/ThirdPerson/Input/IMC_Default"
# the view, framed like the big third-person open-world games: the camera rides above the fan's head (about 2.2 m off
# the floor), 3.2 m back and a little to the right, tipped down 12 degrees. That puts the head just above the middle of
# the picture and the feet near the bottom, the fan left of centre, and the way ahead in clear view over the head.
CAMERA = {"arm_cm": 320.0, "shoulder_cm": 50.0, "height_cm": 125.0, "look_down_deg": 12.0, "fov": 75.0,
          "follow_lag": 9.0, "turn_lag": 8.0, "look_speed": 0.35}
# how you steer. "follow": the fan always faces the way the camera looks and the camera stays behind them, so the view
# swings round as they turn (W forward, A and D or the arrow keys turn, the mouse turns and looks up and down, S steps
# back). "classic" is the template's way: keys run in any direction and only the mouse moves the camera.
CONTROLS = {"scheme": "follow", "turn_deg_s": 115.0, "body_turn_deg_s": 540.0, "back_step": 0.45, "run_cm_s": 400.0}
TURN_KEYS = {"A": -1.0, "Left": -1.0, "D": 1.0, "Right": 1.0}
BACK_KEYS = ("S", "Down")
# the body that bumps into things: slim enough for the stepped aisles between seat sections (the template's is 84 cm
# across), full height kept
BODY = {"radius_cm": 30.0, "half_height_cm": 96.0}
FANS = ("rp_nathan_rigged_003_ue4", "rp_sophia_rigged_003_ue4", "rp_eric_rigged_001_ue4", "rp_carla_rigged_001_ue4",
        "rp_manuel_rigged_001_ue4", "rp_claudia_rigged_002_ue4")


def _bp(src, dst):
    if not EAL.does_asset_exist(dst):
        if not EAL.duplicate_asset(src, dst):
            raise RuntimeError(f"could not copy {src} to {dst}")
    bp = EAL.load_asset(dst)
    unreal.BlueprintEditorLibrary.compile_blueprint(bp)
    return bp


def _compatible(a, b, h):
    """Let animations made for one UE4-mannequin skeleton asset play on the other (same bones, two assets)."""
    for x, y in ((a, b), (b, a)):
        have = [str(s) for s in x.get_editor_property("compatible_skeletons")]
        if not any(y.get_path_name() in s for s in have):
            x.add_compatible_skeleton(y)
            EAL.save_loaded_asset(x)
            h.log(f"player: {x.get_name()} now accepts animations made for {y.get_name()}")


def build(h, fan=FANS[0]):
    missing = [p for p in (TP_CHAR, TP_MODE, ANIM_BP, ANIM_SKEL) if not EAL.does_asset_exist(p)]
    if missing:
        h.warn(f"player: the fan walker needs the Third Person template content, missing {missing}")
        return None
    mesh_path = f"{FAN_DIR}/{fan}/{fan}"
    if not EAL.does_asset_exist(mesh_path):
        h.warn(f"player: {mesh_path} not found (Scanned 3D People pack)")
        return None
    mesh = EAL.load_asset(mesh_path)
    _compatible(mesh.get_editor_property("skeleton"), EAL.load_asset(ANIM_SKEL), h)
    anim = EAL.load_asset(ANIM_BP)

    bp = _bp(TP_CHAR, f"{DEST}/BP_SV_Fan")
    cdo = unreal.get_default_object(bp.generated_class())
    comp = cdo.get_editor_property("mesh")
    if hasattr(comp, "set_skeletal_mesh_asset"):
        comp.set_skeletal_mesh_asset(mesh)
    else:
        comp.set_skeletal_mesh(mesh)
    comp.set_editor_property("anim_class", anim.generated_class())
    comp.set_editor_property("animation_mode", unreal.AnimationMode.ANIMATION_BLUEPRINT)
    try:
        cap = cdo.get_editor_property("capsule_component")
        cap.set_editor_property("capsule_half_height", BODY["half_height_cm"])
        cap.set_editor_property("capsule_radius", BODY["radius_cm"])
        h.log(f"player: body {BODY['radius_cm'] * 2:.0f} cm across, {BODY['half_height_cm'] * 2 / 100:.2f} m tall")
    except Exception as exc:
        h.warn(f"player: body size not set ({exc})")
    EAL.save_loaded_asset(bp)

    camera(bp, h)
    look_speed(h)
    steering(bp, h)

    gm = _bp(TP_MODE, f"{DEST}/BP_SV_FanGameMode")
    gcdo = unreal.get_default_object(gm.generated_class())
    gcdo.set_editor_property("default_pawn_class", bp.generated_class())
    EAL.save_loaded_asset(gm)

    tall = "?"
    try:  # the head bone in the reference pose (the mesh bounds are padded: 2.9 m for a 1.75 m person)
        pose = unreal.AnimPoseExtensions.get_reference_pose(mesh.get_editor_property("skeleton"))
        head = unreal.AnimPoseExtensions.get_bone_pose(pose, "head", unreal.AnimPoseSpaces.WORLD).translation.z
        tall = f"{(head + 15.0) / 100:.2f} m"
    except Exception:
        pass
    h.log(f"player: BP_SV_Fan wears {fan} (scanned fan, about {tall} tall) with the UE4 mannequin walk/run/jump; "
          f"third-person camera")
    return gm.generated_class()


def _templates(bp):
    """The Blueprint's own components (CameraBoom, FollowCamera), as the editable templates the Details panel shows."""
    sds = unreal.get_engine_subsystem(unreal.SubobjectDataSubsystem)
    out = {}
    for hd in sds.k2_gather_subobject_data_for_blueprint(bp):
        o = unreal.SubobjectDataBlueprintFunctionLibrary.get_object(unreal.SubobjectDataBlueprintFunctionLibrary.get_data(hd))
        if o:
            out[o.get_class().get_name()] = o
    return out


def camera(bp, h, cfg=None):
    """Over the shoulder and high, so you see the building around you; the camera eases after you instead of
    snapping (follow lag, turn lag) and stays inside walls (it pulls in rather than clipping through a suite wall)."""
    c = dict(CAMERA, **(cfg or {}))
    try:
        t = _templates(bp)
        arm, cam = t.get("SpringArmComponent"), t.get("CameraComponent")
        if not arm or not cam:
            h.warn(f"player camera: CameraBoom / FollowCamera not found in {bp.get_name()} ({sorted(t)})")
            return
        for k, v in (("target_arm_length", c["arm_cm"]),
                     ("socket_offset", unreal.Vector(0.0, c["shoulder_cm"], c["height_cm"])),
                     ("use_pawn_control_rotation", True), ("do_collision_test", True), ("probe_size", 14.0),
                     ("enable_camera_lag", True), ("camera_lag_speed", c["follow_lag"]),
                     ("enable_camera_rotation_lag", True), ("camera_rotation_lag_speed", c["turn_lag"])):
            arm.set_editor_property(k, v)
        cam.set_editor_property("relative_rotation", unreal.Rotator(0.0, -c["look_down_deg"], 0.0))
        cam.set_editor_property("field_of_view", c["fov"])
        unreal.BlueprintEditorLibrary.compile_blueprint(bp)
        EAL.save_loaded_asset(bp)
        h.log(f"player camera: above the head and over the right shoulder, {c['arm_cm'] / 100:.1f} m back, "
              f"{(96.0 + c['height_cm']) / 100:.1f} m off the floor, looking {c['look_down_deg']:.0f} degrees down")
    except Exception as exc:
        h.warn(f"player camera not set: {exc}")


def look_speed(h, scale=None):
    """Mouse look at a human pace: a Scalar modifier on the mouse mapping of the template's look action (the project's
    own copy of the template input, /Game/ThirdPerson/Input). Re-running replaces it, never stacks."""
    k = CAMERA["look_speed"] if scale is None else scale
    imc = EAL.load_asset(IMC)
    if not imc:
        h.warn(f"mouse speed: {IMC} not found")
        return
    try:
        maps = list(imc.get_editor_property("mappings"))
        n = 0
        for m in maps:
            action = m.get_editor_property("action")
            key = str(m.get_editor_property("key").get_editor_property("key_name"))
            if not action or "Look" not in action.get_name() or "Mouse" not in key:
                continue
            mods = [x for x in m.get_editor_property("modifiers") if not isinstance(x, unreal.InputModifierScalar)]
            # UE 5.3: Scalar is EditInstanceOnly, and Python counts an edit-inline object inside an asset as a template
            # (PropertyAccessUtil::IsObjectTemplate), so it refuses the edit there. Set it while the modifier still
            # lives in the transient package, then move it into the input asset so it is saved with it.
            want = unreal.Vector(k, k, 1.0)
            sc = unreal.new_object(unreal.InputModifierScalar)
            sc.set_editor_property("scalar", want)
            name, i = "SV_LookSpeed", 0
            while unreal.find_object(imc, name):
                i += 1
                name = f"SV_LookSpeed_{i}"
            if not sc.rename(name, imc):
                raise RuntimeError("could not move the speed modifier into the input asset")
            got = sc.get_editor_property("scalar")
            if abs(got.x - k) > 1e-4 or abs(got.y - k) > 1e-4:
                raise RuntimeError(f"scalar reads back as {got}, wanted {k}")
            mods.append(sc)
            m.set_editor_property("modifiers", mods)
            n += 1
        imc.set_editor_property("mappings", maps)
        EAL.save_loaded_asset(imc)
        h.log(f"mouse look: {k:g} x the template speed on {n} mapping(s)" if n else
              "mouse look: no mouse mapping on the look action found")
    except Exception as exc:
        h.warn(f"mouse speed not set: {exc}")


def _modifier(cls, imc, tag, **props):
    """A new input modifier inside the input asset (set while it is still loose: see look_speed)."""
    m = unreal.new_object(cls)
    for k, v in props.items():
        m.set_editor_property(k, v)
    name, i = f"SV_{tag}", 0
    while unreal.find_object(imc, name):
        i += 1
        name = f"SV_{tag}_{i}"
    if not m.rename(name, imc):
        raise RuntimeError(f"could not move the {tag} modifier into the input asset")
    return m


def steering(bp, h, cfg=None):
    """Steering where the camera always shows the way you are going. The fan turns to face where the camera looks
    (smoothly, not snapped), so the camera sits behind them; the turn keys turn the view at a steady rate whatever
    the frame rate, and the back keys take slow steps back. Re-running replaces what an earlier run set."""
    c = dict(CONTROLS, **(cfg or {}))
    follow = c["scheme"] == "follow"
    try:
        cdo = unreal.get_default_object(bp.generated_class())
        move = cdo.get_editor_property("character_movement")
        move.set_editor_property("orient_rotation_to_movement", not follow)
        move.set_editor_property("use_controller_desired_rotation", follow)
        move.set_editor_property("rotation_rate", unreal.Rotator(0.0, 0.0, c["body_turn_deg_s"]))
        move.set_editor_property("max_walk_speed", c["run_cm_s"])
        cdo.set_editor_property("use_controller_rotation_yaw", False)
        unreal.BlueprintEditorLibrary.compile_blueprint(bp)
        EAL.save_loaded_asset(bp)
    except Exception as exc:
        h.warn(f"steering: the fan's turning was not set ({exc})")
    imc = EAL.load_asset(IMC)
    if not imc:
        h.warn(f"steering: {IMC} not found")
        return
    try:
        maps = list(imc.get_editor_property("mappings"))

        def info(m):
            act = m.get_editor_property("action")
            return (act.get_name() if act else ""), str(m.get_editor_property("key").get_editor_property("key_name"))

        look = next((m.get_editor_property("action") for m in maps if "Look" in info(m)[0]), None)
        walk = next((m.get_editor_property("action") for m in maps if "Move" in info(m)[0]), None)
        if not look or not walk:
            h.warn("steering: the template's Look and Move actions were not found in the input asset")
            return
        legacy = True       # Unreal multiplies turn input by 2.5 unless the project switched that off
        try:
            legacy = bool(unreal.get_default_object(unreal.InputSettings).get_editor_property("enable_legacy_input_scales"))
        except Exception:
            pass
        per_s = c["turn_deg_s"] / (2.5 if legacy else 1.0)
        by_time = getattr(unreal, "InputModifierScaleByDeltaTime", None)
        turned = backed = 0
        for m in maps:
            name, key = info(m)
            if key in TURN_KEYS and ("Move" in name or "Look" in name):
                if follow:
                    mods = [_modifier(unreal.InputModifierNegate, imc, "TurnLeft")] if TURN_KEYS[key] < 0 else []
                    if by_time:
                        mods.append(_modifier(by_time, imc, "TurnTime"))
                    k = per_s if by_time else per_s / 60.0
                    mods.append(_modifier(unreal.InputModifierScalar, imc, "TurnRate", scalar=unreal.Vector(k, k, 1.0)))
                    m.set_editor_property("action", look)
                else:       # the template's own: D runs right, A (negated) runs left
                    mods = [_modifier(unreal.InputModifierNegate, imc, "RunLeft")] if TURN_KEYS[key] < 0 else []
                    m.set_editor_property("action", walk)
                m.set_editor_property("modifiers", mods)
                turned += 1
            elif key in BACK_KEYS and "Move" in name:
                mods = [x for x in m.get_editor_property("modifiers") if not isinstance(x, unreal.InputModifierScalar)]
                if follow:
                    k = c["back_step"]
                    mods.append(_modifier(unreal.InputModifierScalar, imc, "BackStep", scalar=unreal.Vector(k, k, k)))
                m.set_editor_property("modifiers", mods)
                backed += 1
        imc.set_editor_property("mappings", maps)
        EAL.save_loaded_asset(imc)
        if follow:
            h.log(f"steering: camera stays behind the fan; {turned} turn key(s) at {c['turn_deg_s']:.0f} degrees a second"
                  f"{'' if by_time else ' (at 60 frames a second)'}, {backed} back key(s) at a slow step, "
                  f"running at {c['run_cm_s'] / 100:.1f} m/s")
        else:
            h.log(f"steering: the template's run-in-any-direction keys ({turned} keys put back)")
    except Exception as exc:
        h.warn(f"steering: keys not set ({exc})")
