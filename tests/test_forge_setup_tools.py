"""forge_setup's Tools section without Qt: the site switches, the installers'
notes, the release, what relies on takes, and what the section says."""

import builtins
import json
import os
import sys

import pytest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)

import forge_setup as fs  # noqa: E402

TAKES_RULE = {"under": "setups", "glob": "forge_takes/*/current/manifest.json",
              "when": {"take_paths": True}, "name": "batch_name", "says": "Take streams on"}


@pytest.fixture(autouse=True)
def hooks(tmp_path, monkeypatch):
    monkeypatch.setattr(fs, "HOOKS_DIR", str(tmp_path))
    monkeypatch.delattr(builtins, "_forge_hooks", raising=False)
    for pkg in ("forge_takes", "forge_converge", "forge_courier", "forge_streams"):
        monkeypatch.delitem(sys.modules, pkg, raising=False)
    return tmp_path


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        json.dump(data, fh)


def note(hooks, name, **kw):
    write(os.path.join(hooks, fs.INSTALLED_DIR, name + ".json"),
          dict({"forge_installed": 1, "name": name, "version": "1.0.0"}, **kw))


def loaded(**tools):
    """A loaded_now() with *tools* (by repo name) loaded."""
    out = {name: False for name in fs.TOOLS}
    out["forge-hud"] = True
    out.update({k.replace("_", "-"): v for k, v in tools.items()})
    return {"tools": out, "hud": {m: None for m in fs.HUD_MODULES}, "marked": set()}


def row(rows, name):
    return next(r for r in rows if r["name"] == name)


# --- the site file -------------------------------------------------------------

def test_no_site_file_means_everything_on(hooks):
    site = fs.read_site(str(hooks))
    assert site == {"tools": {}, "error": None}
    assert all(fs.is_on(site, t) for t in fs.TOOLS)


def test_off_only_when_on_is_false(hooks):
    write(os.path.join(hooks, fs.SITE_FILE),
          {"forge_site": 1, "tools": {"forge-takes": {"on": False},
                                      "forge-courier": {"on": "no"}}})
    site = fs.read_site(str(hooks))
    assert not fs.is_on(site, "forge-takes")
    assert fs.is_on(site, "forge-courier")         # not False: on
    assert fs.is_on(site, "forge-converge")        # not named: on


def test_unreadable_site_file_means_on_and_says_so(hooks):
    with open(os.path.join(hooks, fs.SITE_FILE), "w") as fh:
        fh.write("{nope")
    site = fs.read_site(str(hooks))
    assert site["error"] and fs.is_on(site, "forge-takes")
    note(str(hooks), "forge-streams")
    state, line = fs.tools_said(fs.survey(str(hooks)), loaded(forge_streams=True))
    assert state == "needs" and "every tool counts as on" in line


def test_write_switch_keeps_the_rest_and_is_atomic(hooks):
    path = os.path.join(hooks, fs.SITE_FILE)
    write(path, {"forge_site": 1, "other": "kept",
                 "tools": {"forge-courier": {"on": False, "by": "x", "at": "then"}}})
    fs.write_switch(str(hooks), "forge-takes", False, by="cnoellert", at="now")
    found = json.load(open(path))
    assert found["other"] == "kept"
    assert found["tools"]["forge-courier"]["on"] is False
    assert found["tools"]["forge-takes"] == {"on": False, "by": "cnoellert", "at": "now"}
    assert [f for f in os.listdir(hooks) if f.endswith(".tmp")] == []


def test_write_switch_never_over_an_unreadable_file(hooks):
    path = os.path.join(hooks, fs.SITE_FILE)
    with open(path, "w") as fh:
        fh.write("{nope")
    with pytest.raises(ValueError):
        fs.write_switch(str(hooks), "forge-takes", False)
    assert open(path).read() == "{nope"


def test_always_on_tools_cannot_be_switched(hooks):
    for name in fs.ALWAYS_ON:
        with pytest.raises(ValueError):
            fs.write_switch(str(hooks), name, False)


# --- notes, release, versions -----------------------------------------------------

def test_notes_by_name(hooks):
    note(str(hooks), "forge-takes", commit="abc1234")
    notes = fs.read_notes(str(hooks))
    assert notes["forge-takes"]["commit"] == "abc1234"


def test_file_version_reads_the_text_never_imports(hooks):
    path = os.path.join(hooks, "forge_hud.py")
    with open(path, "w") as fh:
        fh.write('raise SystemExit("imported!")\n__version__ = "1.13.0"\n')
    assert fs.file_version(path) == "1.13.0"


def test_release_differs(hooks):
    note(str(hooks), "forge-streams")
    note(str(hooks), "forge-takes", version="2.1.0", commit="aaaaaaa")
    write(os.path.join(hooks, fs.RELEASE_FILE),
          {"tools": {"forge-takes": {"version": "2.2.0"}, "forge-streams": "1.0.0"}})
    snap = fs.survey(str(hooks))
    rows = fs.tool_rows(snap, loaded(forge_streams=True, forge_takes=True))
    assert row(rows, "forge-takes")["differs"] and not row(rows, "forge-streams")["differs"]
    state, line = fs.tools_said(snap, loaded(forge_streams=True, forge_takes=True))
    assert state == "needs" and line == "forge-takes differs from the release."


def test_streams_missing_needs_you(hooks):
    state, line = fs.tools_said(fs.survey(str(hooks)), loaded())
    assert state == "needs" and "forge-streams" in line


def test_all_on_is_ready(hooks):
    for name in ("forge-streams", "forge-takes", "forge-converge"):
        note(str(hooks), name)
    snap = fs.survey(str(hooks))
    state, line = fs.tools_said(snap, loaded(forge_streams=True, forge_takes=True,
                                             forge_converge=True))
    assert (state, line) == ("ready", "4 tools on.")       # with forge-hud


# --- a switch, before and after it takes effect -------------------------------------

def test_switched_off_still_loaded_waits_for_a_restart(hooks):
    note(str(hooks), "forge-streams")
    note(str(hooks), "forge-takes")
    fs.write_switch(str(hooks), "forge-takes", False)
    snap = fs.survey(str(hooks))
    now = loaded(forge_streams=True, forge_takes=True)     # no marker: still imported
    takes = row(fs.tool_rows(snap, now), "forge-takes")
    assert takes["pending"] and fs._status_text(takes) == ("Off after a restart", "warn")
    assert fs.tools_said(snap, now) == ("needs", "forge-takes: restart Flame to apply.")


def test_the_hooks_marker_says_a_rescan_took(hooks):
    note(str(hooks), "forge-streams")
    note(str(hooks), "forge-takes")
    fs.write_switch(str(hooks), "forge-takes", False)
    sys.modules["forge_takes"] = object()                # a rescan didn't unload it
    builtins._forge_hooks = {"forge-takes": {"on": False}}
    sys.modules["forge_streams"] = object()
    snap = fs.survey(str(hooks))
    now = fs.loaded_now()
    takes = row(fs.tool_rows(snap, now), "forge-takes")
    assert not takes["pending"] and fs._status_text(takes) == ("Off", "neutral")
    assert fs.tools_said(snap, now) == ("ready", "2 tools on; off: forge-takes.")


def test_switched_on_not_yet_loaded_waits_for_a_rescan(hooks):
    note(str(hooks), "forge-streams")
    note(str(hooks), "forge-courier")
    snap = fs.survey(str(hooks))
    courier = row(fs.tool_rows(snap, loaded(forge_streams=True)), "forge-courier")
    assert courier["pending"] and fs._status_text(courier) == ("On after a rescan", "warn")


def test_newer_hud_files_than_running(hooks):
    note(str(hooks), "forge-streams")
    with open(os.path.join(hooks, "forge_hud.py"), "w") as fh:
        fh.write('__version__ = "1.13.0"\n')
    now = loaded(forge_streams=True)
    now["hud"]["forge_hud"] = "1.11.0"
    hud = row(fs.tool_rows(fs.survey(str(hooks)), now), "forge-hud")
    assert hud["stale"] == ["forge_hud"] and hud["pending"]


# --- what relies on takes ------------------------------------------------------------

def store(setups, batch, **manifest):
    write(os.path.join(setups, "forge_takes", batch, "current", "manifest.json"), manifest)


def test_relied_on_by_takes_rule(tmp_path):
    setups = str(tmp_path / "setups")
    store(setups, "b1", take_paths=True, batch_name="test01_010_comp")
    store(setups, "b2", take_paths=False, batch_name="off")
    store(setups, "b3", take_paths=True)                       # no name: its folder
    write(os.path.join(setups, "forge_takes", "_timeline", "x", "current", "manifest.json"),
          {"take_paths": True, "batch_name": "timeline"})      # one level deeper: not batch
    with open(os.path.join(setups, "forge_takes", "b2", "current", "manifest.json"), "a") as fh:
        fh.write("garbage")                                    # unreadable: skipped
    got = fs.relied_on({"relied_on": TAKES_RULE}, {"setups": setups})
    assert got == {"items": ["test01_010_comp", "b3"], "says": "Take streams on"}


def test_relied_on_nothing_known(tmp_path):
    assert fs.relied_on({}, {"setups": str(tmp_path)}) is None
    assert fs.relied_on({"relied_on": TAKES_RULE}, {})["items"] is None


def test_confirm_names_the_batches_and_other_projects():
    found = {"relied": {"items": ["test01_010_comp"], "says": "Take streams on"}}
    text = fs._confirm_text(found, "forge_takes_2027")
    assert "In forge_takes_2027, this batch has Take streams on: test01_010_comp." in text
    assert "Other projects on this workstation may rely on takes too." in text
    none = fs._confirm_text({"relied": {"items": None, "says": "Take streams on"}}, None)
    assert "isn't known here" in none and "Other projects" in none


def test_takes_asks_first_the_rest_switch(hooks, monkeypatch):
    switched = []
    monkeypatch.setattr(fs, "_switch", lambda n, on: switched.append((n, on)))
    monkeypatch.setattr(fs, "update", lambda sid=None: None)
    fs._TOOLS["asking"] = None
    fs._turn("forge-takes", False)
    assert fs._TOOLS["asking"] == "forge-takes" and switched == []
    fs._keep("forge-takes")
    assert fs._TOOLS["asking"] is None
    fs._turn("forge-courier", False)
    fs._turn("forge-takes", True)
    assert switched == [("forge-courier", False), ("forge-takes", True)]


def test_tools_section_is_registered_in_the_site_layer():
    import importlib
    importlib.reload(fs)
    sec = fs._anchor()["sections"][fs.TOOLS_ID]
    assert sec["layer"] == "site" and sec["title"] == "Tools"


def test_release_as_the_federation_writes_it(hooks):
    """forge-federation PR #1: a name, and 40-hex commits a note may spell
    short."""
    full = "49a7281" + "0" * 33
    write(os.path.join(hooks, fs.RELEASE_FILE),
          {"forge_release": 1, "name": "2026.12.03",
           "tools": {"forge-hud": {"version": "1.14.0", "commit": full},
                     "forge-takes": {"version": "0.78.0", "commit": "f" * 40}}})
    note(str(hooks), "forge-streams")
    note(str(hooks), "forge-hud", version="1.14.0", commit="49a7281")
    note(str(hooks), "forge-takes", version="0.78.0", commit="e" * 40)
    snap = fs.survey(str(hooks))
    assert snap["release"][fs.RELEASE_NAME] == "2026.12.03"
    rows = fs.tool_rows(snap, loaded(forge_streams=True, forge_takes=True))
    assert [r["name"] for r in rows] == list(fs.TOOLS)          # the name is no tool
    assert not row(rows, "forge-hud")["differs"]               # short = long
    assert row(rows, "forge-takes")["differs"]                 # another commit


def test_same_commit():
    assert fs._same_commit("49A7281", "49a7281" + "c" * 33)
    assert not fs._same_commit("49a7281", "49a7282" + "c" * 33)
    assert not fs._same_commit("49a", "49a7281")               # too short to tell
