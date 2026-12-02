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
    EAL.save_loaded_asset(bp)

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
