"""A stand-in for Unreal's Python module, to dry-run the build scripts (build_show.py and friends) in the cloud.

It cannot show what Unreal draws; it runs the scripts' own logic end to end (timelines, keys, routines, paths, the
order of steps), so a typo, a wrong variable or a crash in a code path is found before Rob runs it on his Mac.

    python unreal/Scripts/tools/dry_run.py build_show.py --setlist ... --kit ... --anims ... --level ...

Every unknown name is a permissive object: calls return new objects, properties read back what was set. Asset
imports report what was asked for; a skeletal animation's length is read from the clip's clips.json when it can be.
"""
from __future__ import annotations

import json
import os
import sys
import types

LOG = []
CLIP_SECONDS = {}  # asset name -> seconds (filled by dry_run.py from clips.json files)


class Obj:
    """Anything: callable, any attribute, editor properties remembered."""

    _n = 0

    def __init__(self, name="obj", *args, **props):
        if not isinstance(name, str):
            name = type(self).__name__
        Obj._n += 1
        self._name = name
        self._props = dict(props)
        self._label = props.get("label", f"{name}_{Obj._n}")

    # editor properties
    def get_editor_property(self, k):
        if k not in self._props:
            if k == "sequence_length":
                return CLIP_SECONDS.get(self._name, 2.0)
            self._props[k] = Obj(k)
        return self._props[k]

    def set_editor_property(self, k, v):
        self._props[k] = v

    # actors
    def get_actor_label(self):
        return self._label

    def set_actor_label(self, s):
        self._label = s

    def get_actor_location(self):
        return Vector(0.0, 0.0, 250.0)

    def get_name(self):
        return self._name

    def get_path_name(self):
        return f"/Game/Fake/{self._name}.{self._name}"

    def get_all_channels(self):
        return [Obj("channel") for _ in range(9)]

    def __getattr__(self, k):
        if k.startswith("__"):
            raise AttributeError(k)
        return Obj(k)

    def __call__(self, *a, **kw):
        return Obj(self._name + "()")

    def __iter__(self):
        return iter([])

    def __bool__(self):
        return True

    def __format__(self, spec):
        return format(0.0, spec) if spec else self._name

    def __float__(self):
        return 0.0

    def __int__(self):
        return 0

    def __index__(self):
        return 0

    def _num(self, *o):  # arithmetic on an unknown engine value: a number (0)
        return 0.0
    __mul__ = __rmul__ = __add__ = __radd__ = __sub__ = __rsub__ = __truediv__ = __rtruediv__ = _num

    def _cmp(self, o):  # comparing unknown engine values (min/max of extents): equal
        return False
    __lt__ = __gt__ = _cmp
    __le__ = __ge__ = lambda self, o: True

    def __len__(self):
        return 0


class Vector:
    def __init__(self, x=0.0, y=0.0, z=0.0):
        self.x, self.y, self.z = float(x), float(y), float(z)


class Rotator:
    def __init__(self, roll=0.0, pitch=0.0, yaw=0.0):
        self.roll, self.pitch, self.yaw = roll, pitch, yaw


class FrameNumber:
    def __init__(self, v=0):
        self.value = int(v)


class FrameRate:
    def __init__(self, n=30, d=1):
        self.numerator, self.denominator = n, d


class _Meta(type):
    def __getattr__(cls, k):
        if k.startswith("__"):
            raise AttributeError(k)
        return Obj(f"{cls.__name__}.{k}")


def _cls(name):
    return _Meta(name, (Obj,), {})


class LevelEditorSubsystem(Obj):
    def load_level(self, path):
        return True

    def save_current_level(self):
        return True


class EditorActorSubsystem(Obj):
    actors = []

    def get_all_level_actors(self):
        return list(EditorActorSubsystem.actors)

    def destroy_actor(self, x):
        if x in EditorActorSubsystem.actors:
            EditorActorSubsystem.actors.remove(x)
        return True

    def spawn_actor_from_class(self, cls, *a, **kw):
        o = cls(cls.__name__) if isinstance(cls, type) else Obj("actor")
        EditorActorSubsystem.actors.append(o)
        return o


_subsystems = {}


def get_editor_subsystem(cls):
    if cls not in _subsystems:
        _subsystems[cls] = cls("subsystem")
    return _subsystems[cls]


class AssetImportTask(Obj):
    def get_editor_property(self, k):
        if k == "imported_object_paths":
            name = self._props.get("destination_name") or os.path.splitext(os.path.basename(
                str(self._props.get("filename", "asset"))))[0]
            return [f"{self._props.get('destination_path', '/Game')}/{name}"]
        return super().get_editor_property(k)


class EditorAssetLibrary:
    existing = set()

    @staticmethod
    def does_asset_exist(p):
        return p in EditorAssetLibrary.existing

    @staticmethod
    def load_asset(p):
        name = p.rsplit("/", 1)[-1].split(".")[0]
        if name.startswith("A_") or "Anim" in p:
            return AnimSequence(name)
        if name.startswith("SK_"):
            return SkeletalMesh(name)
        if name.startswith("SW_"):
            return SoundWave(name)
        return Obj(name)

    def __getattr__(self, k):
        return lambda *a, **kw: True


for _n in ("delete_asset", "save_loaded_asset", "save_asset", "make_directory", "list_assets", "rename_asset",
           "duplicate_asset", "does_directory_exist", "save_directory"):
    setattr(EditorAssetLibrary, _n, staticmethod(lambda *a, **kw: [] if _n == "list_assets" else True))


def _seq_factory():
    class LevelSequence(Obj):
        def add_possessable(self, x):
            return Obj("binding")

        def add_spawnable_from_instance(self, x):
            return Obj("binding")

        def get_tracks(self):
            return []

        def get_master_tracks(self):
            return []

    return LevelSequence


LevelSequence = _seq_factory()


class _Tools(Obj):
    def create_asset(self, name, dest, cls, factory):
        return cls(name) if isinstance(cls, type) else Obj(name)

    def import_asset_tasks(self, tasks):
        return None


class AssetToolsHelpers:
    @staticmethod
    def get_asset_tools():
        return _Tools("tools")


class Paths:
    @staticmethod
    def project_saved_dir():
        return "/tmp/fake_unreal_saved/"

    @staticmethod
    def convert_relative_path_to_full(p):
        return p

    @staticmethod
    def project_dir():
        return "/tmp/fake_unreal_project/"

    @staticmethod
    def project_content_dir():
        return "/tmp/fake_unreal_project/Content/"


def log(*a):
    LOG.append(" ".join(map(str, a)))


log_warning = log_error = log


def install(performers=("ArizonaRae",)):
    m = types.ModuleType("unreal")
    g = globals()
    for k in ("Obj", "Vector", "Rotator", "FrameNumber", "FrameRate", "LevelEditorSubsystem", "EditorActorSubsystem",
              "get_editor_subsystem", "AssetImportTask", "EditorAssetLibrary", "LevelSequence", "AssetToolsHelpers",
              "Paths", "log", "log_warning", "log_error"):
        setattr(m, k, g[k])
    known = {}

    def getattr_(k):
        if k not in known:
            known[k] = _cls(k)
        return known[k]

    m.__getattr__ = getattr_
    for k in ("SkeletalMeshActor", "StaticMeshActor", "LevelSequenceActor", "AnimSequence", "SkeletalMesh",
              "SoundWave", "CineCameraActor", "PointLight", "SpotLight", "RectLight"):
        setattr(m, k, getattr_(k))
    global AnimSequence, SkeletalMesh, SoundWave
    AnimSequence, SkeletalMesh, SoundWave = m.AnimSequence, m.SkeletalMesh, m.SoundWave
    # line traces: nothing in the way, except where a test asks (FAKE_BLOCK_EVERY=n blocks every n-th trace)
    sl = types.SimpleNamespace(_n=[0])

    def line_trace_single(*a, **kw):
        sl._n[0] += 1
        every = int(os.environ.get("FAKE_BLOCK_EVERY", "0") or 0)
        if every and sl._n[0] % every == 0:
            return (True, False, 0.0, 0.0, Vector(0, 0, 0), Vector(0, 0, 0), None, None, None,
                    m.StaticMeshActor("Wall", label="SM_TestWall"))
        return None
    sl.line_trace_single = line_trace_single
    sl.quit_editor = lambda *a, **kw: None
    m.SystemLibrary = sl
    for p in performers:
        a = m.SkeletalMeshActor(p, label=p)
        EditorActorSubsystem.actors.append(a)
    sys.modules["unreal"] = m
    try:
        import audioop  # noqa: F401  (gone in Python 3.13; Unreal's Python has it)
    except ImportError:
        au = types.ModuleType("audioop")
        au.lin2lin = lambda data, w0, w1: data[: len(data) * w1 // max(w0, 1)]
        sys.modules["audioop"] = au
    return m
