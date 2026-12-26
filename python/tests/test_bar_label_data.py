"""Bar labels use the current container values and fill missing labels."""

import numpy as np
import pytest

from pltrs.container import BarContainer
from pltrs.figure import Figure


@pytest.mark.parametrize("kind", ["bar", "barh"])
@pytest.mark.parametrize("label_type", ["center", "edge"])
def test_missing_bar_labels_use_the_formatter(kind, label_type):
    ax = Figure().subplots()
    bars = getattr(ax, kind)([1, 2, 3], [4, 5, 6])
    calls = []

    def format_bar(v):
        calls.append(v)
        return f"{v} kg"

    notes = ax.bar_label(bars, [None, "five"], fmt=format_bar, label_type=label_type)
    assert [n.get_text() for n in notes] == ["4 kg", "five", "6 kg"]
    assert calls == [4, 6]


@pytest.mark.parametrize("kind", ["bar", "barh"])
def test_bar_label_reads_current_values(kind):
    ax = Figure().subplots()
    bars = getattr(ax, kind)([1, 2], [4, 5])
    bars.datavalues[0] = -3
    label, _ = ax.bar_label(bars, padding=2)
    assert label.get_text() == "-3"
    assert label.xy == ((1, 0) if kind == "bar" else (0, 1))
    assert label.get_position() == ((0, -2) if kind == "bar" else (-2, 0))


def test_label_a_container_of_existing_patches():
    ax = Figure().subplots()
    bars = ax.bar([1, 2], [4, 5])
    first = BarContainer([bars[0]], datavalues=np.array([4]), orientation="vertical")
    label, = ax.bar_label(first)
    assert label.get_text() == "4"
    assert label.xy == (1, 4)


def test_bar_label_preserves_large_integer_values():
    ax = Figure().subplots()
    values = np.array([2**55 + 1, 2**55 + 2])
    bars = ax.bar([1, 2], values)
    labels = ax.bar_label(bars, fmt="{:d}")
    assert [label.get_text() for label in labels] == [str(v) for v in values]


@pytest.mark.parametrize("container", [None, ()])
def test_no_container_fails_on_its_patches(container):
    with pytest.raises(AttributeError, match="has no attribute 'patches'"):
        Figure().subplots().bar_label(container)
