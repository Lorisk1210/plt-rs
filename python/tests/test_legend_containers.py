"""Automatic legend entries for containers on one or more axes."""

import pltrs.pyplot as plt
from pltrs.legend_handler import HandlerPatch, update_from_first_child

from test_smoke import close_figures  # noqa: F401 (autouse: rcdefaults)


def test_legend_reads_containers_once_per_lookup():
    class Containers(list):
        scans = 0

        def __iter__(self):
            self.scans += 1
            return super().__iter__()

    _, ax = plt.subplots()
    ax.containers = Containers()
    bars = ax.bar([0, 1], [1, 2], yerr=0.25, label="same")
    ax.bar(2, 1, label="_hidden")
    errors = ax.errorbar([3], [2], yerr=0.5, fmt="none", label="same")
    line, = ax.plot([2, 3], label="line")
    stems = ax.stem([4, 5], [2, 3], label="same")

    handles, labels = ax.get_legend_handles_labels()
    assert labels == ["line", "same", "same", "same"]
    assert all(a is b for a, b in zip(handles, [line, bars, errors, stems], strict=True))
    assert ax.containers.scans == 1

    errors.remove()
    stems.set_label("renamed")
    added = ax.bar(6, 3, label="same")
    handles, labels = ax.get_legend_handles_labels()
    assert labels == ["line", "same", "renamed", "same"]
    assert all(a is b for a, b in zip(handles, [line, bars, stems, added], strict=True))
    assert ax.containers.scans == 2


def test_legend_distinguishes_empty_containers():
    _, ax = plt.subplots()
    first = ax.bar([], [], label="first")
    second = ax.bar([], [], label="second")
    first.set_label("second")
    handles, labels = ax.get_legend_handles_labels()
    assert labels == ["second", "second"]
    assert handles[0] is first
    assert handles[1] is second


def test_subfigure_legend_passes_the_original_container_to_its_handler():
    seen = []

    class Handler(HandlerPatch):
        def legend_artist(self, legend, orig_handle, fontsize, handlebox):
            seen.append(orig_handle)
            return super().legend_artist(legend, orig_handle, fontsize, handlebox)

    subfig = plt.figure().subfigures()
    left, right = subfig.subplots(1, 2)
    left.bar(0, 1, label="same")
    bars = right.bar(0, 1, label="same")
    handler = Handler(update_func=update_from_first_child)
    legend = subfig.legend(handler_map={bars: handler})
    assert [t.get_text() for t in legend.get_texts()] == ["same", "same"]
    assert len(seen) == 1 and seen[0] is bars
