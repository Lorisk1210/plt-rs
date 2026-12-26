"""Disconnect callbacks by connection ID."""

import gc
import pickle
import weakref

import pytest

from pltrs.cbook import CallbackRegistry


def test_disconnect_by_id_does_not_hash_other_callbacks():
    class Listener:
        hashes = 0

        def __hash__(self):
            self.hashes += 1
            return id(self)

        def __call__(self):
            pass

    registry = CallbackRegistry()
    listener = Listener()
    registry.connect("first", listener)
    registry.connect("second", listener)
    cid = registry.connect("second", print)
    before = listener.hashes
    registry.disconnect(cid)
    registry.disconnect(cid)
    assert listener.hashes == before
    assert cid not in registry.callbacks["second"]


class UnhashableListener:
    __hash__ = None

    def __call__(self, seen, value):
        seen.append(value)


def test_disconnect_one_signal_for_an_unhashable_listener():
    seen = []
    registry = CallbackRegistry()
    listener = UnhashableListener()
    first = registry.connect("first", listener.__call__)
    second = registry.connect("second", listener.__call__)
    with pytest.raises(ValueError, match="signal cannot be specified"):
        registry.disconnect(second, signal="second")
    with registry.blocked(signal="first"):
        registry.disconnect(second)
        registry.process("first", seen, 1)
    registry.disconnect(second)
    registry.disconnect(-1)
    registry.process("first", seen, 2)
    registry.process("second", seen, 3)
    assert seen == [2]
    ref = weakref.ref(listener)
    del listener
    gc.collect()
    assert ref() is None
    registry.disconnect(first)
    assert registry.callbacks.get("first", {}) == {}


@pytest.mark.parametrize("signal", [None, "event"])
def test_disconnect_a_blocked_id(signal):
    registry = CallbackRegistry()
    listener = UnhashableListener()
    cid = registry.connect("event", listener)
    with registry.blocked(signal=signal):
        registry.disconnect(-1)
        # matplotlib removes the reverse mapping before it checks the signal.
        with pytest.raises(KeyError, match="event"):
            registry.disconnect(cid)
    new = registry.connect("event", listener)
    registry.disconnect(cid)
    assert new != cid
    assert new in registry.callbacks["event"]


def test_disconnect_after_unpickling():
    registry = CallbackRegistry()
    dropped = registry.connect("event", lambda: None)
    kept = registry._connect_picklable("event", print)
    restored = pickle.loads(pickle.dumps(registry))
    restored.disconnect(dropped)
    assert restored.connect("event", print) == kept
    restored.disconnect(kept)
    assert restored.callbacks == {}
    assert not restored._pickled_cids
