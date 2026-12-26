import pytest

from pltrs.lines import Line2D


def test_change_drawstyle_broadcasts_x_over_the_current_y_values():
    line = Line2D([1], [2, 4], drawstyle="steps-post")
    xy = line.get_xydata()
    line.get_xdata()[0] = 5
    xy[1] = [7, 9]
    line.set_drawstyle("steps-mid")

    assert line.get_xydata().tolist() == [[5, 2], [5, 9]]
    assert line.get_path().vertices.tolist() == [[5, 2], [5, 2], [5, 9], [5, 9]]


def test_change_drawstyle_exposes_incompatible_data_lengths():
    line = Line2D([1, 2], [3, 4])
    line.get_path()
    line.get_xdata().append(5)
    line.set_drawstyle("steps-pre")
    with pytest.raises(ValueError, match="shape mismatch"):
        line.get_path()
