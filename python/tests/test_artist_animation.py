"""Shared artists in ArtistAnimation frames."""

from functools import wraps
import subprocess
import sys

import pytest

from pltrs.animation import ArtistAnimation
from pltrs.backends.backend_agg import FigureCanvasAgg
from pltrs.figure import Figure
from pltrs.lines import Line2D


@pytest.fixture
def scene():
    fig = Figure(figsize=(2, 2))
    FigureCanvasAgg(fig)
    ax = fig.add_subplot()
    a, b = ax.plot([0, 1], [0, 1], [0, 1], [1, 0])
    return fig, a, b


def test_shared_artists_keep_frame_order_and_reset_on_each_draw(scene):
    fig, a, b = scene
    frames = [[a], (b, a, b)]
    anim = ArtistAnimation(fig, frames, blit=True)
    assert all(line.get_animated() and not line.get_visible() for line in (a, b))
    assert list(anim.new_frame_seq()) == [[a], (b, a, b)]
    anim._draw_next_frame(frames[1], blit=True)
    assert anim._drawn_artists is frames[1]
    assert a.get_visible() and b.get_visible()

    frames[0][:] = [b]
    frames.pop()
    b.set_animated(False)
    anim._init_draw()
    assert a.get_visible()
    assert not b.get_visible() and b.get_animated()
    anim._stop()


def test_ordinary_artists_need_one_visibility_check_per_draw(scene, monkeypatch):
    from pltrs import _mirrors
    from pltrs._native import artist

    # Other tests can keep font properties that require mirror lookups.
    monkeypatch.setattr(_mirrors, "_apart", {})
    fig, a, b = scene
    fig.canvas.draw_idle = lambda: None
    anim = ArtistAnimation(fig, [[a], [a, b], [a, b, a]])
    reads = []
    get_visible = artist.get_visible

    def record(handle):
        reads.append(handle)
        return get_visible(handle)

    monkeypatch.setattr(artist, "get_visible", record)
    anim._init_draw()
    anim._init_draw()
    assert reads == [a._native, b._native] * 2


def test_shared_artists_keep_the_same_id_audit_events():
    # Python cannot remove an audit hook.
    subprocess.run([sys.executable, "-c", """
import sys
from pltrs.animation import ArtistAnimation
from pltrs.figure import Figure

fig = Figure()
fig.canvas.draw_idle = lambda: None
line, = fig.add_subplot().plot([0, 1])
frames = [[line], [line, line]]
line_id = id(line)
events = []

def observe(event, args):
    if event == 'builtins.id' and args[0] == line_id:
        events.append(event)

def visits(sequence):
    anim = ArtistAnimation(fig, sequence)
    events.clear()
    anim._init_draw()
    return len(events)

sys.addaudithook(observe)
assert visits(frames) == visits(iter(frames))
font = fig.text(0, 0, 'label').get_fontproperties()
assert visits(frames) == visits(iter(frames))
"""], check=True)


def test_initialization_does_not_hash_extension_keys(scene):
    fig, a, b = scene
    fig.canvas.draw_idle = lambda: None

    class Key:
        def __hash__(self):
            a.set_visible(True)
            a.set_animated(True)
            return 42

    vars(b)[Key()] = "metadata"
    anim = ArtistAnimation(fig, [[a], [b, a]])
    anim._init_draw()
    assert not a.get_visible() and not a.get_animated()


def test_subclass_can_change_both_flags_between_visits(scene):
    fig, a, _ = scene
    fig.canvas.draw_idle = lambda: None
    calls = []

    class Reveal(Line2D):
        __hash__ = None

        def set_animated(self, flag):
            super().set_animated(flag)
            if self.get_figure() is not None:
                calls.append((a.get_visible(), a.get_animated()))
                a.set_visible(True)
                a.set_animated(True)

    b = fig.axes[0].add_line(Reveal([0, 1], [1, 0]))
    anim = ArtistAnimation(fig, [[a], [a, b], [a, b, a]])
    anim._init_draw()
    assert calls == [(False, False), (False, False)]
    assert not a.get_visible() and not a.get_animated()


@pytest.mark.parametrize("stale", [False, True])
def test_callback_can_show_an_earlier_artist(scene, stale):
    fig, a, b = scene
    fig.canvas.draw_idle = lambda: None
    calls = []

    def show_first(*args):
        calls.append(a.get_visible())
        a.set_visible(True)
        a.set_animated(True)

    if stale:
        b.stale_callback = show_first
    else:
        b.add_callback(show_first)
    anim = ArtistAnimation(fig, [[a], [b, a]])
    anim._init_draw()
    assert calls == [False]
    assert not a.get_visible() and not a.get_animated()


@pytest.mark.parametrize("source", ["frames", "artists", "new_frame_seq", "property"])
def test_generator_can_change_an_artist_between_visits(scene, source, monkeypatch):
    fig, a, _ = scene
    fig.canvas.draw_idle = lambda: None

    def frames():
        yield a if source == "artists" else [a]
        assert not a.get_visible()
        a.set_visible(True)
        yield a if source == "artists" else [a]

    if source == "property":
        anim = ArtistAnimation(fig, [[a, a]])
        monkeypatch.setattr(ArtistAnimation, "_framedata",
                            property(lambda self: frames()), raising=False)
    elif source == "new_frame_seq":
        anim = ArtistAnimation(fig, [[a, a]])
        anim.new_frame_seq = frames
    else:
        anim = ArtistAnimation(fig, [[a, a], frames()] if source == "artists" else frames())
    anim._init_draw()
    assert not a.get_visible()


@pytest.mark.parametrize("name, count", [
    ("set_visible", 3), ("set_animated", 3), ("get_figure", 4)])
@pytest.mark.parametrize("on_class", [True, False])
def test_overrides_see_every_visit(scene, monkeypatch, name, count, on_class):
    fig, a, _ = scene
    fig.canvas.draw_idle = lambda: None
    target = Line2D if on_class else a
    method = getattr(target, name)
    calls = []

    @wraps(method)
    def record(*args, **kwargs):
        calls.append(args)
        return method(*args, **kwargs)

    monkeypatch.setattr(target, name, record)
    anim = ArtistAnimation(fig, [[a, a], [a]])
    anim._init_draw()
    assert len(calls) == count
