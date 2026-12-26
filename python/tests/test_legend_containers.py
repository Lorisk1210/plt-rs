"""The containers of an Axes among the handles of its legend."""

import pltrs.pyplot as plt

from test_smoke import close_figures  # noqa: F401 (autouse: rcdefaults)


def handles_are(ax, containers):
    handles, _ = ax.get_legend_handles_labels()
    return len(handles) == len(containers) and all(map(lambda a, b: a is b, handles, containers))


def test_a_legend_lists_each_container_once():
    _, ax = plt.subplots()
    bars = ax.bar([0, 1], [1, 2], yerr=0.25, label="same")
    ax.bar(2, 1)
    errors = ax.errorbar([3], [2], yerr=0.5, fmt="none", label="same")
    stems = ax.stem([4, 5], [2, 3], label="same")
    assert handles_are(ax, [bars, errors, stems])
    errors.remove()
    stems.set_label("renamed")
    added = ax.barh(6, 3, label="same")
    assert handles_are(ax, [bars, stems, added])
    assert ax.get_legend_handles_labels()[1] == ["same", "renamed", "same"]


def test_empty_containers_with_one_label_are_told_apart():
    _, ax = plt.subplots()
    empty = [ax.bar([], [], label="none") for _ in range(3)]
    assert handles_are(ax, empty)


def test_a_label_read_for_a_legend_can_remove_the_next_container():
    _, ax = plt.subplots()
    first = ax.bar(1, 2, label="first")
    second = ax.bar(3, 4, label="second")
    get_label = first.get_label

    def remove_next():
        if second in ax.containers:
            second.remove()
        return get_label()

    first.get_label = remove_next
    assert handles_are(ax, [first, second])
    assert handles_are(ax, [first])


def test_a_legend_compares_each_container_once():
    _, ax = plt.subplots()
    bars = [ax.bar(i, 1, label=str(i)) for i in range(20)]
    reads = []

    class Counted(type(bars[0])):
        def __getattribute__(self, name):
            if name == "_native":
                reads.append(self)
            return super().__getattribute__(name)

    for container in bars:
        container.__class__ = Counted
    assert handles_are(ax, bars)
    assert len(reads) <= 2 * len(bars)
