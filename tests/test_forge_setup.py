"""forge_setup without Qt: the registry, the order, the states, the rail's
line, the project following and the off-thread read. ``pytest tests``."""

import builtins
import os
import sys
import threading
import types

import pytest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)

import forge_lens as fl  # noqa: E402
import forge_setup as fs  # noqa: E402


@pytest.fixture(autouse=True)
def clean_state(tmp_path, monkeypatch):
    monkeypatch.setattr(fs, "STATE_PATH", str(tmp_path / "setup.json"))
    monkeypatch.setattr(fl, "STATE_PATH", str(tmp_path / "lens.json"))
    monkeypatch.delattr(builtins, "_forge_setup_state", raising=False)
    monkeypatch.delattr(builtins, "_forge_lens_state", raising=False)
    sys.modules.pop("flame", None)
    yield
    sys.modules.pop("flame", None)


def flame_on(project):
    """A flame module whose current project is *project*."""
    mod = types.ModuleType("flame")
    mod.project = types.SimpleNamespace(
        current_project=types.SimpleNamespace(name=project))
    sys.modules["flame"] = mod
    return mod


class Section(object):
    """A section as a distro writes one: answers from what it read, reads
    when it has nothing or is asked to read again."""

    def __init__(self, said=None):
        self.said = said
        self.asked = []
        self.reads = 0

    def state(self, ctx):
        self.asked.append(ctx)
        if ctx.asked in ("first", "project", "refresh"):
            self.reads += 1
        return self.said

    def build(self, parent, ctx):
        return None


def reg(sid, layer="project", said=None, after=()):
    sec = Section(said)
    fs.register_section(sid, sid.title(), layer, sec.state, sec.build, after=after)
    return sec


def test_version_is_one():
    assert fs.__version__.split(".")[0] == "1"


def test_layers_in_order():
    assert fs.LAYERS == ("site", "user", "project", "conform")


def test_unknown_layer_refused():
    with pytest.raises(ValueError):
        fs.register_section("x.y", "X", "shot", lambda c: None, lambda p, c: None)


def test_order_by_layer_then_after():
    reg("converge.conforms", "project", after=("streams.project",))
    reg("courier.site", "site")
    reg("streams.project", "project")
    reg("courier.user", "user")
    reg("converge.conform", "conform")
    assert fs.sections() == ["courier.site", "courier.user", "streams.project",
                             "converge.conforms", "converge.conform"]


def test_after_in_another_layer_or_missing_ignored():
    reg("b", "project", after=("a", "nobody"))
    reg("a", "site")
    assert fs.sections() == ["a", "b"]


def test_after_loop_broken_in_registration_order():
    reg("a", after=("b",))
    reg("b", after=("a",))
    assert fs.sections() == ["a", "b"]


def test_reregister_replaces_and_asks_again():
    first = reg("streams.project", said=("needs", "Bind a project folder."))
    assert fs.answer("streams.project")["state"] == "needs"
    second = reg("streams.project", said=("ready", "Bound."))
    assert fs.sections() == ["streams.project"]
    assert fs.answer("streams.project") == {"state": "ready", "line": "Bound."}
    assert [c.asked for c in first.asked] == ["first"]
    assert [c.asked for c in second.asked] == ["first"]


def test_unregister():
    reg("a")
    fs.unregister_section("a")
    assert fs.sections() == []
    assert fs.answer("a") is None


def test_none_is_checking():
    reg("a", said=None)
    assert fs.answer("a") == {"state": "checking", "line": ""}


def test_bad_answer_fails_the_section_only():
    reg("a", said=("done", "?"))
    reg("b", said=("ready", "ok"))
    assert fs.answer("a")["state"] == "failed"
    assert "state failed" in fs._anchor()["failed"]["a"]["state"]
    assert fs.answer("b")["state"] == "ready"


def test_raising_state_fails_then_clears():
    calls = []

    def state(ctx):
        calls.append(ctx.asked)
        if len(calls) == 1:
            raise RuntimeError("no disk")
        return ("ready", "")
    fs.register_section("a", "A", "site", state, lambda p, c: None)
    assert fs.answer("a")["state"] == "failed"
    fs.update("a")
    assert fs.answer("a")["state"] == "ready"


def test_answer_asks_once():
    sec = reg("a", said=("ready", ""))
    for _ in range(3):
        fs.answer("a")
        fs.counts()
        fs.summary()
    assert [c.asked for c in sec.asked] == ["first"]


def test_update_asks_update_and_reads_nothing():
    sec = reg("a", said=None)
    fs.answer("a")
    sec.said = ("needs", "Link a Frame.io project.")
    fs.update("a")
    assert [c.asked for c in sec.asked] == ["first", "update"]
    assert sec.reads == 1
    assert fs.answer("a")["line"] == "Link a Frame.io project."


def test_refresh_asks_everyone_to_read_again():
    a, b = reg("a", said=("ready", "")), reg("b", said=("unused", ""))
    fs.counts()
    fs.refresh()
    assert [c.asked for c in a.asked] == ["first", "refresh"]
    assert [c.asked for c in b.asked] == ["first", "refresh"]


def test_ctx_is_project_and_asked_only():
    flame_on("WinterSales")
    sec = reg("a", said=("ready", ""))
    fs._project_moved()
    fs.answer("a")
    assert sec.asked[-1] == fs.Ctx("WinterSales", "first")
    assert fs.Ctx._fields == ("project", "asked")


def test_project_change_asks_everyone():
    flame_on("One")
    sec = reg("a", said=("ready", ""))
    fs._project_moved()
    fs.answer("a")
    assert fs._project_moved() is False
    flame_on("Two")
    assert fs._project_moved() is True
    assert sec.asked[-1] == fs.Ctx("Two", "project")


def test_summary_words_and_tones():
    assert fs.summary() == ("Nothing to set up", "neutral")
    reg("a", said=("unused", ""))
    assert fs.summary() == ("Nothing to set up", "neutral")
    reg("b", said=("ready", ""))
    assert fs.summary() == ("All set", "good")
    reg("c", said=None)
    assert fs.summary() == ("checking…", "neutral")
    reg("d", said=("needs", ""))
    assert fs.summary() == ("1 needs you", "warn")
    reg("e", said=("needs", ""))
    assert fs.summary() == ("2 need you", "warn")
    reg("f", said=("bogus", ""))
    assert fs.summary() == ("2 need you · 1 failed", "bad")


def test_rail_row_coloured_by_tone():
    reg("a", said=("needs", ""))
    row = fs._rail_row()
    assert fl.AMBER in row["html"] and "1 needs you" in row["html"]
    assert row["dot"] == fl.AMBER


def test_read_lands_and_clears_a_failed_read():
    reg("a", said=None)
    landed = threading.Event()
    got = []
    fs._anchor()["failed"]["a"] = {"read": "read failed: earlier"}

    def then(result):
        got.append(result)
        landed.set()
    fs.read(lambda: 42, then, key="a", section="a")
    assert landed.wait(5)
    assert got == [42]
    assert "read" not in fs._anchor()["failed"]["a"]


def test_read_that_raises_fails_its_section():
    reg("a", said=None)
    fs.read(lambda: 1 / 0, lambda r: None, section="a")
    for _ in range(100):
        if fs._anchor()["failed"].get("a"):
            break
        threading.Event().wait(0.02)
    assert "division by zero" in fs._anchor()["failed"]["a"]["read"]
    assert fs.answer("a")["state"] == "failed"


def test_main_menu_entry():
    menu = fs.get_main_menu_custom_ui_actions()
    assert menu[0]["name"] == "FORGE"
    assert menu[0]["actions"][0]["name"] == "Project Setup…"


def test_open_headless_is_none():
    if fs._Window is None:
        assert fs.open() is None


def test_the_rail_finds_setup():
    import forge_hud
    assert forge_hud.__version__ == "1.14.3"
    assert forge_hud._setup() is fs


def test_the_rail_row_is_registered():
    import forge_hud
    fs._rail()
    sec = forge_hud._anchor()["sections"][fs.RAIL_ID]
    assert sec["title"] == "Setup" and sec["key"] is fs._rail_key


def test_first_ask_is_under_the_flame_project_not_none():
    """converge.conforms filed its read under the project it was asked with: an
    answer() before the host had looked at Flame asked under None."""
    flame_on("WinterSales")
    sec = reg("a", said=None)
    fs.answer("a")
    assert sec.asked[0] == fs.Ctx("WinterSales", "first")
    assert fs._project_moved() is False         # seen, and the same


def test_update_after_a_project_change_asks_everyone():
    flame_on("One")
    sec = reg("a", said=("ready", ""))
    fs.answer("a")
    flame_on("Two")
    fs.update("a")
    assert [c for c in sec.asked if c.asked == "project"] == [fs.Ctx("Two", "project")]
    assert sec.asked[-1] == fs.Ctx("Two", "update")


def test_the_setup_row_is_a_companion():
    import forge_hud
    fs._rail()
    sec = forge_hud._anchor()["sections"][fs.RAIL_ID]
    assert sec["companion"] is True and sec["default"] is True


def test_a_companion_alone_never_brings_the_rail_up(monkeypatch):
    """Chris, 2026-12-03: the Setup row is on by default, but a rail the
    artist hid stays hidden."""
    import forge_hud
    monkeypatch.setattr(forge_hud, "STATE_PATH", str(fs.STATE_PATH) + ".hud")
    st = forge_hud._anchor()
    made = []
    monkeypatch.setattr(forge_hud, "_make_dock", lambda: made.append(1) or (_ for _ in ()).throw(
        RuntimeError("no Qt here")))
    saved = dict(st["sections"]), list(st["order"])
    try:
        st["sections"].clear()
        del st["order"][:]
        fs._rail()
        forge_hud.ensure()
        assert made == []                       # the companion alone: no rail
        forge_hud.register("streams", "Streams", lambda: {}, lambda m, q: None,
                           default_enabled=True, tabs=("Timeline",))
        forge_hud.ensure()
        assert made == [1]                      # a leading row: the rail comes
        forge_hud.hide("streams")
        assert not forge_hud._leads("streams") and not forge_hud._leads(fs.RAIL_ID)
    finally:
        st["sections"].clear()
        st["sections"].update(saved[0])
        st["order"][:] = saved[1]


def test_a_switched_off_tool_takes_its_row_back():
    """forge-takes, 2026-12-03: after a switch-off and a rescan its hook
    registers nothing, but the row an earlier load made stayed until a
    restart. unregister() takes it back; unknown ids are a no-op."""
    import forge_hud
    forge_hud.register("takes_t", "Take", lambda: {}, lambda m, q: None, default_enabled=True)
    assert "takes_t" in forge_hud._anchor()["order"]
    forge_hud.unregister("takes_t")
    assert "takes_t" not in forge_hud._anchor()["order"]
    assert "takes_t" not in forge_hud._anchor()["sections"]
    forge_hud.unregister("never_there")


def test_the_old_job_layer_is_gone():
    """Renamed conform with converge (Chris, 2026-12-03): no layer says job."""
    assert fs.LAYER_TITLES["conform"] == "CONFORMS"
    with pytest.raises(ValueError):
        fs.register_section("x.y", "X", "job", lambda c: None, lambda p, c: None)


# --- the rail's row can't go stale (courier, 2026-12-03: "1 needs you" with
# two sections needing Chris) ----------------------------------------------------

def test_the_rail_key_follows_the_answers_and_asks_nobody():
    flame_on("forge_takes_2027")
    user = reg("courier.user", "user", said=("needs", "sign in"))
    proj = reg("courier.project", said=None)
    fs.counts()                                   # the rail's first draw
    before = fs._rail_key()
    assert before == ("forge_takes_2027", ("1 needs you", "warn"))
    asked = len(user.asked) + len(proj.asked)
    proj.said = ("needs", "link Frame.io")
    fs._ask("courier.project", "project")         # moved by a path with no update()
    assert fs._rail_key() == ("forge_takes_2027", ("2 need you", "warn"))
    fs._rail_key()
    assert len(user.asked) + len(proj.asked) == asked + 1   # only the _ask above


def test_a_section_never_asked_reads_checking_in_the_key():
    reg("a", said=("needs", "x"))
    assert fs._rail_key()[1] == ("checking…", "neutral")
    assert fs._anchor()["answers"] == {}          # the key asked nobody


def test_a_project_change_seen_by_the_window_redraws_the_rail(monkeypatch):
    drawn = []
    monkeypatch.setattr(fs, "_rail_update", lambda: drawn.append(1))
    flame_on("one")
    reg("a", said=("ready", "ok"))
    fs.answer("a")
    del drawn[:]                                  # registering drew it
    flame_on("two")
    fs._beat("Timeline")                          # the window's heartbeat
    assert drawn == [1]
    flame_on("three")
    fs._rail_row()                                # the rail draws itself
    assert drawn == [1]


# --- one block per tool (Chris, 2026-12-03) -----------------------------------------

def test_blocks_order_tools_project_converge_courier_whatever_loads_first():
    reg("courier.setup", after=("streams.project", "converge.conforms"))
    reg("converge.conforms", after=("streams.project",))
    reg("streams.project")
    reg("forge-hud.tools", "site")
    assert fs.sections() == ["forge-hud.tools", "streams.project",
                             "converge.conforms", "courier.setup"]


def test_a_missing_after_is_ignored():
    reg("courier.setup", after=("streams.project", "converge.conforms"))
    reg("streams.project")
    assert fs.sections() == ["streams.project", "courier.setup"]


def test_layer_is_optional_and_project_by_default():
    sec = Section(("ready", "ok"))
    fs.register_section("courier.setup", "Courier", state=sec.state, build=sec.build)
    assert fs._anchor()["sections"]["courier.setup"]["layer"] == "project"
    with pytest.raises(TypeError):
        fs.register_section("x.y", "X")


def test_one_section_counts_once_whatever_its_parts():
    reg("courier.setup", said=("needs", "sign in to Frame.io"))
    reg("streams.project", said=("ready", "bound"))
    assert fs.summary() == ("1 needs you", "warn")


def test_scopes_in_words():
    assert fs.SCOPES == {"site": "This machine", "user": "You",
                         "project": "This project", "conform": "This conform"}
