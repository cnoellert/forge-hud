# forge_setup.py
# ---------------------------------------------------------------------------
# FORGE PROJECT SETUP -- one window where each distro registers a *section*
# of setup, as each registers an area into the one Lens (forge_lens). Ruled
# by Chris, 2026-12-03 ("go ahead"), from forge-converge's draft:
#
#   * ONE BLOCK PER TOOL (Chris, 2026-12-03, "All of couriers settings
#     should definitely be in a single place"; group by tool): Tools,
#     Project (streams), Converge, Courier. A section that has parts of
#     several scopes draws each with part(), which says its scope in words:
#       site     "This machine": once per install. Credentials live here,
#                never in project files.
#       user     "You": once per person.
#       project  "This project": once per Flame project.
#       conform  "This conform": a conforming session in streams' one
#                project (Chris, 2026-12-03: "rename everywhere").
#     Until 1.3 the window was split by these LAYERS under SITE / USER /
#     PROJECT / CONFORMS headings. layer= now only orders the blocks: by
#     layer first, then by after=.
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
#       "converge.conforms",   # stable id: "<distro>.<section>"; replaces by id
#       title="Converge",
#       layer="project",       # optional, the default: orders blocks only
#       state=state,           # (ctx) -> (state, sentence) | None
#       build=build,           # (parent QWidget, ctx) -> QWidget
#       refresh=refresh,       # (widget, ctx) -> None; optional
#       after=("streams.project",))  # ids of the same layer this one follows
#   forge_setup.unregister_section(section_id)
#   forge_setup.update(section_id=None)    # my state changed: ask and redraw
#   forge_setup.open() / close() / toggle() / is_open()
#   forge_setup.read(fn, then, key=None, section=None)   # disk, off Flame's thread
#   forge_setup.later(fn) / on_main(fn) / on_release(widget, fn)
#   forge_setup.button(text, fn, primary=False)          # the family's buttons
#   forge_setup.part(parent, "user")  # 1.3+: a part saying its scope ("You");
#                                     # fill part.body (a QVBoxLayout)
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

__version__ = "1.3.0"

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

#: The layers, in the order they place the blocks (1.3: no headings).
LAYERS = ("site", "user", "project", "conform")
#: The headings the window drew up to 1.2; kept for the major, not drawn.
LAYER_TITLES = {"site": "SITE", "user": "USER", "project": "PROJECT",
                "conform": "CONFORMS"}
#: How a part says its scope: part(parent, "site") reads "This machine".
SCOPES = {"site": "This machine", "user": "You", "project": "This project",
          "conform": "This conform"}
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

def register_section(section_id, title, layer="project", state=None, build=None,
                     refresh=None, after=()):
    """Add or replace a section: one tool's block. Safe at import time (no
    Qt is touched); a second call with the same id swaps the callbacks, asks
    its state again and rebuilds its widget in an open window. *layer* only
    orders the blocks (1.3): "project" unless a tool says otherwise."""
    if state is None or build is None:
        raise TypeError("register_section needs state= and build=")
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


def _project_moved(redraw=True):
    """Ask every section again if the Flame project changed (or was never
    seen). True if it did. The rail is redrawn too, unless the caller
    (*redraw* False) draws it itself: asked from open() or the window's
    beat, the answers moved and nothing else would tell the rail."""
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
    if redraw:
        _rail_update()
    return True


def update(section_id=None):
    """*section_id*'s state changed (None: every section's): ask state()
    again, redraw it, and the rail's line. Flame's thread."""
    st = _anchor()
    _project_moved(redraw=False)  # a read landing after a project change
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
    _project_moved(redraw=False)
    win = st.get("window")
    for sid in sections():
        _ask(sid, "refresh")
        if win is not None:
            try:
                win.refresh_section(sid, "refresh")
            except Exception as exc:
                _fail(sid, "refresh", exc)
    _rail_update()


def counts(ask=True):
    """How many sections are in each state: ready, needs, unused, checking,
    failed. *ask* False asks nobody: a section never asked counts as
    checking (the rail's key, every heartbeat)."""
    st = _anchor()
    out = dict.fromkeys(list(STATES) + ["checking", "failed"], 0)
    for sid in sections():
        if ask:
            got = answer(sid)
        elif st["failed"].get(sid):
            got = {"state": "failed"}
        else:
            got = st["answers"].get(sid) or {"state": "checking"}
        if got is not None:
            out[got["state"]] += 1
    return out


def summary(ask=True):
    """The rail's line and its tone: (text, tone). *ask* as counts()."""
    if not _anchor()["order"]:
        return "Nothing to set up", "neutral"
    n = counts(ask)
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


def _rail_key():
    """The Setup row's key: the project, and what the row would say from the
    answers as they stand, asking nobody. forge_hud redraws the row on the
    next heartbeat when it moves, so an answer that changed by any path
    (open(), a section asked first by the window, an update() that landed
    while the rail was hidden) can't leave the row stale: courier saw
    "1 needs you" with two sections needing Chris (2026-12-03)."""
    return _project(), summary(ask=False)


def _rail_row():
    _project_moved(redraw=False)  # drawn right below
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
        hud.register(RAIL_ID, key=_rail_key, companion=True, default_enabled=True, **kw)
        return
    except TypeError:             # a 1.x before companion=
        pass
    try:
        hud.register(RAIL_ID, key=_rail_key, default_enabled=False, **kw)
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
    "QLabel#scope { color: %(faint)s; font-size: 10px; font-weight: bold; }"
) % {"faint": _fl.FAINT}


def button(text, fn, primary=False):
    """A family button: grey, or the one ember action. *fn* runs on Flame's
    idle queue, never inside the click."""
    btn = QtWidgets.QPushButton(text)
    btn.setStyleSheet(BTN_PRIMARY if primary else _fl.BTN_QUIET)
    btn.clicked.connect(lambda _c=False: later(fn))
    return btn


def part(parent, scope):
    """One part of a section's block, saying its *scope* in words: a key of
    SCOPES ("site" reads "This machine", "user" "You", "project" "This
    project", "conform" "This conform"), or words of the section's own.
    Fill ``part.body``, a QVBoxLayout under the scope's line. *parent* is a
    QWidget or a QLayout; a layout gets the part added to it."""
    box = QtWidgets.QWidget(parent if isinstance(parent, QtWidgets.QWidget) else None)
    box.setObjectName("part")
    lay = QtWidgets.QVBoxLayout(box)
    lay.setContentsMargins(0, 4, 0, 2)
    lay.setSpacing(3)
    words = SCOPES.get(scope, str(scope))
    lay.addWidget(_fl._label(words, "scope"))
    box.body = lay
    box.scope = scope
    if isinstance(parent, QtWidgets.QLayout):
        parent.addWidget(box)
    return box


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
            """Every section in order, one block per tool (1.3: no layer
            headings, Chris 2026-12-03): frames kept, gaps drawn afresh."""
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
            for sid in order:
                if sid != order[0]:
                    self._stack.addSpacing(8)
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


# --- the Tools section: forge-hud's own, in the site layer -------------------
# Which FORGE tools this workstation has, at what version against the
# release, and which are switched off [Chris, 2026-12-03: "yes to all three,
# go with (b)"]. Off means absent: a tool switched off registers nothing in
# Flame, from the next Rescan Python Hooks or restart. The section never
# imports a tool -- importing a hook is what registers it -- it reads files
# beside the hooks:
#
#   forge_site.json            the switches, written by the federation
#                              installer and by this section only. A tool is
#                              off only when its "on" is false: no file, a
#                              tool not named, or a file that can't be read
#                              all mean on.
#   forge_installed/<tool>.json  each installer's note: name, version,
#                              commit, source, installed_at, by; and, for a
#                              tool a project can rely on (takes), the rule
#                              that finds what relies on it:
#       "relied_on": {"under": "setups", "glob": "forge_takes/*/current/manifest.json",
#                     "when": {"take_paths": true}, "name": "batch_name",
#                     "says": "Take streams on"}
#                              -- each file the glob finds under the open
#                              Flame project's setups folder whose keys all
#                              equal "when", named by "name" (else its
#                              store's folder). Unreadable files are skipped.
#   forge_release.json         the release the federation installer placed.
#
# Always on: forge-streams (the base) and forge-hud (this ground). A hook
# reads the switch BEFORE it imports its package, and each time it runs (a
# load or a rescan) says what it did:
#       builtins.__dict__.setdefault("_forge_hooks", {})["forge-takes"] = {"on": False}
# Before it marks itself off on a rescan, a hook takes back what an earlier
# load registered -- forge_hud.unregister (>= 1.14) and unlisten,
# forge_lens.unregister_area,
# forge_setup.unregister_section -- so "Off" means absent. The marker is how
# this section tells a switch that has taken effect from one waiting for a
# rescan. A rescan doesn't unload an imported package, so
# without the marker it falls back to "<package> in sys.modules", which only
# a restart clears.

import datetime  # noqa: E402
import getpass  # noqa: E402
import re  # noqa: E402

TOOLS_ID = "forge-hud.tools"
#: The federation's tools, by repo name, in the order the section lists them.
TOOLS = ("forge-streams", "forge-hud", "forge-takes", "forge-converge", "forge-courier")
ALWAYS_ON = ("forge-streams", "forge-hud")
#: The package each tool's hook imports when it is on.
PACKAGES = {"forge-streams": "forge_streams", "forge-hud": "forge_setup",
            "forge-takes": "forge_takes", "forge-converge": "forge_converge",
            "forge-courier": "forge_courier"}
#: forge-hud's three modules, always installed together.
HUD_MODULES = ("forge_hud", "forge_lens", "forge_setup")
SITE_FILE = "forge_site.json"
INSTALLED_DIR = "forge_installed"
RELEASE_FILE = "forge_release.json"
#: Where read_release keeps the release's own name (no tool is called this).
RELEASE_NAME = ""
#: Where the hooks are: beside this file, unless a test says otherwise.
HOOKS_DIR = None
APPLY = "Rescan Python Hooks or restart Flame to apply."
#: What switching a tool off costs, said before (takes) or beside (the rest).
OFF_SAYS = {
    "forge-takes": ("A batch with Take streams on, rendered with takes off, renders "
                    "straight into the delivery clip."),
    "forge-converge": ("Off here: no FORGE > Converge menus, no CONVERGE row, and Publish "
                       "doesn't line up or rebuild converge's edits on this workstation."),
    "forge-courier": "Off here, courier's publish hooks and sends don't run on this workstation.",
}
_VERSION = re.compile(r"""^__version__\s*=\s*["']([^"']+)["']""", re.M)


def hooks_dir():
    return HOOKS_DIR or os.path.dirname(os.path.abspath(__file__))


def _json(path):
    with builtins.open(path) as fh:
        return json.load(fh)


def read_site(folder):
    """The switches: {"tools": {name: {...}}, "error": str | None}. Disk."""
    path = os.path.join(folder, SITE_FILE)
    if not os.path.exists(path):
        return {"tools": {}, "error": None}
    try:
        found = _json(path)
        tools = found.get("tools") if isinstance(found, dict) else None
        if not isinstance(tools, dict):
            raise ValueError("no tools in it")
        return {"tools": tools, "error": None}
    except Exception as exc:
        return {"tools": {}, "error": "{0} can't be read ({1})".format(SITE_FILE, exc)}


def is_on(site, name):
    """Off only when the site file says "on": false for *name*."""
    entry = (site or {}).get("tools", {}).get(name)
    return not (isinstance(entry, dict) and entry.get("on") is False)


def read_notes(folder):
    """Each installer's note, by tool name. Disk."""
    where = os.path.join(folder, INSTALLED_DIR)
    notes = {}
    try:
        names = sorted(os.listdir(where))
    except OSError:
        return notes
    for leaf in names:
        if not leaf.endswith(".json"):
            continue
        try:
            note = _json(os.path.join(where, leaf))
        except Exception:
            continue
        if isinstance(note, dict):
            notes[str(note.get("name") or leaf[:-5])] = note
    return notes


def read_release(folder):
    """{name: {"version", "commit"}} from the release beside the hooks
    (forge-federation's installer writes it after an install), or None. A
    tool's entry may be a version string; the release's own name is under
    RELEASE_NAME. Disk."""
    try:
        found = _json(os.path.join(folder, RELEASE_FILE))
    except Exception:
        return None
    tools = found.get("tools") if isinstance(found, dict) else None
    if not isinstance(tools, dict):
        return None
    out = {RELEASE_NAME: str(found.get("name") or "")}
    for name, entry in tools.items():
        if isinstance(entry, dict):
            out[name] = {"version": entry.get("version"), "commit": entry.get("commit")}
        else:
            out[name] = {"version": str(entry), "commit": None}
    return out


def file_version(path):
    """The ``__version__`` written in a module file, or None. Disk."""
    try:
        with builtins.open(path) as fh:
            found = _VERSION.search(fh.read())
        return found.group(1) if found else None
    except Exception:
        return None


def relied_on(note, places):
    """What relies on a tool in the open project, by its note's rule
    (above): {"items": [names] | None, "says": str}. None items: nothing
    known (no rule, no folder, nothing readable). Disk."""
    spec = (note or {}).get("relied_on")
    if not isinstance(spec, dict) or not spec.get("glob"):
        return None
    says = str(spec.get("says") or "relies on it")
    base = (places or {}).get(spec.get("under") or "setups")
    if not base or not os.path.isdir(base):
        return {"items": None, "says": says}
    import glob as _glob                # noqa: PLC0415
    when = spec.get("when") if isinstance(spec.get("when"), dict) else {}
    out = []
    for found in sorted(_glob.glob(os.path.join(base, spec["glob"]))):
        try:
            data = _json(found)
        except Exception:
            continue
        if isinstance(data, dict) and all(data.get(k) == v for k, v in when.items()):
            out.append(str(data.get(spec.get("name") or "name")
                           or os.path.basename(os.path.dirname(os.path.dirname(found)))))
    return {"items": out, "says": says}


def places_now():
    """The open Flame project's folders a rule may be "under": Flame's
    thread, getters only."""
    out = {}
    try:
        import flame                    # noqa: PLC0415
        project = getattr(flame, "project", None) or getattr(flame, "projects", None)
        setups = project.current_project.setups_folder
        out["setups"] = str(getattr(setups, "get_value", lambda: setups)())
    except Exception:
        pass
    try:
        from forge_streams import api   # noqa: PLC0415 - streams is always on
        root = api.current_root()       # cached by streams: no disk
        if root:
            out["root"] = str(root)
    except Exception:
        pass
    return out


def survey(folder, places=None):
    """Everything the section shows, read from disk: off Flame's thread.
    *places* is places_now(), taken on Flame's thread."""
    notes = read_notes(folder)
    return {"site": read_site(folder), "notes": notes, "release": read_release(folder),
            "hud_files": {m: file_version(os.path.join(folder, m + ".py")) for m in HUD_MODULES},
            "relied": {name: relied_on(note, places) for name, note in notes.items()},
            "places": dict(places or {})}


def loaded_now():
    """Which tools Flame has loaded, and forge-hud's modules' running
    versions. Flame's thread: no disk."""
    running = {}
    for mod in HUD_MODULES:
        found = sys.modules.get(mod)
        running[mod] = getattr(found, "__version__", None) if found is not None else None
    marks = getattr(builtins, "_forge_hooks", None) or {}
    tools = {}
    for name in set(TOOLS) | set(PACKAGES):
        mark = marks.get(name)
        if isinstance(mark, dict) and "on" in mark:
            tools[name] = bool(mark["on"])
        else:
            tools[name] = PACKAGES.get(name, name.replace("-", "_")) in sys.modules
    tools["forge-hud"] = True           # this very module is running
    return {"tools": tools, "hud": running, "marked": set(marks)}


def tool_rows(snap, loaded):
    """One row per tool: known ones in TOOLS' order, then any other a note
    names."""
    notes, release = snap["notes"], snap["release"] or {}
    names = list(TOOLS) + sorted(n for n in notes if n not in TOOLS and n != RELEASE_NAME)
    rows = []
    for name in names:
        note = notes.get(name) or {}
        on = is_on(snap["site"], name) or name in ALWAYS_ON
        is_loaded = loaded["tools"].get(name)
        if is_loaded is None:
            is_loaded = name.replace("-", "_") in sys.modules
        want = release.get(name)
        version, commit = note.get("version"), note.get("commit")
        if name == "forge-hud" and not version:
            version = snap["hud_files"].get("forge_hud")
        differs = bool(want) and (
            (want.get("version") and version and want["version"] != version)
            or (want.get("commit") and commit and not _same_commit(want["commit"], commit)))
        installed = bool(note) or is_loaded or (
            name == "forge-hud" and any(snap["hud_files"].values()))
        stale = []
        if name == "forge-hud":
            stale = [m for m in HUD_MODULES
                     if snap["hud_files"].get(m) and loaded["hud"].get(m)
                     and snap["hud_files"][m] != loaded["hud"][m]]
        pending = installed and (on != is_loaded or bool(stale))
        rows.append({"name": name, "note": bool(note), "installed": installed,
                     "version": version, "commit": commit, "release": want,
                     "differs": bool(differs), "on": on, "switchable": name not in ALWAYS_ON,
                     "loaded": is_loaded, "pending": pending, "stale": stale,
                     "relied": snap["relied"].get(name),
                     "marked": name in loaded.get("marked", ())})
    return rows


def _same_commit(a, b):
    """One commit, however short either is spelled (7 hex or all 40)."""
    a, b = str(a).strip().lower(), str(b).strip().lower()
    n = min(len(a), len(b))
    return n >= 7 and a[:n] == b[:n]


def _names(rows):
    return ", ".join(r["name"] for r in rows)


def tools_said(snap, loaded):
    """The section's (state, sentence)."""
    rows = tool_rows(snap, loaded)
    if snap["site"].get("error"):
        return "needs", snap["site"]["error"] + ": every tool counts as on."
    streams = rows[0]
    if not streams["installed"]:
        return "needs", "forge-streams isn't installed, and every tool rests on it."
    pending = [r for r in rows if r["pending"]]
    if pending:
        return "needs", "{0}: {1}".format(_names(pending), _apply(pending))
    differs = [r for r in rows if r["differs"]]
    if differs:
        return "needs", "{0} differ{1} from the release.".format(
            _names(differs), "s" if len(differs) == 1 else "")
    here = [r for r in rows if r["installed"]]
    off = [r for r in here if not r["on"]]
    line = "{0} tool{1} on".format(len(here) - len(off), "" if len(here) - len(off) == 1 else "s")
    if off:
        line += "; off: " + _names(off)
    return "ready", line + "."


def _apply(rows):
    """What takes a switch into effect: a package already imported, with no
    hook marker to say it stood down, goes only with a restart."""
    if any(r["loaded"] and not r["on"] and not r["marked"] for r in rows):
        return "restart Flame to apply."
    return APPLY[0].lower() + APPLY[1:]


def _now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def write_switch(folder, name, on, by=None, at=None):
    """Switch *name* on or off in forge_site.json, keeping everything else
    in it: written whole to a temp file, then renamed over. Disk, off
    Flame's thread. An unreadable file is not overwritten."""
    if name in ALWAYS_ON:
        raise ValueError("{0} is always on".format(name))
    path = os.path.join(folder, SITE_FILE)
    found = {"forge_site": 1, "tools": {}}
    if os.path.exists(path):
        found = _json(path)             # raises: never write over what we can't read
        if not isinstance(found, dict):
            raise ValueError("{0} isn't an object".format(SITE_FILE))
        found.setdefault("forge_site", 1)
        if not isinstance(found.get("tools"), dict):
            found["tools"] = {}
    entry = dict(found["tools"].get(name) or {})
    entry.update({"on": bool(on), "by": by or getpass.getuser(), "at": at or _now()})
    found["tools"][name] = entry
    temp = "{0}.{1}.tmp".format(path, os.getpid())
    with builtins.open(temp, "w") as fh:
        json.dump(found, fh, indent=1, sort_keys=True)
        fh.write("\n")
    os.replace(temp, path)
    return found


# -- the section's callbacks --------------------------------------------------

_TOOLS = {"snap": None, "project": None, "busy": False, "asking": None, "said": None}


def _tools_read(then=None):
    """A survey, off Flame's thread; the section asked again when it lands."""
    places = places_now()
    folder = hooks_dir()

    def landed(snap):
        _TOOLS["snap"] = snap
        if then is not None:
            then(snap)
        update(TOOLS_ID)

    read(lambda: survey(folder, places), landed, key=TOOLS_ID, section=TOOLS_ID)


def _tools_state(ctx):
    if ctx.asked != "update" and (_TOOLS["snap"] is None or ctx.asked in
                                  ("first", "project", "refresh")
                                  or _TOOLS["project"] != ctx.project):
        _TOOLS["project"] = ctx.project
        _tools_read()
    if _TOOLS["snap"] is None:
        return None
    return tools_said(_TOOLS["snap"], loaded_now())


def _switch(name, on):
    """Write the switch, off Flame's thread, then read everything again."""
    if _TOOLS["busy"]:
        return
    _TOOLS["busy"], _TOOLS["asking"] = True, None
    folder = hooks_dir()
    places = places_now()

    def work():
        try:
            write_switch(folder, name, on)
        finally:
            _TOOLS["busy"] = False
        return survey(folder, places)

    def landed(snap):
        _TOOLS["snap"] = snap
        _TOOLS["said"] = name
        update(TOOLS_ID)

    _TOOLS["busy"] = True
    read(work, landed, key=TOOLS_ID, section=TOOLS_ID)
    update(TOOLS_ID)


def _turn(name, on):
    """A switch clicked: takes asks first (Chris's (b)); the rest switch."""
    if not on and name == "forge-takes":
        _TOOLS["asking"] = name
        update(TOOLS_ID)
        return
    _switch(name, on)


def _keep(name):
    _TOOLS["asking"] = None
    update(TOOLS_ID)


def _confirm_text(row, project):
    found = row.get("relied") or {}
    relied, says = found.get("items"), found.get("says") or "Take streams on"
    where = "In {0}".format(project) if project else "In the open project"
    if relied:
        named = ", ".join(relied[:6]) + (" and {0} more".format(len(relied) - 6)
                                        if len(relied) > 6 else "")
        first = "{0}, {1} ha{2} {3}: {4}.".format(
            where, "this batch" if len(relied) == 1 else "these batches",
            "s" if len(relied) == 1 else "ve", says, named)
    elif relied is None:
        first = "{0}, which batches have {1} isn't known here.".format(where, says)
    else:
        first = "{0}, no batch has {1}.".format(where, says)
    return " ".join([
        "Turn takes off on this workstation?", first, OFF_SAYS["forge-takes"],
        "Other projects on this workstation may rely on takes too.",
        "Restart Flame to apply."])


def _version_text(row):
    if not row["installed"]:
        return "not installed"
    parts = [row["version"] or "version unknown"]
    if row["commit"]:
        parts.append(str(row["commit"])[:7])
    if not row["note"] and row["name"] != "forge-hud":
        parts.append("no installer note")
    return " · ".join(parts)


def _status_text(row):
    if not row["installed"]:
        return "", "neutral"
    if not row["switchable"]:
        word = "Always on"
    else:
        word = "On" if row["on"] else "Off"
    if row["pending"]:
        if row["stale"]:
            return "Newer files: " + APPLY, "warn"
        if row["loaded"] and not row["on"] and not row["marked"]:
            return word + " after a restart", "warn"
        return word + " after a rescan", "warn"
    return word, ("good" if row["on"] else "neutral")


if QtWidgets is None:
    def _tools_build(parent, ctx):
        return None
else:
    def _tools_build(parent, ctx):
        w = QtWidgets.QWidget(parent)
        w.grid = QtWidgets.QVBoxLayout(w)
        w.grid.setContentsMargins(0, 0, 0, 0)
        w.grid.setSpacing(6)
        _tools_draw(w, ctx)
        return w

    def _tools_draw(w, ctx):
        while w.grid.count():
            item = w.grid.takeAt(0)
            if item.widget() is not None:
                _fl._drop(item.widget())
            elif item.layout() is not None:
                _clear_layout(item.layout())
        snap = _TOOLS["snap"]
        if snap is None:
            w.grid.addWidget(_fl._label("checking…", "dim"))
            return
        loaded = loaded_now()
        for row in tool_rows(snap, loaded):
            w.grid.addWidget(_tool_row(row, ctx))
        if snap["release"] is None:
            w.grid.addWidget(_fl._label("No release beside the hooks: versions aren't checked.",
                                        "faint", wrap=True))
        elif snap["release"].get(RELEASE_NAME):
            w.grid.addWidget(_fl._label("Release " + snap["release"][RELEASE_NAME], "faint"))

    def _clear_layout(lay):
        while lay.count():
            item = lay.takeAt(0)
            if item.widget() is not None:
                _fl._drop(item.widget())
            elif item.layout() is not None:
                _clear_layout(item.layout())

    def _tool_row(row, ctx):
        box = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        top = QtWidgets.QHBoxLayout()
        top.setSpacing(8)
        name = _fl._label(row["name"], "name")
        top.addWidget(name)
        version = _fl._label(_version_text(row), "mono")
        top.addWidget(version, 1)
        word, tone = _status_text(row)
        status = QtWidgets.QLabel('<span style="color:{0};">{1}</span>'.format(
            _fl.TONE.get(tone, _fl.DIM), _fl._escape(word)))
        status.setObjectName("said")
        status.setTextFormat(QtCore.Qt.RichText)
        top.addWidget(status)
        if row["switchable"] and row["installed"]:
            flip = button("Turn off" if row["on"] else "Turn on",
                          lambda n=row["name"], on=not row["on"]: _turn(n, on))
            flip.setEnabled(not _TOOLS["busy"] and _TOOLS["asking"] is None)
            top.addWidget(flip)
        lay.addLayout(top)
        if row["differs"]:
            want = row["release"] or {}
            lay.addWidget(_fl._label("The release has {0}.".format(
                " · ".join(str(v)[:7] if k == "commit" else str(v)
                           for k, v in (("version", want.get("version")),
                                        ("commit", want.get("commit"))) if v)), "amber"))
        if row["switchable"] and not row["on"] and row["name"] in OFF_SAYS \
                and row["name"] != "forge-takes":
            lay.addWidget(_fl._unwide(_fl._label(OFF_SAYS[row["name"]], "amber")))
        if _TOOLS["asking"] == row["name"]:
            ask = _fl._unwide(_fl._label(_confirm_text(row, ctx.project), "amber"))
            lay.addWidget(ask)
            buttons = QtWidgets.QHBoxLayout()
            buttons.addStretch(1)
            buttons.addWidget(button("Keep it on", lambda n=row["name"]: _keep(n)))
            buttons.addWidget(button("Turn takes off", lambda n=row["name"]: _switch(n, False),
                                     primary=True))
            lay.addLayout(buttons)
        return box


def _tools_refresh(widget, ctx):
    if widget is not None and QtWidgets is not None:
        _tools_draw(widget, ctx)


register_section(TOOLS_ID, "Tools", "site", _tools_state, _tools_build, _tools_refresh)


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
