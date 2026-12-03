"""The Setup row as a companion, with real Qt -- run under Flame's Python:

  QT_QPA_PLATFORM=offscreen /opt/Autodesk/python/2027.1/bin/python3 \\
      tests/check_rail_companion.py <out dir>

Chris, 2026-12-03: the Setup row is on by default, but a rail the artist
hid stays hidden. Nothing is written to ~/.
"""

import os
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
out = sys.argv[1]
os.makedirs(out, exist_ok=True)

from PySide6 import QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)
tab = ["Timeline"]
flame = types.ModuleType("flame")
flame.get_current_tab = lambda: tab[0]
flame.schedule_idle_event = lambda fn: fn()
flame.project = types.SimpleNamespace(current_project=types.SimpleNamespace(name="WS"))
sys.modules["flame"] = flame

import forge_hud as fh  # noqa: E402

fh.STATE_PATH = os.path.join(out, "hud.json")
if os.path.exists(fh.STATE_PATH):
    os.remove(fh.STATE_PATH)
import forge_setup as fs  # noqa: E402

fs.STATE_PATH = os.path.join(out, "setup.json")
fs.register_section("a.b", "A", "project", lambda c: ("needs", "x"), lambda p, c: None)


def shown():
    dock = fh._anchor().get("dock")
    if dock is None:
        return None
    fh._apply_context(force=True)          # as the heartbeat does on a tab change
    app.processEvents()
    return (dock.isVisible(),
            sorted(s for s in dock._titles if dock._titles[s].isVisible()))


fh.ensure()
assert shown() is None, "the Setup row alone made a rail"
fh.register("streams", "Streams", lambda: {"html": "ok"}, lambda m, q: None,
            default_enabled=True, tabs=("Timeline",))
fh.ensure()
assert shown() == (True, ["setup", "streams"]), shown()
tab[0] = "Batch"
assert shown() == (False, []), "the Setup row alone brought the Batch rail up"
tab[0] = "Timeline"
fh.hide("streams")
assert shown() == (False, []), "hiding the last row left the rail up"
tab[0] = "Batch"
assert shown() == (False, [])
tab[0] = "Timeline"
assert shown() == (False, []), "a tab change brought a hidden rail back"
fh.show("streams")
assert shown() == (True, ["setup", "streams"]), shown()
fh.unregister("streams")                 # a tool switched off, on its rescan
assert shown() == (False, []), "an unregistered row left the rail up"
assert "streams" not in fh._anchor()["sections"]
print("companion: ok")
