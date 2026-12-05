import importlib.util
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "build" / "enable_pixel_streaming.py"
spec = importlib.util.spec_from_file_location("eps", SCRIPT)
eps = importlib.util.module_from_spec(spec)
spec.loader.exec_module(eps)


def make_project(tmp_path, plugins=None):
    up = tmp_path / "MyProject2.uproject"
    data = {"FileVersion": 3, "EngineAssociation": "5.3"}
    if plugins is not None:
        data["Plugins"] = plugins
    up.write_text(json.dumps(data, indent="\t"), encoding="utf-8")
    return up


def plugins(up):
    return json.loads(up.read_text())["Plugins"]


def test_adds_plugin_and_backup(tmp_path):
    up = make_project(tmp_path, [{"Name": "ModelingToolsEditorMode", "Enabled": True}])
    assert eps.main([str(tmp_path)]) == 0
    names = {p["Name"]: p["Enabled"] for p in plugins(up)}
    assert names == {"ModelingToolsEditorMode": True, "PixelStreaming": True}
    assert (tmp_path / "MyProject2.uproject.bak").exists()


def test_no_plugins_list(tmp_path):
    up = make_project(tmp_path)
    eps.main([str(tmp_path)])
    assert plugins(up) == [{"Name": "PixelStreaming", "Enabled": True}]


def test_turns_on_disabled_plugin_once(tmp_path):
    up = make_project(tmp_path, [{"Name": "PixelStreaming", "Enabled": False}])
    eps.main([str(tmp_path)])
    eps.main([str(tmp_path)])  # second run changes nothing
    assert plugins(up) == [{"Name": "PixelStreaming", "Enabled": True}]


def test_undo_restores_original(tmp_path):
    up = make_project(tmp_path, [])
    before = up.read_text()
    eps.main([str(tmp_path)])
    eps.main([str(tmp_path), "--undo"])
    assert up.read_text() == before
    assert not (tmp_path / "MyProject2.uproject.bak").exists()


def test_handles_utf8_bom(tmp_path):
    up = tmp_path / "P.uproject"
    up.write_bytes(b"\xef\xbb\xbf" + json.dumps({"FileVersion": 3}).encode())
    eps.main([str(tmp_path)])
    assert plugins(up) == [{"Name": "PixelStreaming", "Enabled": True}]


def test_cli_errors_without_uproject(tmp_path):
    r = subprocess.run([sys.executable, str(SCRIPT), str(tmp_path)], capture_output=True, text=True)
    assert r.returncode != 0 and "No .uproject" in r.stderr
