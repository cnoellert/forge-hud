"""forge_lens without Qt: the cut, the labels, the follow rule, cross-reading,
the off-thread read. ``pytest tests`` (Qt not needed; the window has its own
offscreen check, tests/render_lens.py)."""

import os
import sys
import threading

import pytest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import fakeflame  # noqa: E402
import forge_lens as fl  # noqa: E402

TAKES_SRC = os.path.join(ROOT, "..", "forge-takes", "src")
needs_linktest2 = pytest.mark.skipif(not os.path.exists(fakeflame.LINKTEST2),
                                     reason="forge-takes checkout not beside this one")


@pytest.fixture(autouse=True)
def clean_state(tmp_path, monkeypatch):
    monkeypatch.setattr(fl, "STATE_PATH", str(tmp_path / "lens.json"))
    import builtins
    monkeypatch.delattr(builtins, "_forge_lens_state", raising=False)
    sys.modules.pop("flame", None)
    yield
    sys.modules.pop("flame", None)


def rows_of(cut):
    """The cut as forge-takes' TimelineHost walks it, track then record."""
    seq = fakeflame.Sequence(cut)
    rows = []
    for ti, track in enumerate(seq.version.tracks):
        for s in track.segments:
            rows.append({"track": ti, "record_in": s.record_in.frame,
                         "record_out": s.record_out.frame, "segment": s.name,
                         "shot": s.shot_name, "media": s.file_path,
                         "effects": bool(s.effects), "gap": s.gap})
    return rows


# --- keys and labels, pinned against forge-takes ------------------------------

@needs_linktest2
def test_shot_keys_match_forge_takes_and_the_snapshot():
    cut = fakeflame.linktest2()["cut"]
    rows = rows_of(cut)
    mine = fl.shot_keys(rows)
    assert sorted(k for k, _ in mine) == sorted(c["key"] for c in cut)
    sys.path.insert(0, TAKES_SRC)
    try:
        from forge_takes.timeline import shot_keys
    except Exception:
        pytest.skip("forge_takes not importable")
    assert mine == shot_keys(rows)


@needs_linktest2
def test_labels_match_forge_takes_segment_label():
    cut = fakeflame.linktest2()["cut"]
    model = fl.Cut.from_rows(rows_of(cut))
    sys.path.insert(0, TAKES_SRC)
    try:
        from forge_takes.ui import segment_label
    except Exception:
        pytest.skip("forge_takes.ui not importable")
    info = dict((c["key"], {"track": c["track"], "gap": c["gap"],
                            "shot": "" if c["gap"] else "x"}) for c in cut)
    for s in model.segs:
        assert s.name == segment_label(info, s.key), s.key
    names = dict((s.key, s.name) for s in model.segs)
    assert names["GMM_430 (track 2)"] == "GMM_430 · V2"
    assert names["GMM_430"] == "GMM_430 · V1"
    assert names["GMM_400"] == "GMM_400"
    assert names["gap on track 3 at 86448"] == "Gap on track 3"


# --- the subject ----------------------------------------------------------------

def follower(seq):
    flame = fakeflame.module(seq)
    sys.modules["flame"] = flame
    return fl.Follower(fl.Timeline(flame)), flame


def focus_on(seq, track):
    seq.primary_track = seq.version.tracks[track]


@needs_linktest2
def test_the_playhead_finds_the_top_picture_not_the_fx_gap():
    """LINKTEST2: track 3's Gap Timeline FX covers the whole cut. At
    GMM_230's first frames the viewer shows V2's GMM_410 over it, and with
    the focus on the gap's track that is the subject -- never "Gap on track
    3" [LIVE 2027.1, 2026-11-01]."""
    seq = fakeflame.Sequence(fakeflame.linktest2()["cut"])
    focus_on(seq, 2)
    f, _ = follower(seq)
    seq._now = fakeflame.Time(86600)                # GMM_230's 5th frame
    ctx, moved, _s, _f = f.tick("Timeline")
    assert moved and ctx.source == "playhead"
    assert ctx.primary.key == "GMM_410 (track 2)" and ctx.primary.name == "GMM_410 · V2"
    assert [s.name for s in ctx.over] == ["Gap on track 3"]
    assert ctx.visible.key == "GMM_410 (track 2)"
    assert ctx.primary.version == "v01"
    assert "forge_takes:seq_1" in ctx.tags


@needs_linktest2
def test_the_playhead_reads_the_focused_track_not_the_top_one():
    """Chris, 2026-11-01: "the playhead can be over something, a second
    layer, and be reading that when the focus is actually on the track
    beneath." The focus is seq.primary_track."""
    seq = fakeflame.Sequence(fakeflame.linktest2()["cut"])
    focus_on(seq, 0)
    f, _ = follower(seq)
    walks = []
    real = f.tl.walk
    f.tl.walk = lambda s: walks.append(1) or real(s)
    seq._now = fakeflame.Time(86600)
    ctx, moved, _s, _f = f.tick("Timeline")
    assert ctx.source == "playhead" and ctx.primary.key == "GMM_230"
    assert ctx.visible.key == "GMM_230"                    # the player, from V1 down
    assert [s.key for s in ctx.over] == ["gap on track 3 at 86448", "GMM_410 (track 2)"]
    # the focus up a track: the subject moves, with no walk of the cut
    focus_on(seq, 1)
    ctx, moved, _s, _f = f.tick("Timeline")
    assert moved and ctx.primary.key == "GMM_410 (track 2)" and len(walks) == 1
    assert f.focus_track == 1
    assert ctx.visible.key == "GMM_410 (track 2)"
    # a focused track empty at the frame looks DOWN, never up [Chris, live]
    seq._now = fakeflame.Time(86450)                        # GMM_400, V1 only
    ctx, moved, _s, _f = f.tick("Timeline")
    assert ctx.primary.key == "GMM_400"
    focus_on(seq, 2)                                         # the FX gap's track
    seq._now = fakeflame.Time(86600)
    ctx, _m, _s, _f = f.tick("Timeline")
    assert ctx.primary.key == "GMM_410 (track 2)"            # a picture beneath it


def test_an_empty_focus_looks_down_not_up():
    """TST_publish, 86894 [LIVE 2027.1, 2026-11-01]: the P on track 1 (L02),
    empty there; L01 on track 0 beneath, L03 on track 2 above. The subject
    is L01. With nothing at or below, nothing -- Flame shows black."""
    cut = fl.Cut([fl.Seg("TST_040_L01", "TST_040_L01", 0, 86860, 86920, None, "picture"),
                  fl.Seg("TST_040_L03", "TST_040_L03", 2, 86880, 86900, None, "picture"),
                  fl.Seg("TST_050_L03", "TST_050_L03", 2, 86921, 86940, None, "picture")])
    assert cut.under_playhead(86894, 1).key == "TST_040_L01"
    assert cut.under_playhead(86894, 2).key == "TST_040_L03"
    assert cut.under_playhead(86930, 1) is None
    assert cut.under_playhead(86930, None).key == "TST_050_L03"


@needs_linktest2
def test_a_focus_the_walk_doesnt_know_walks_once_not_every_beat():
    seq = fakeflame.Sequence(fakeflame.linktest2()["cut"])
    f, _ = follower(seq)
    walks = []
    real = f.tl.walk
    f.tl.walk = lambda s: walks.append(1) or real(s)
    seq._now = fakeflame.Time(86600)
    f.tick("Timeline")
    seq.primary_track = fakeflame.Track([])                 # another version's
    for _ in range(4):
        ctx, _m, _s, _f = f.tick("Timeline")
    assert len(walks) == 2 and ctx.primary.key == "GMM_410 (track 2)"


@needs_linktest2
def test_a_click_leads_until_the_playhead_moves():
    """A plain click selects nothing in Flame; the clicked segment is the
    subject until the playhead moves on, then the playhead leads again."""
    seq = fakeflame.Sequence(fakeflame.linktest2()["cut"])
    focus_on(seq, 1)
    f, flame = follower(seq)
    seq._now = fakeflame.Time(86600)
    f.tick("Timeline")
    flame.timeline.current_segment = seq.seg("GMM_230")     # beneath the playhead's
    ctx, moved, _s, _f = f.tick("Timeline")
    assert moved and ctx.source == "click" and ctx.primary.key == "GMM_230"
    ctx, moved, _s, _f = f.tick("Timeline")
    assert not moved and ctx.source == "click"
    seq._now = fakeflame.Time(86601)
    ctx, moved, _s, _f = f.tick("Timeline")
    assert moved and ctx.source == "playhead" and ctx.primary.key == "GMM_410 (track 2)"
    # a click that moved the positioner in the same beat: the click wins
    flame.timeline.current_segment = seq.seg("GMM_400")
    seq._now = fakeflame.Time(86450)
    ctx, moved, _s, _f = f.tick("Timeline")
    assert ctx.source == "click" and ctx.primary.key == "GMM_400"
    # twins by name: the segment itself decides, not (name, record in)
    flame.timeline.current_segment = seq.seg("GMM_430")
    ctx, _m, _s, _f = f.tick("Timeline")
    assert ctx.primary.key == "GMM_430"
    flame.timeline.current_segment = seq.seg("GMM_430 (track 2)")
    ctx, _m, _s, _f = f.tick("Timeline")
    assert ctx.primary.key == "GMM_430 (track 2)"


@needs_linktest2
def test_reveal_holds_until_the_playhead_lands_then_moves_on():
    """focus(key): the subject is key while the playhead travels there (on
    the idle queue) and until it moves on from there."""
    seq = fakeflame.Sequence(fakeflame.linktest2()["cut"])
    focus_on(seq, 1)
    f, _ = follower(seq)
    seq._now = fakeflame.Time(86450)
    f.tick("Timeline")
    g230 = f.cut.by_key["GMM_230"]
    f.reveal("GMM_230", g230.record_in)
    ctx, _m, _s, _f = f.tick("Timeline")                     # not there yet
    assert ctx.source == "click" and ctx.primary.key == "GMM_230"
    seq._now = fakeflame.Time(g230.record_in)                # landed
    ctx, _m, _s, _f = f.tick("Timeline")
    assert ctx.primary.key == "GMM_230"
    seq._now = fakeflame.Time(g230.record_in + 1)
    ctx, _m, _s, _f = f.tick("Timeline")
    assert ctx.source == "playhead"


@needs_linktest2
def test_selection_beats_the_playhead_and_a_click_ends_spine_follow():
    seq = fakeflame.Sequence(fakeflame.linktest2()["cut"])
    focus_on(seq, 1)
    f, flame = follower(seq)
    seq._now = fakeflame.Time(86600)
    f.tick("Timeline")
    g230 = seq.seg("GMM_230")
    g230.selected = True
    flame.timeline.current_segment = g230           # the click
    ctx, moved, _s, _f = f.tick("Timeline")
    assert moved and ctx.source == "selection" and ctx.primary.key == "GMM_230"
    # under it at the playhead: V2's GMM_410, then the gap
    assert [s.key for s in ctx.over] == ["gap on track 3 at 86448", "GMM_410 (track 2)"]
    # the spine used: the playhead leads, the selection still there
    f.follow_playhead()
    ctx, moved, _s, _f = f.tick("Timeline")
    assert ctx.source == "playhead" and ctx.primary.key == "GMM_410 (track 2)"
    # a click in the timeline ends that
    g400 = seq.seg("GMM_400")
    g400.selected = True
    g230.selected = False
    flame.timeline.current_segment = g400
    ctx, moved, _s, _f = f.tick("Timeline")
    assert ctx.source == "selection" and ctx.primary.key == "GMM_400"


@needs_linktest2
def test_a_shift_click_is_followed_though_current_segment_stays():
    """Flame leaves ``current_segment`` on the first segment clicked through
    shift-clicks [LIVE 2027.1, 2026-11-06]: the selection's own sign says it."""
    seq = fakeflame.Sequence(fakeflame.linktest2()["cut"])
    f, flame = follower(seq)
    f.tick("Timeline")
    g230, g400, g450 = seq.seg("GMM_230"), seq.seg("GMM_400"), seq.seg("GMM_450")
    g230.selected = True
    flame.timeline.current_segment = g230
    ctx, moved, _s, _f = f.tick("Timeline")
    assert [s.key for s in ctx.segments] == ["GMM_230"]
    g400.selected = True                                # shift-clicked
    ctx, moved, _s, _f = f.tick("Timeline")
    assert moved and ctx.source == "selection"
    assert sorted(s.key for s in ctx.segments) == ["GMM_230", "GMM_400"]
    g450.selected = True
    ctx, moved, _s, _f = f.tick("Timeline")
    assert sorted(s.key for s in ctx.segments) == ["GMM_230", "GMM_400", "GMM_450"]
    walks = []
    real_walk = f.tl.walk
    f.tl.walk = lambda s: (walks.append(1), real_walk(s))[1]
    f.tick("Timeline")
    assert not walks                                    # nothing changed: no walk


@needs_linktest2
def test_on_effects_the_open_segment_leads_and_nothing_reads_the_timeline():
    seq = fakeflame.Sequence(fakeflame.linktest2()["cut"])
    f, flame = follower(seq)
    seq._now = fakeflame.Time(86450)
    f.tick("Timeline")
    f.pin_keys(["GMM_230"])
    f.tick("Timeline")
    walks = []
    real_walk = f.tl.walk
    f.tl.walk = lambda s: (walks.append(1), real_walk(s))[1]
    flame.timeline.clip, flame.timeline.current_segment = None, None
    seq.seg("GMM_400").selected = True
    ctx, moved, settled, frame_moved = f.tick("Effects")
    assert moved and not settled and not frame_moved
    assert (ctx.tab, ctx.source, ctx.primary.key, ctx.sequence) == \
        ("Effects", "effect", "GMM_400", seq.name)
    assert ctx.frame is None and ctx.visible is None and ctx.over == ()
    assert ctx.primary.version == "v01"
    # the playhead moved in Effects: nothing follows, and the subject settles
    seq._now = fakeflame.Time(86600)
    f.tick("Effects")
    ctx, moved, settled, _f = f.tick("Effects")
    assert not moved and settled and ctx.settled and not walks
    # the playbar dragged onto another segment: the open one moves, the subject with it
    seq.seg("GMM_400").selected = False
    seq.seg("GMM_450").selected = True
    ctx, moved, _s, _f = f.tick("Effects")
    assert moved and ctx.primary.key == "GMM_450" and ctx.source == "effect" and not ctx.settled
    # nothing selected: it stays
    seq.seg("GMM_450").selected = False
    ctx, moved, _s, _f = f.tick("Effects")
    assert not moved and ctx.primary.key == "GMM_450"
    # home: the pin it waited for, the cut read again once
    flame.timeline.clip = seq
    ctx, moved, _s, _f = f.tick("Timeline")
    assert moved and ctx.source == "pin" and ctx.primary.key == "GMM_230"
    assert len(walks) == 1 and ctx.frame == 86600
    f.tick("Timeline")
    assert len(walks) == 1


@needs_linktest2
def test_on_effects_a_selection_leads_with_the_one_last_clicked():
    seq = fakeflame.Sequence(fakeflame.linktest2()["cut"])
    f, flame = follower(seq)
    g230, g400 = seq.seg("GMM_230"), seq.seg("GMM_400")
    flame.timeline.current_segment = g400
    f.tick("Timeline")
    flame.timeline.clip, flame.timeline.current_segment = None, None
    g230.selected = g400.selected = True
    ctx, _m, _s, _f = f.tick("Effects")
    assert ctx.primary.key == "GMM_400"
    assert sorted(s.key for s in ctx.segments) == ["GMM_230", "GMM_400"]


def test_on_effects_with_nothing_walked_the_subject_is_empty_and_no_sequence_is_held():
    f, flame = follower(None)
    ctx, moved, _s, _f = f.tick("Effects")
    assert ctx.sequence is None and ctx.tab == "Effects" and not ctx.segments and f.seq is None
    assert fl.current_sequence() is None


@needs_linktest2
def test_the_pin_holds_and_settled_comes_after_two_quiet_beats():
    seq = fakeflame.Sequence(fakeflame.linktest2()["cut"])
    f, _ = follower(seq)
    seq._now = fakeflame.Time(86450)
    ctx, moved, settled, _f = f.tick("Timeline")
    assert moved and not ctx.settled and not settled
    ctx, moved, settled, _f = f.tick("Timeline")
    assert not moved and not ctx.settled
    ctx, moved, settled, _f = f.tick("Timeline")
    assert ctx.settled and settled                   # flips once
    ctx, moved, settled, _f = f.tick("Timeline")
    assert ctx.settled and not settled
    f.pin(True)
    seq._now = fakeflame.Time(86700)                 # play on
    ctx, moved, settled, frame_moved = f.tick("Timeline")
    assert ctx.source == "pin" and ctx.primary.key == "GMM_400" and frame_moved
    assert ctx.playing                               # 250 frames in a beat


@needs_linktest2
def test_the_same_segment_on_another_version_moves_the_subject():
    seq = fakeflame.Sequence(fakeflame.linktest2()["cut"])
    f, _ = follower(seq)
    seq._now = fakeflame.Time(86450)
    f.tick("Timeline")
    f.tick("Timeline")
    seq.seg("GMM_400").version_uid = "v02"
    ctx, moved, _s, _f = f.tick("Timeline")
    assert moved and ctx.primary.version == "v02"


@needs_linktest2
def test_settled_waits_for_the_playhead_to_stop_and_flips_once_then():
    """A drag or play inside one segment never settles; when it stops,
    settled flips exactly once, two still beats later."""
    seq = fakeflame.Sequence(fakeflame.linktest2()["cut"])
    f, _ = follower(seq)
    seq._now = fakeflame.Time(86450)
    f.tick("Timeline")
    flips = []
    for fr in range(86452, 86470, 3):                       # playing in GMM_400
        seq._now = fakeflame.Time(fr)
        ctx, moved, settled, _f = f.tick("Timeline")
        assert not moved and ctx.playing and not ctx.settled
        flips.append(settled)
    for _ in range(4):                                       # stopped
        ctx, moved, settled, _f = f.tick("Timeline")
        flips.append(settled)
    assert ctx.settled and not ctx.playing and flips.count(True) == 1


@needs_linktest2
def test_playback_inside_a_segment_moves_only_the_frame():
    seq = fakeflame.Sequence(fakeflame.linktest2()["cut"])
    f, _ = follower(seq)
    seq._now = fakeflame.Time(86450)
    f.tick("Timeline")
    seq._now = fakeflame.Time(86452)
    ctx, moved, _s, frame_moved = f.tick("Timeline")
    assert not moved and frame_moved and ctx.playing


def test_no_sequence_is_an_empty_subject():
    f, _ = follower(None)
    ctx, moved, _s, _f = f.tick("Timeline")
    assert ctx.primary is None and ctx.segments == ()


@needs_linktest2
def test_move_to_counts_from_the_sequence_start():
    seq = fakeflame.Sequence(fakeflame.linktest2()["cut"])
    f, flame = follower(seq)
    f.tl.move_to(seq, 86600, start=seq.start_time.frame)
    assert seq.current_time.frame == 86600
    # the live case: a start of 86400, PyTime(350) is 86749
    seq.current_time = flame.PyTime(350)
    assert seq.current_time.frame == 86749
    f.tl.move_to(seq, 86750, start=86400)
    assert seq.current_time.frame == 86750


# --- cross-reading ------------------------------------------------------------------

@needs_linktest2
def test_same_as_matches_a_take_and_a_version_by_content_only():
    snap = fakeflame.linktest2()
    main = tuple(tuple(e) for e in snap["segments"]["GMM_410 (track 2)"]["signature"])
    assert main == (("Timewarp", False, "35ed1e3fcb69953c"), ("Resize", False, "b991e0c441855d87"))
    st = fl._anchor()
    st["effects"]["takes.takes"] = {"GMM_410 (track 2)": [fl.Effect("switch to Main", main)]}
    st["effects"]["streams.versions"] = {"GMM_410 (track 2)": [
        fl.Effect("roll back to v04-v08 · v10", main),
        fl.Effect("roll back to v09 · v11", main + (("Colour Correct", False, "d716"),))]}
    assert fl.same_as("streams.versions", "GMM_410 (track 2)", main) == \
        [("takes.takes", "switch to Main")]
    assert fl.same_as("takes.takes", "GMM_410 (track 2)", main) == \
        [("streams.versions", "roll back to v04-v08 · v10")]
    assert fl.same_as("takes.takes", "GMM_230", main) == []


# --- off Flame's thread ---------------------------------------------------------------

def test_read_hands_back_the_newest_and_says_late():
    got, late = [], []
    gate = threading.Event()

    def slow():
        gate.wait(2)
        return "old"
    fl.read(slow, got.append, key="seg")
    fl.read(lambda: "new", got.append, key="seg")    # supersedes
    for t in threading.enumerate():
        if t.name == "forge-lens-read" and t is not threading.current_thread():
            t.join(0.5)
    gate.set()
    for t in threading.enumerate():
        if t.name.startswith("forge-lens") and t is not threading.current_thread():
            t.join(2)
    assert got == ["new"]
    stuck = threading.Event()
    fl.read(lambda: stuck.wait(2), got.append, late=lambda: late.append(1), wait=0.05)
    for t in threading.enumerate():
        if t.name == "forge-lens-late":
            t.join(2)
    stuck.set()
    assert late == [1]


def test_later_runs_on_the_idle_queue_never_inline():
    flame = fakeflame.module(None)
    sys.modules["flame"] = flame
    ran = []
    fl.later(lambda: ran.append(1))
    assert ran == [] and len(flame.idle) == 1
    flame.idle.pop()()
    assert ran == [1]


def test_state_is_saved_as_it_is_written():
    s = fl.state("streams.depends", "wide")
    s["sections"] = {"output": "collapsed"}
    assert fl.state("streams.depends", "wide")["sections"] == {"output": "collapsed"}
    assert fl.state("streams.depends", "narrow") == {}


def test_register_replaces_by_id_without_qt():
    fl.register_area("a.one", "One", build=lambda p, c: None, refresh=lambda w, c, m: None)
    fl.register_area("a.one", "Uno", build=lambda p, c: None, refresh=lambda w, c, m: None)
    assert fl._anchor()["order"] == ["a.one"]
    assert fl._anchor()["areas"]["a.one"]["title"] == "Uno"


# --- the family's opener ----------------------------------------------------------------

def test_flame_main_menu_offers_one_lens_on_the_idle_queue():
    flame = fakeflame.module(None)
    flame.get_current_tab = lambda: "Timeline"
    sys.modules["flame"] = flame
    assert fl.opener_installed() is True
    groups = fl.get_main_menu_custom_ui_actions()
    assert [g["name"] for g in groups] == ["FORGE"] and groups[0]["hierarchy"] == []
    act = groups[0]["actions"][0]
    assert act["name"] == "One Lens…"
    assert act["isEnabled"]([]) is True
    flame.get_current_tab = lambda: "Batch"
    assert act["isEnabled"]([]) is False                  # greyed off its tabs
    opened = []
    real = fl.open
    fl.open = lambda *a: opened.append(1)
    try:
        act["execute"]([])
        assert opened == [] and len(flame.idle) == 1      # never inside the click
        flame.idle.pop()()
        assert opened == [1]
    finally:
        fl.open = real


def test_the_rail_finds_the_lens_and_defers_its_verb():
    import forge_hud
    assert forge_hud.__version__ == "1.12.0"
    assert forge_hud._lens() is fl
    flame = fakeflame.module(None)
    sys.modules["flame"] = flame
    ran = []
    forge_hud._on_idle(lambda: ran.append(1))
    assert ran == [] and len(flame.idle) == 1
    flame.idle.pop()()
    assert ran == [1]


# --- hold(): a tool acting on the Timeline ------------------------------------------

def test_hold_is_reentrant_and_a_context_manager():
    assert not fl.held()
    with fl.hold():
        assert fl.held()
        fl.hold(True)
        fl.hold(False)
        assert fl.held()                  # the outer hold still stands
    assert not fl.held()
    fl.hold(False)                        # an extra release does no harm
    assert not fl.held() and fl._anchor()["held"] == 0


@needs_linktest2
def test_after_a_hold_flames_moves_are_not_the_artists():
    """forge-takes' case: a click on TST_060-like GMM_230, the playhead
    elsewhere; a switch moves the playhead, the selection and
    current_segment and puts some back. After the hold: no click, no
    playhead move, the artist's click still leads."""
    seq = fakeflame.Sequence(fakeflame.linktest2()["cut"])
    focus_on(seq, 1)
    f, flame = follower(seq)
    seq._now = fakeflame.Time(86600)
    f.tick("Timeline")
    flame.timeline.current_segment = seq.seg("GMM_230")
    ctx, _m, _s, _f = f.tick("Timeline")
    assert ctx.source == "click" and ctx.primary.key == "GMM_230"
    # the switch, while held: the Follower isn't ticked; Flame moves things
    g400 = seq.seg("GMM_400")
    flame.timeline.current_segment = g400               # Flame made it current
    seq._now = fakeflame.Time(86452)                    # and parked the playhead
    f.rebaseline()                                      # the release
    ctx, moved, _s, frame_moved = f.tick("Timeline")
    assert ctx.source == "click" and ctx.primary.key == "GMM_230" and not moved
    assert not frame_moved and not ctx.playing
    # the artist moves the playhead afterwards: the playhead leads again
    seq._now = fakeflame.Time(86460)
    ctx, moved, _s, _f = f.tick("Timeline")
    assert ctx.source == "playhead"


def test_order_slot_follows_the_saved_order():
    saved = ["c.notes", "a.takes", "b.depends"]
    order = []
    for a in ("a.takes", "b.depends", "c.notes", "d.new"):
        order.insert(fl._order_slot(order, a, saved), a)
    assert order == ["c.notes", "a.takes", "b.depends", "d.new"]
    assert fl._order_slot(["x"], "y", None) == 1


def test_order_moved_and_saved():
    order = ["a", "b", "c", "d"]
    assert fl._order_moved(order, "c", "a", ["a", "b", "c"]) == ["c", "a", "b", "d"]
    # None: after this tab's last chip, not the end of every tab's
    assert fl._order_moved(order, "a", None, ["a", "b", "c"]) == ["b", "c", "a", "d"]
    assert fl._order_saved(["b", "a"], ["z", "a", "b"]) == ["b", "a", "z"]


def test_register_takes_the_saved_order():
    fl._save_state(order=["two", "one"])
    for a in ("one", "two"):
        fl.register_area(a, a, build=lambda p, c: None, refresh=lambda w, c, m: None)
    assert fl._anchor()["order"] == ["two", "one"]


def test_kept_on_fits_a_window_onto_its_screen():
    laptop = (-2056, 38, 2056, 1291)
    # the live case: off the left and past the bottom, grips off screen
    assert fl._kept_on((-2465, 838, 900, 1214), laptop, (900, 360)) == (-2056, 115, 900, 1214)
    # already on: untouched
    assert fl._kept_on((100, 100, 900, 600), (0, 0, 2560, 1440)) == (100, 100, 900, 600)
    # off the right and top: moved on
    assert fl._kept_on((2000, -50, 900, 600), (0, 0, 2560, 1440)) == (1660, 0, 900, 600)
    # too tall: shrunk to the screen
    assert fl._kept_on((0, 0, 900, 1440), laptop, (900, 360)) == (-900, 38, 900, 1291)
    # wider than the screen even at its minimum: the top-right corner kept on
    assert fl._kept_on((0, 0, 1200, 500), (0, 0, 800, 600), (1000, 360)) == (-200, 0, 1000, 500)


# -- tooltips: kept while the pointer is on their widget (0.8.8) -------------------------

class _Owner:
    def __init__(self, tip="the plate's export", shown=True):
        self._tip, self._shown = tip, shown

    def toolTip(self):                              # noqa: N802
        return self._tip

    def isVisible(self):                            # noqa: N802
        return self._shown


def test_a_tooltip_is_kept_while_the_pointer_is_on_its_widget():
    assert fl._tip_kept(_Owner(), "the plate's export", 100.0, 101.0, True)


def test_a_tooltip_goes_when_the_pointer_leaves_or_its_time_is_up():
    owner = _Owner()
    assert not fl._tip_kept(owner, "the plate's export", 100.0, 101.0, False)
    assert not fl._tip_kept(owner, "the plate's export", 100.0, 100.0 + fl.TIP_KEPT, True)


def test_a_tooltip_not_its_widgets_or_on_a_hidden_widget_goes():
    assert not fl._tip_kept(_Owner(), "another widget's tip", 100.0, 101.0, True)
    assert not fl._tip_kept(_Owner(shown=False), "the plate's export", 100.0, 101.0, True)
    assert not fl._tip_kept(None, "the plate's export", 100.0, 101.0, True)


def test_the_keeper_holds_the_tips_hide_timer_only_while_kept(monkeypatch):
    """With Qt (Flame's Python): Qt's 300 ms hide is held while kept, and
    let through - the tip hidden - once it is not."""
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    from PySide6 import QtCore, QtGui, QtTest

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    fl._keep_tooltips()
    fl._keep_tooltips()                              # once only
    keeper = fl._anchor()["tip_keeper"]
    widget = QtWidgets.QLabel("GRT_180")
    widget.setToolTip("the plate's export")
    widget.show()
    QtTest.QTest.qWait(50)                           # shown and activated, first
    try:
        QtWidgets.QApplication.sendEvent(widget, QtGui.QHelpEvent(
            QtCore.QEvent.ToolTip, QtCore.QPoint(2, 2), widget.mapToGlobal(QtCore.QPoint(2, 2))))
        assert keeper._owner is widget and QtWidgets.QToolTip.isVisible()
        monkeypatch.setattr(fl, "_tip_kept", lambda *a: True)
        QtWidgets.QToolTip.hideText()                # as Flame asks, at once
        QtTest.QTest.qWait(700)
        assert QtWidgets.QToolTip.isVisible()
        monkeypatch.setattr(fl, "_tip_kept", lambda *a: False)
        QtTest.QTest.qWait(700)
        assert not QtWidgets.QToolTip.isVisible() and keeper._owner is None
    finally:
        app.removeEventFilter(keeper)
        widget.close()
