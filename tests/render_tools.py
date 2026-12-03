"""Project Setup's Tools section, offscreen, with real Qt -- run under
Flame's Python:

  QT_QPA_PLATFORM=offscreen /opt/Autodesk/python/2027.1/bin/python3 \\
      tests/render_tools.py <out dir>

A hooks folder made in <out dir>: installers' notes, a release takes
differs from, courier switched off, takes' batches with Take streams on.
Drawn as found, then with takes' switch-off asking first, then after it
is switched (still loaded: "after a restart"). Nothing is written to ~/.
"""

import json
import os
import sys
import time
import types

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
out = sys.argv[1]
hooks = os.path.join(out, "hooks")
setups = os.path.join(out, "setups")


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        json.dump(data, fh)


if os.path.exists(os.path.join(hooks, "forge_site.json")):
    os.remove(os.path.join(hooks, "forge_site.json"))
for name, version, commit in (("forge-streams", "1.10.0", "5c1e9aa"),
                              ("forge-hud", "1.13.0", "49a7281"),
                              ("forge-takes", "2.4.0", "f8fdfde"),
                              ("forge-converge", "0.6.0", "014f5f0"),
                              ("forge-courier", "1.3.0", "77ab0c2")):
    note = {"forge_installed": 1, "name": name, "version": version, "commit": commit}
    if name == "forge-takes":
        note["relied_on"] = {"under": "setups", "glob": "forge_takes/*/current/manifest.json",
                             "when": {"take_paths": True}, "name": "batch_name",
                             "says": "Take streams on"}
    write(os.path.join(hooks, "forge_installed", name + ".json"), note)
write(os.path.join(hooks, "forge_release.json"),
      {"tools": {"forge-takes": {"version": "2.5.0"}, "forge-hud": {"commit": "49a7281"}}})
write(os.path.join(hooks, "forge_site.json"),
      {"forge_site": 1, "tools": {"forge-courier": {"on": False, "by": "cnoellert"}}})
for batch, on in (("test01_010_comp", True), ("test01_020_comp", True), ("old", False)):
    write(os.path.join(setups, "forge_takes", batch, "current", "manifest.json"),
          {"take_paths": on, "batch_name": batch})

from PySide6 import QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)
idle = []
flame = types.ModuleType("flame")
flame.schedule_idle_event = idle.append
flame.project = types.SimpleNamespace(current_project=types.SimpleNamespace(
    name="forge_takes_2027", setups_folder=setups))
sys.modules["flame"] = flame
for pkg in ("forge_streams", "forge_takes", "forge_converge"):
    sys.modules[pkg] = types.ModuleType(pkg)     # loaded; courier isn't (it's off)

import forge_lens as fl  # noqa: E402
import forge_setup as fs  # noqa: E402

fl.STATE_PATH = os.path.join(out, "lens.json")
fs.STATE_PATH = os.path.join(out, "setup.json")
if os.path.exists(fs.STATE_PATH):
    os.remove(fs.STATE_PATH)
fs.HOOKS_DIR = hooks


def pump(sec=1.0):
    end = time.time() + sec
    while time.time() < end:
        app.processEvents()
        while idle:
            idle.pop(0)()
        time.sleep(0.02)


win = fs.open()
pump()
win.frames[fs.TOOLS_ID].set_fold("expanded")
pump()
win.grab().save(os.path.join(out, "tools_found.png"))
print("found:", fs.answer(fs.TOOLS_ID))
fs._turn("forge-takes", False)
pump()
win.grab().save(os.path.join(out, "tools_asking.png"))
fs._switch("forge-takes", False)
pump()
win.grab().save(os.path.join(out, "tools_switched.png"))
print("switched:", fs.answer(fs.TOOLS_ID))
print("site file:", json.load(open(os.path.join(hooks, "forge_site.json")))["tools"]["forge-takes"])
print("failed:", fs._anchor()["failed"])
