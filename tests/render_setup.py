"""Project Setup, offscreen, with real Qt -- run under Flame's Python:

  QT_QPA_PLATFORM=offscreen /opt/Autodesk/python/2027.1/bin/python3 \\
      tests/render_setup.py <out dir>

Tools, Streams, Converge and Courier (one block in three parts), plus one
whose build fails: the window
is drawn with them folded as the host chooses, then with each opened.
Renders go to <out dir>; nothing is written to ~/.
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

flame = types.ModuleType("flame")
flame.project = types.SimpleNamespace(current_project=types.SimpleNamespace(name="WinterSales"))
sys.modules["flame"] = flame

import forge_lens as fl  # noqa: E402
import forge_setup as fs  # noqa: E402

fl.STATE_PATH = os.path.join(out, "lens.json")
fs.STATE_PATH = os.path.join(out, "setup.json")
if os.path.exists(fs.STATE_PATH):
    os.remove(fs.STATE_PATH)


def form(rows, action=None):
    def build(parent, ctx):
        w = QtWidgets.QWidget(parent)
        lay = QtWidgets.QFormLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        for label, value in rows:
            lay.addRow(label, QtWidgets.QLineEdit(value))
        if action:
            lay.addRow("", fs.button(action, lambda: None, primary=True))
        return w
    return build


def conforms(parent, ctx):
    w = QtWidgets.QWidget(parent)
    lay = QtWidgets.QVBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lst = QtWidgets.QListWidget()
    lst.addItems(["WS_editorial_v12", "WS_conform_v03"])
    lst.setFixedHeight(60)
    lay.addWidget(lst)
    row = QtWidgets.QHBoxLayout()
    row.addWidget(fs.button("New Conform…", lambda: None, primary=True))
    row.addWidget(fs.button("Open Converge", lambda: None))
    row.addStretch(1)
    lay.addLayout(row)
    return w


def broken(parent, ctx):
    raise RuntimeError("courier's site file is unreadable")


def courier(parent, ctx):
    w = QtWidgets.QWidget(parent)
    lay = QtWidgets.QVBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    machine = fs.part(lay, "site")
    machine.body.addWidget(QtWidgets.QLabel("Posting: 3 presets · Frame.io set up · send colour amber"))
    you = fs.part(lay, "user")
    row = QtWidgets.QHBoxLayout()
    row.addWidget(fs.button("Sign in to Frame.io…", lambda: None, primary=True))
    row.addWidget(fs.button("Sign in to Studio Review…", lambda: None))
    row.addStretch(1)
    you.body.addLayout(row)
    here = fs.part(lay, "project")
    here.body.addWidget(QtWidgets.QLabel("Frame.io: not linked yet: the first send asks"))
    here.body.addWidget(fs.button("Frame.io project…", lambda: None))
    return w


# registered out of order: after= puts them right
fs.register_section("courier.setup", "Courier", state=lambda c: ("needs", "sign in to Frame.io"),
                    build=courier, after=("streams.project", "converge.conforms"))
fs.register_section("converge.conforms", "Converge", "project",
                    lambda c: ("ready", "2 conforms."), conforms, after=("streams.project",))
fs.register_section("streams.project", "Streams", "project",
                    lambda c: ("needs", "Bind this Flame project to a project folder."),
                    form([("Root", ""), ("Home", "")], "Bind…"))
fs.register_section("takes.none", "Takes", "project",
                    lambda c: ("unused", "Takes needs no setup of its own."), broken)

win = fs.open()
app.processEvents()
win.grab().save(os.path.join(out, "setup_first.png"))
for sid in fs.sections():
    win.frames[sid].set_fold("expanded")
app.processEvents()
win.resize(480, 900)
app.processEvents()
win.grab().save(os.path.join(out, "setup_open.png"))
print(fs.summary(), fs.counts())
print("frames:", list(win.frames))
