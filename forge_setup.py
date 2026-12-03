# forge_setup.py
# ---------------------------------------------------------------------------
# FORGE PROJECT SETUP -- one window where each distro registers a *section*
# of setup, as each registers an area into the one Lens (forge_lens). Ruled
# by Chris, 2026-12-03 ("go ahead"), from forge-converge's draft:
#
#   * four LAYERS, shown in this order and kept apart:
#       site     once per install: bridge, courier's posting, send colour.
#                Credentials live here, never in project files.
#       user     once per person: courier's own.
#       project  once per Flame project: streams' binding, root, home and
#                frozen map first; the tools' project setup after it.
#       job      many per project: each tool keeps its own jobs; a section
#                here only leads to them.
#   * ONE PATH AUTHORITY: forge-streams' project map. This host keeps no
#     paths, no binding, nothing of any tool's: a section reads and writes
#     its own tool's files, and takes a path from streams' API, never from
#     here. The host orders the sections, shows which are ready, and
#     decides nothing. All it saves, in ~/.forge_setup.json, is where the
#     window was and which sections were folded.
#   * the same CRASH RULES as the Lens, with the Lens's own plumbing: no
#     timer (forge_hud's heartbeat, only while the window is up), no event
#     filters but the host's, nothing inside a click (later), no disk on
#     Flame's thread (read), and no thread of ours ever calls
#     flame.schedule_idle_event (on_main).
#
# API (what a distro calls):
#
#   import forge_setup                     # guarded; pin the major: "1"
#   forge_setup.register_section(
#       "converge.jobs",       # stable id: "<distro>.<section>"; replaces by id
#       title="Converge",
#       layer="project",       # one of LAYERS
#       state=state,           # (ctx) -> (state, sentence) | None
#       build=build,           # (parent QWidget, ctx) -> QWidget
#       refresh=refresh,       # (widget, ctx) -> None; optional
#       after=("streams.project",))  # ids in the same layer this one follows
#   forge_setup.unregister_section(section_id)
#   forge_setup.update(section_id=None)    # my state changed: ask and redraw
#   forge_setup.open() / close() / toggle() / is_open()
#   forge_setup.read(fn, then, key=None, section=None)   # disk, off Flame's thread
#   forge_setup.later(fn) / on_main(fn) / on_release(widget, fn)
#   forge_setup.button(text, fn, primary=False)          # the family's buttons
#
# state(ctx) is asked on Flame's thread and must NEVER touch disk. It answers
# from what the section last read: ("ready" | "needs" | "unused", one
# sentence), or None while it has nothing yet ("checking…"). When it has
# nothing, or ctx.asked is "first", "project" or "refresh", it starts a
# read() of its own -- one at a time, keyed -- and calls update(id) when the
# read lands. ctx.asked "update" is that call coming back: answer from what
# was read, start nothing.
#
# ctx is the Flame project's name and why it is asked (ASKED), nothing else.
#
# build(parent, ctx) runs the first time the section is opened, not before;
# refresh(widget, ctx) each time the section's state is asked again while it
# is open. The widget sets no colours of its own: the window carries the
# family sheet (forge_lens.FORGE_SS + LENS_SS); button(..., primary=True) is
# the one ember action, the rest grey.
#
# The rail shows one row, "Setup", saying how many sections need you, in the
# tone's colour -- beside the rail's other rows only: it never brings back a
# rail the artist hid (forge_hud >= 1.13's companion). Nothing ever opens
# the window but the artist: FORGE > Project Setup…, and Project Setup… at
# the foot of every rail menu (forge_hud >= 1.12).
# ---------------------------------------------------------------------------

import builtins
import json
import os
import sys
from collections import namedtuple

import forge_lens as _fl

__version__ = "1.0.2"

#: The forge_lens this host's plumbing and chrome need.
LENS_AT_LEAST = (0, 8, 8)


def _version(text):
    try:
        return tuple(int(p) for p in str(text).split(".")[:3])
    except ValueError:
        return (0,)


if _version(getattr(_fl, "__version__", "0")) < LENS_AT_LEAST:
    # a distro's guarded import takes this exactly like absence
    raise ImportError("forge_setup {0} needs forge_lens >= {1}, found {2}".format(
        __version__, ".".join(str(v) for v in LENS_AT_LEAST),
        getattr(_fl, "__version__", "none")))

STATE_PATH = os.path.join(os.path.expanduser("~"), ".forge_setup.json")

#: The layers, in the order the window shows them.
LAYERS = ("site", "user", "project", "job")
LAYER_TITLES = {"site": "SITE", "user": "USER", "project": "PROJECT", "job": "JOBS"}
#: What a section's state() may answer.
STATES = ("ready", "needs", "unused")
#: Why state() and refresh() are asked.
ASKED = ("first", "build", "fold", "update", "project", "refresh")
#: How each state is said, and its tone (forge_lens.TONE).
SAID = {"ready": ("Ready", "good"), "needs": ("Needs you", "warn"),
        "unused": ("Not used", "neutral"), "checking": ("checking…", "neutral"),
        "failed": ("Failed", "bad")}
#: The rail's row id.
RAIL_ID = "setup"
#: The heartbeat client id while the window is up.
LISTEN_ID = "forge_setup"

later = _fl.later
on_main = _fl.on_main
on_release = _fl.on_release

Ctx = namedtuple("Ctx", "project asked")


# --- process-global anchor (survives reloads) -------------------------------

def _anchor():
    held = getattr(builtins, "_forge_setup_state", None)
    if held is None:
        held = {"sections": {}, "order": [], "answers": {}, "failed": {},
                "window": None, "project": None, "seen": False}
        builtins._forge_setup_state = held
    return held


# --- per-user state file: the window's place and folds, nothing else ---------

def _load_state():
    try:
        with builtins.open(STATE_PATH) as fh:
            found = json.load(fh)
        return found if isinstance(found, dict) else {}
    except Exception:
        return {}


def _save_state(**changes):
    state = _load_state()
    state.update(changes)
    try:
        with builtins.open(STATE_PATH, "w") as fh:
            json.dump(state, fh, indent=1, sort_keys=True)
    except Exception as exc:
        _pen("state not saved: {0!r}".format(exc))


def _pen(what):
    try:
        import forge_hud          # noqa: PLC0415
        note = getattr(forge_hud, "pen_note", None)
        if note is not None:
            note("setup", what)
    except Exception:
        pass


def _project():
    """The Flame project's name, or None (outside Flame, or none open). A
    getter on Flame's thread: no disk."""
    try:
        import flame              # noqa: PLC0415
        return str(flame.project.current_project.name)
    except Exception:
        return None


# --- the registry -----------------------------------------------------------

def register_section(section_id, title, layer, state, build, refresh=None, after=()):
    """Add or replace a section. Safe at import time (no Qt is touched); a
    second call with the same id swaps the callbacks, asks its state again
    and rebuilds its widget in an open window."""
    if layer not in LAYERS:
        raise ValueError("layer must be one of {0}, not {1!r}".format(LAYERS, layer))
    st = _anchor()
    if section_id not in st["order"]:
        st["order"].append(section_id)
    st["sections"][section_id] = {
        "title": str(title), "layer": layer, "state": state, "build": build,
        "refresh": refresh, "after": tuple(after or ())}
    st["answers"].pop(section_id, None)
    st["failed"].pop(section_id, None)
    win = st.get("window")
    if win is not None:
        try:
            win.rebuild(section_id)
        except Exception as exc:
            _pen("rebuild failed: {0!r}".format(exc))
    _rail_update()


def unregister_section(section_id):
    st = _anchor()
    st["sections"].pop(section_id, None)
    if section_id in st["order"]:
        st["order"].remove(section_id)
    st["answers"].pop(section_id, None)
    st["failed"].pop(section_id, None)
    win = st.get("window")
    if win is not None:
        try:
            win.restack()
        except Exception as exc:
            _pen("restack failed: {0!r}".format(exc))
    _rail_update()


def sections():
    """The section ids in the window's order: by layer, then each after
    the ones it names in its own layer, else in the order they registered.
    A name in another layer, or not registered, is ignored; a loop is
    broken in registration order."""
    st = _anchor()
    out = []
    for layer in LAYERS:
        left = [s for s in st["order"] if st["sections"][s]["layer"] == layer]
        placed = set()
        while left:
            for sid in left:
                wants = [a for a in st["sections"][sid]["after"] if a in left and a != sid]
                if not wants:
                    break
            else:
                sid = left[0]
            left.remove(sid)
            placed.add(sid)
            out.append(sid)
    return out


def _fail(section_id, what, exc):
    """One line in *section_id*'s frame saying what failed; logged. Never
    stops the window or another section."""
    st = _anchor()
    if section_id not in st["sections"]:
        _pen("{0}: {1} failed: {2!r}".format(section_id, what, exc))
        return
    st["failed"].setdefault(section_id, {})[what] = "{0} failed: {1}".format(what, exc)
    _pen("{0}: {1} failed: {2!r}".format(section_id, what, exc))
    win = st.get("window")
    if win is not None:
        try:
            win.head(section_id)
        except Exception:
            pass


def _cleared(section_id, what):
    failed = _anchor()["failed"].get(section_id)
    if failed:
        failed.pop(what, None)


def _ask(section_id, asked):
    """Ask *section_id*'s state(); keep its answer: {"state", "line"}."""
    st = _anchor()
    sec = st["sections"].get(section_id)
    if sec is None:
        return None
    if not st["seen"]:
        # never asked under a project yet: not under None, or a section
        # files its read where the next ask won't look
        st["project"], st["seen"] = _project(), True
    try:
        said = sec["state"](Ctx(st["project"], asked))
        if said is None:
            answer = {"state": "checking", "line": ""}
        else:
            state, line = said
            if state not in STATES:
                raise ValueError("state {0!r} is not one of {1}".format(state, STATES))
            answer = {"state": state, "line": str(line or "")}
        _cleared(section_id, "state")
    except Exception as exc:
        answer = {"state": "failed", "line": ""}
        _fail(section_id, "state", exc)
    st["answers"][section_id] = answer
    return answer


def answer(section_id):
    """*section_id*'s last answer, {"state", "line"}, asked first if it
    never was. A section that failed anywhere answers "failed"."""
    st = _anchor()
    if section_id not in st["sections"]:
        return None
    got = st["answers"].get(section_id)
    if got is None:
        got = _ask(section_id, "first")
    if st["failed"].get(section_id):
        return {"state": "failed", "line": got.get("line", "")}
    return got


def _project_moved():
    """Ask every section again if the Flame project changed (or was never
    seen). True if it did."""
    st = _anchor()
    now = _project()
    if st["seen"] and now == st["project"]:
        return False
    first = not st["seen"]
    st["project"], st["seen"] = now, True
    if first:
        return False              # nothing was asked under another project
    for sid in sections():
        _ask(sid, "project")
    win = st.get("window")
    if win is not None:
        try:
            win.project_changed()
        except Exception as exc:
            _pen("project change failed: {0!r}".format(exc))
    return True


def update(section_id=None):
    """*section_id*'s state changed (None: every section's): ask state()
    again, redraw it, and the rail's line. Flame's thread."""
    st = _anchor()
    _project_moved()              # a read landing after a project change
    ids = sections() if section_id is None else [section_id]
    win = st.get("window")
    for sid in ids:
        if sid not in st["sections"]:
            continue
        _ask(sid, "update")
        if win is not None:
            try:
                win.refresh_section(sid, "update")
            except Exception as exc:
                _fail(sid, "refresh", exc)
    _rail_update()


def refresh():
    """Every section asked again, to read again (the Refresh button)."""
    st = _anchor()
    _project_moved()
    win = st.get("window")
    for sid in sections():
        _ask(sid, "refresh")
        if win is not None:
            try:
                win.refresh_section(sid, "refresh")
            except Exception as exc:
                _fail(sid, "refresh", exc)
    _rail_update()


def counts():
    """How many sections are in each state: ready, needs, unused, checking,
    failed."""
    out = dict.fromkeys(list(STATES) + ["checking", "failed"], 0)
    for sid in sections():
        got = answer(sid)
        if got is not None:
            out[got["state"]] += 1
    return out


def summary():
    """The rail's line and its tone: (text, tone)."""
    if not _anchor()["order"]:
        return "Nothing to set up", "neutral"
    n = counts()
    parts = []
    if n["needs"]:
        parts.append("{0} need{1} you".format(n["needs"], "s" if n["needs"] == 1 else ""))
    if n["failed"]:
        parts.append("{0} failed".format(n["failed"]))
    if parts:
        return " · ".join(parts), ("bad" if n["failed"] else "warn")
    if n["checking"]:
        return "checking…", "neutral"
    if n["ready"]:
        return "All set", "good"
    return "Nothing to set up", "neutral"


# --- reading -----------------------------------------------------------------

_FAILED = object()


def read(fn, then, key=None, section=None, late=None, wait=_fl.READ_WAIT):
    """*fn* on a worker thread -- file I/O only, never ``flame`` or Qt --
    and *then(result)* on Flame's thread when it returns (forge_lens.read).
    A newer read with the same *key* drops an older one's result. If *fn* or
    *then* raises, *section*'s frame says so and the rail counts it failed;
    the next read that lands clears it."""
    box = {}

    def work():
        try:
            return fn()
        except Exception as exc:            # noqa: BLE001
            box["error"] = exc
            return _FAILED

    def back(result):
        if result is _FAILED:
            _fail(section, "read", box.get("error"))
            _rail_update()
            return
        if section is not None:
            _cleared(section, "read")
        try:
            then(result)
        except Exception as exc:
            _fail(section, "read", exc)
            _rail_update()

    _fl.read(work, back, key=key, late=late, wait=wait)


# --- the rail's one row --------------------------------------------------------

def _hud():
    mod = sys.modules.get("forge_hud")
    if mod is None:
        try:
            import forge_hud as mod  # noqa: PLC0415
        except Exception:
            return None
    if str(getattr(mod, "__version__", "0")).split(".")[0] != "1":
        return None
    return mod


def _rail_row():
    _project_moved()
    text, tone = summary()
    colour = _fl.TONE.get(tone, _fl.DIM)
    return {"html": '<span style="color:{0};">{1}</span>'.format(colour, _fl._escape(text)),
            "dot": colour,
            "tooltip": "Project Setup: " + text}


def _rail_menu(menu, _qt):
    act = menu.addAction("Close Project Setup" if is_open() else "Project Setup…")
    act.triggered.connect(lambda _c=False: later(toggle))
    again = menu.addAction("Read every section again")
    again.triggered.connect(lambda _c=False: later(refresh))


def _rail():
    hud = _hud()
    if hud is None:
        return
    # On by default, but a companion: drawn only beside another row, never
    # bringing back a rail the artist hid [Chris, 2026-12-03]. A rail too
    # old for companions gets the row off by default instead.
    kw = dict(title="Setup", refresh=_rail_row, menu=_rail_menu, tabs=("Timeline", "Batch"))
    try:
        hud.register(RAIL_ID, key=_project, companion=True, default_enabled=True, **kw)
        return
    except TypeError:             # a 1.x before companion=
        pass
    try:
        hud.register(RAIL_ID, key=_project, default_enabled=False, **kw)
    except TypeError:             # a 1.x before key=
        hud.register(RAIL_ID, default_enabled=False, **kw)


def _rail_update():
    hud = sys.modules.get("forge_hud")
    if hud is not None:
        try:
            hud.update()
        except Exception:
            pass


# --- the window's verbs -----------------------------------------------------------

def is_open():
    win = _anchor().get("window")
    try:
        return win is not None and win.isVisible()
    except Exception:
        return False


def open():                         # noqa: A001 - the module's verb
    """Show the window, built if it isn't. Only ever the artist's asking."""
    st = _anchor()
    win = st.get("window")
    if win is None:
        if _Window is None:
            return None             # headless
        _fl._keep_tooltips()
        win = _Window()
        st["window"] = win
    _project_moved()
    win.restack()
    _listen()
    win.show()
    win.raise_()
    return win


def close():
    win = _anchor().get("window")
    if win is not None:
        win.hide()
    _unlisten()


def toggle():
    if is_open():
        close()
        return None
    return open()


def section_open(section_id):
    """Open *section_id* in the window and bring it into view."""
    win = open()
    if win is not None:
        win.unfold(section_id)


def _beat(_tab):
    """forge_hud's heartbeat, while the window is up: the project only."""
    try:
        _project_moved()
    except Exception as exc:
        _pen("beat failed: {0!r}".format(exc))


def _listen():
    hud = _hud()
    if hud is not None and hasattr(hud, "listen"):
        try:
            hud.listen(LISTEN_ID, _beat)
        except Exception:
            pass


def _unlisten():
    hud = sys.modules.get("forge_hud")
    if hud is not None and hasattr(hud, "unlisten"):
        try:
            hud.unlisten(LISTEN_ID)
        except Exception:
            pass


def opener_installed():
    """True: FORGE > Project Setup… is on Flame's main menu (below), and
    Project Setup… is at the foot of every rail menu (forge_hud >= 1.12)."""
    return True


def _open_from_menu(_selection=None):
    later(open)                     # never inside the menu's click


def get_main_menu_custom_ui_actions():
    """Flame's hook: FORGE > Project Setup…, beside the Lens's One Lens…
    (Flame aggregates FORGE across hook files, forge-flame-kb D14)."""
    return [{"name": "FORGE", "hierarchy": [], "actions": [
        {"name": "Project Setup…", "order": 2, "execute": _open_from_menu}]}]


# --- Qt ----------------------------------------------------------------------

QtCore, QtGui, QtWidgets = _fl.QtCore, _fl.QtGui, _fl.QtWidgets

BTN_PRIMARY = (
    "QPushButton { background: #E87E24; color: #1a1a1a; font-weight: bold; "
    "  border: none; border-radius: 3px; padding: 6px 18px; font-size: 12px; }"
    "QPushButton:hover { background: #f09040; }"
    "QPushButton:disabled { background: #3a3f4f; color: #666; }"
)
SETUP_SS = (
    "QLabel#layer { color: %(faint)s; font-size: 10px; font-weight: bold; "
    "  letter-spacing: 2px; }"
    "QLabel#said { font-size: 11px; }"
) % {"faint": _fl.FAINT}


def button(text, fn, primary=False):
    """A family button: grey, or the one ember action. *fn* runs on Flame's
    idle queue, never inside the click."""
    btn = QtWidgets.QPushButton(text)
    btn.setStyleSheet(BTN_PRIMARY if primary else _fl.BTN_QUIET)
    btn.clicked.connect(lambda _c=False: later(fn))
    return btn


def _said_html(got):
    word, tone = SAID.get(got["state"], SAID["checking"])
    colour = _fl.TONE.get(tone, _fl.DIM)
    html = '<span style="color:{0};font-weight:bold;">{1}</span>'.format(
        colour, _fl._escape(word))
    if got.get("line"):
        html += '&nbsp;&nbsp;<span style="color:{0};">{1}</span>'.format(
            _fl.DIM, _fl._escape(got["line"]))
    return html


if QtWidgets is None:
    _Window = None
else:
    class _SectionFrame(QtWidgets.QFrame):
        """One section: its head -- marks, title, what it says -- the line
        saying what failed, and its widget, built when first opened."""

        def __init__(self, win, section_id):
            QtWidgets.QFrame.__init__(self)
            self.setObjectName("area")
            self.setSizePolicy(QtWidgets.QSizePolicy.Preferred, QtWidgets.QSizePolicy.Minimum)
            self.win, self.section_id = win, section_id
            self.content = None
            lay = QtWidgets.QVBoxLayout(self)
            lay.setContentsMargins(0, 6, 0, 6)
            lay.setSpacing(4)
            self._top = QtWidgets.QWidget()
            head = QtWidgets.QHBoxLayout(self._top)
            head.setContentsMargins(0, 0, 0, 0)
            head.setSpacing(4)
            self._marks = {}
            for fold in _fl.FOLDS:
                mark = _fl._FoldMark(fold, False)
                mark.clicked.connect(lambda _c=False, f=fold: self.set_fold(f))
                head.addWidget(mark)
                self._marks[fold] = mark
            self._title = _fl._label("", "areatitle")
            head.addWidget(self._title)
            head.addStretch(1)
            lay.addWidget(self._top)
            on_release(self._top, self.cycle)
            self._said = QtWidgets.QLabel("")
            self._said.setObjectName("said")
            self._said.setTextFormat(QtCore.Qt.RichText)
            _fl._unwide(self._said)
            self._said.setContentsMargins(4, 0, 0, 0)
            lay.addWidget(self._said)
            self._guard = _fl._label("", "guard", wrap=True)
            self._guard.setVisible(False)
            lay.addWidget(self._guard)
            self._body = QtWidgets.QVBoxLayout()
            self._body.setContentsMargins(4, 2, 0, 0)
            lay.addLayout(self._body)
            self.head()
            self.apply_fold()

        @property
        def section(self):
            return _anchor()["sections"].get(self.section_id) or {}

        @property
        def fold(self):
            saved = (_load_state().get("fold") or {}).get(self.section_id)
            if saved in _fl.FOLDS:
                return saved
            # never folded by the artist: open while it needs them
            got = answer(self.section_id) or {}
            return "expanded" if got.get("state") in ("needs", "failed") else "collapsed"

        def set_fold(self, fold):
            folds = _load_state().get("fold") or {}
            folds[self.section_id] = fold
            _save_state(fold=folds)
            self.apply_fold()
            if fold == "expanded":
                self.refresh("fold")

        def cycle(self):
            self.set_fold("collapsed" if self.fold == "expanded" else "expanded")

        def head(self):
            self._title.setText(self.section.get("title", self.section_id).upper())
            got = answer(self.section_id) or {"state": "checking", "line": ""}
            self._said.setText(_said_html(got))
            failed = _anchor()["failed"].get(self.section_id) or {}
            self._guard.setText("\n".join(failed.values()))
            self._guard.setVisible(bool(failed))

        def apply_fold(self):
            fold = self.fold
            for name, mark in self._marks.items():
                mark.current = name == fold
                mark.update()
            if self.content is not None:
                self.content.setVisible(fold == "expanded")

        def ctx(self, asked):
            return Ctx(_anchor()["project"], asked)

        def drop_content(self):
            if self.content is not None:
                self._body.removeWidget(self.content)
                _fl._drop(self.content)
                self.content = None

        def refresh(self, asked):
            """The head again; and the widget, if open: built the first
            time, else refreshed."""
            self.head()
            if self.fold != "expanded":
                return
            sec = self.section
            if self.content is None:
                try:
                    widget = sec["build"](self, self.ctx("build"))
                    _cleared(self.section_id, "build")
                except Exception as exc:
                    _fail(self.section_id, "build", exc)
                    self.head()
                    return
                if widget is None:
                    return
                self.content = widget
                self._body.addWidget(widget)
                asked = "build"
            if sec.get("refresh") is not None:
                try:
                    sec["refresh"](self.content, self.ctx(asked))
                    _cleared(self.section_id, "refresh")
                except Exception as exc:
                    _fail(self.section_id, "refresh", exc)
            self.head()

    class _Window(QtWidgets.QWidget):
        """Project Setup. See the module header."""

        def __init__(self):
            # A tool window, as the Lens is: with Flame, out of every other
            # app's way. Unlike the Lens it takes the keyboard when the
            # artist clicks into it: its sections are forms.
            QtWidgets.QWidget.__init__(self, None, QtCore.Qt.Tool | QtCore.Qt.FramelessWindowHint)
            self.frames, self._layers = {}, []
            self._press = self._offset = None
            self._moved = self._manual = False
            self.setWindowTitle("FORGE — Project Setup")
            self.setObjectName("lenswin")
            self.setAttribute(QtCore.Qt.WA_TranslucentBackground, True)
            self.setStyleSheet(_fl.LENS_SS + _fl.HOST_SS + SETUP_SS)
            self.setMinimumSize(360, 300)
            outer = QtWidgets.QVBoxLayout(self)
            outer.setContentsMargins(14, 12, 14, 14)
            outer.setSpacing(6)
            self._header = QtWidgets.QWidget()
            rows = QtWidgets.QVBoxLayout(self._header)
            rows.setContentsMargins(0, 0, 0, 0)
            rows.setSpacing(2)
            bar = QtWidgets.QHBoxLayout()
            rows.addLayout(bar)
            dots = _fl._Dots()
            bar.addWidget(dots, 0, QtCore.Qt.AlignVCenter)
            bar.addSpacing(4)
            self._header.installEventFilter(_fl._HeaderHover(self._header, dots))
            title = QtWidgets.QLabel(
                '<span style="color:{0};font-weight:bold;">FORGE</span>'
                '&nbsp;<span style="color:{1};">PROJECT SETUP</span>'.format(_fl.EMBER, _fl.DIM))
            title.setTextFormat(QtCore.Qt.RichText)
            bar.addWidget(title, 1)
            again = QtWidgets.QPushButton("Refresh")
            again.setStyleSheet(_fl.BAR_BTN)
            again.setFocusPolicy(QtCore.Qt.NoFocus)
            again.setToolTip("Read every section again")
            again.clicked.connect(lambda _c=False: later(refresh))
            bar.addWidget(again)
            shut = QtWidgets.QPushButton("×")
            shut.setStyleSheet(_fl.BAR_BTN)
            shut.setFocusPolicy(QtCore.Qt.NoFocus)
            shut.setToolTip("Put Project Setup away")
            shut.clicked.connect(lambda _c=False: close())
            bar.addWidget(shut)
            self._subject = _fl._label("", "dim")
            self._subject.setContentsMargins(12, 0, 0, 0)
            rows.addWidget(self._subject)
            outer.addWidget(self._header)
            self.scroll = QtWidgets.QScrollArea()
            self.scroll.setWidgetResizable(True)
            self.scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
            self.scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
            self.scroll.setStyleSheet(
                "QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }")
            self.scroll.viewport().setAutoFillBackground(False)
            self._stack_w = QtWidgets.QWidget()
            self._stack_w.setSizePolicy(QtWidgets.QSizePolicy.Ignored,
                                        QtWidgets.QSizePolicy.Preferred)
            self._stack = QtWidgets.QVBoxLayout(self._stack_w)
            self._stack.setContentsMargins(0, 0, 0, 0)
            self._stack.setSpacing(2)
            self._empty = _fl._label(
                "No setup yet: a FORGE tool adds its own section when it loads.", "dim",
                wrap=True)
            self.scroll.setWidget(self._stack_w)
            outer.addWidget(self.scroll, 1)
            self._grips = [_fl._Grip(self, left=True), _fl._Grip(self, left=False)]
            self.setGeometry(self._placed())

        # -- sections -------------------------------------------------------------

        def restack(self):
            """Every section in order, under its layer's heading: frames kept,
            headings drawn afresh."""
            st = _anchor()
            while self._stack.count():
                item = self._stack.takeAt(0)
                widget = item.widget()
                if widget is not None and widget is not self._empty \
                        and widget not in self.frames.values():
                    _fl._drop(widget)
            for sid in [s for s in self.frames if s not in st["sections"]]:
                _fl._drop(self.frames.pop(sid))
            order = sections()
            self._empty.setVisible(not order)
            self._stack.addWidget(self._empty)
            layer = None
            for sid in order:
                sec = st["sections"][sid]
                if sec["layer"] != layer:
                    layer = sec["layer"]
                    heading = _fl._label(LAYER_TITLES[layer], "layer")
                    heading.setContentsMargins(0, 8 if sid != order[0] else 0, 0, 0)
                    self._stack.addWidget(heading)
                frame = self.frames.get(sid)
                if frame is None:
                    frame = _SectionFrame(self, sid)
                    self.frames[sid] = frame
                self._stack.addWidget(frame)
                frame.show()
                frame.refresh("first" if frame.content is None else "update")
            self._stack.addStretch(1)
            self._said_project()

        def rebuild(self, section_id):
            frame = self.frames.pop(section_id, None)
            if frame is not None:
                frame.drop_content()
                self._stack.removeWidget(frame)
                _fl._drop(frame)
            self.restack()

        def head(self, section_id):
            frame = self.frames.get(section_id)
            if frame is not None:
                frame.head()

        def refresh_section(self, section_id, asked):
            frame = self.frames.get(section_id)
            if frame is not None:
                frame.refresh(asked)

        def project_changed(self):
            self._said_project()
            for frame in self.frames.values():
                frame.refresh("project")

        def unfold(self, section_id):
            frame = self.frames.get(section_id)
            if frame is not None:
                frame.set_fold("expanded")
                self.scroll.ensureWidgetVisible(frame)

        def _said_project(self):
            name = _anchor()["project"]
            self._subject.setText(name if name else "No Flame project open")

        # -- the window: painted, dragged and sized by hand, as the Lens is ----------

        def _placed(self):
            saved = _load_state().get("place")
            if isinstance(saved, list) and len(saved) == 4:
                rect = QtCore.QRect(*[int(v) for v in saved])
                best, most = None, 0
                for s in QtGui.QGuiApplication.screens():
                    a = s.availableGeometry().intersected(rect)
                    if a.width() * a.height() > most:
                        best, most = s.availableGeometry(), a.width() * a.height()
                if best is not None:
                    m = self.minimumSize()
                    return QtCore.QRect(*_fl._kept_on(
                        (rect.x(), rect.y(), rect.width(), rect.height()),
                        (best.x(), best.y(), best.width(), best.height()),
                        (m.width(), m.height())))
            screen = (QtGui.QGuiApplication.screenAt(QtGui.QCursor.pos())
                      or QtGui.QGuiApplication.primaryScreen())
            area = screen.availableGeometry()
            w, h = min(480, area.width()), min(640, area.height())
            return QtCore.QRect(area.left() + (area.width() - w) // 2,
                                area.top() + (area.height() - h) // 4, w, h)

        def remember(self):
            g = self.geometry()
            _save_state(place=[g.x(), g.y(), g.width(), g.height()])

        def showEvent(self, event):                  # noqa: N802
            QtWidgets.QWidget.showEvent(self, event)
            _fl._onto_its_screen(self)

        def hideEvent(self, event):                  # noqa: N802
            self.remember()
            QtWidgets.QWidget.hideEvent(self, event)

        def paintEvent(self, event):                 # noqa: N802
            p = QtGui.QPainter(self)
            p.setRenderHint(QtGui.QPainter.Antialiasing)
            p.setBrush(QtGui.QColor(20, 22, 28, 235))
            p.setPen(QtGui.QPen(QtGui.QColor(58, 63, 79), 1))
            p.drawRoundedRect(self.rect().adjusted(0, 0, -1, -1), 9, 9)

        def resizeEvent(self, event):                # noqa: N802
            QtWidgets.QWidget.resizeEvent(self, event)
            for grip in self._grips:
                grip.move(0 if grip.left else self.width() - grip.width(),
                          self.height() - grip.height())
                grip.raise_()

        def _in_header(self, pos):
            if not self._header.geometry().contains(pos):
                return False
            return not isinstance(self.childAt(pos), QtWidgets.QAbstractButton)

        def mousePressEvent(self, event):            # noqa: N802
            pos = event.position().toPoint()
            if event.button() == QtCore.Qt.LeftButton and self._in_header(pos):
                self._press = event.globalPosition().toPoint()
                self._offset = self._press - self.frameGeometry().topLeft()
                self._moved = self._manual = False
                return
            QtWidgets.QWidget.mousePressEvent(self, event)

        def mouseMoveEvent(self, event):             # noqa: N802
            if self._press is None:
                QtWidgets.QWidget.mouseMoveEvent(self, event)
                return
            here = event.globalPosition().toPoint()
            if not self._moved and (here - self._press).manhattanLength() < 5:
                return
            if not self._moved:
                self._moved = True
                try:
                    handle = self.windowHandle()
                    if handle is not None and handle.startSystemMove():
                        self._press = None
                        return
                except Exception:
                    pass
                self._manual = True
            if self._manual:
                self.move(here - self._offset)

        def mouseReleaseEvent(self, event):          # noqa: N802
            if self._press is None:
                QtWidgets.QWidget.mouseReleaseEvent(self, event)
                return
            self._press = None
            if self._moved:
                self.remember()

        def moveEvent(self, event):                  # noqa: N802
            QtWidgets.QWidget.moveEvent(self, event)
            if self.isVisible():
                _fl._onto_its_screen(self)
                self.remember()                      # a system move sends no release


# --- reload adoption --------------------------------------------------------
# A rescan that reloads this module leaves the previous window running old
# code: close it, and open one with the new code if it was showing. The
# registry (on builtins) carries the sections across; each one's build runs
# again for the new window.

def _adopt_previous():
    st = _anchor()
    old = st.get("window")
    if old is None:
        return
    try:
        was = old.isVisible()
    except Exception:
        was = False
    try:
        old.close()
        old.deleteLater()
    except Exception:
        pass
    st["window"] = None
    if was:
        try:
            later(open)
        except Exception:
            pass


_adopt_previous()
_rail()
