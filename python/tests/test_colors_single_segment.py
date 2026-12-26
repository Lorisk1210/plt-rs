"""One-color segmented maps still need a valid domain."""

import pytest

from pltrs.colors import LinearSegmentedColormap


@pytest.mark.parametrize("positions, error", [
    ([0.25, 1], "must start with x=0"),
    ([0, 0.75], "end with x=1"),
    ([0, 0.75, 0.25, 1], "in increasing order"),
])
def test_one_color_map_checks_segment_positions(positions, error):
    channel = [(x, 0, 1) for x in positions]
    data = dict.fromkeys(["red", "green", "blue"], channel)
    cmap = LinearSegmentedColormap("invalid", data, N=1)
    with pytest.raises(ValueError, match=error):
        cmap(0.5)


def test_one_color_map_uses_left_value_at_last_point():
    channel = [(0, 0, 0.25), (1, 0.75, 1)]
    data = dict.fromkeys(["red", "green", "blue"], channel)
    cmap = LinearSegmentedColormap("single", data, N=1)
    assert cmap(0.5) == (0.75, 0.75, 0.75, 1)
