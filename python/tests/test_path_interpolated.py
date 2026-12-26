"""Interpolation of a compound path keeps the subpaths separate."""

import numpy as np
import pytest

from pltrs._native import path as _native_path
from pltrs.path import Path


def test_close_returns_to_each_subpath_start():
    path = Path([(2, 0), (4, 0), (0, 0), (2, 4), (6, 2), (6, 6), (0, 0)],
                [1, 2, 79, 2, 1, 2, 79])
    result = path.interpolated(2)
    np.testing.assert_array_equal(
        result.codes, [1, 2, 2, 2, 79, 2, 2, 1, 2, 2, 2, 79])
    np.testing.assert_array_equal(result.vertices, [
        (2, 0), (3, 0), (4, 0), (3, 0), (2, 0), (2, 2), (2, 4),
        (6, 2), (6, 4), (6, 6), (6, 4), (6, 2)])


def test_interpolation_limit_applies_to_each_subpath():
    # One call would cap the step count. Only the last subpath has a line.
    steps = _native_path.MAX_INTERPOLATED_VERTICES // 256
    codes = np.full(257, Path.MOVETO)
    codes[-1] = Path.LINETO
    path = Path(np.zeros((len(codes), 2)), codes)
    path.vertices[-1] = (1, 2)
    result = path.interpolated(steps)
    assert len(result) == 256 + steps
    np.testing.assert_array_equal(result.vertices[-1], [1, 2])


def test_stop_does_not_hide_the_next_subpath():
    path = Path([(0, 0), (0, 0), (2, 0), (4, 0)], [1, 0, 1, 2])
    result = path.interpolated(2)
    np.testing.assert_array_equal(
        result.vertices, [(0, 0), (2, 0), (3, 0), (4, 0)])
    path.codes[-1] = 255
    with pytest.raises(ValueError, match="unknown path code 255"):
        path.interpolated(2)


def test_interpolation_reads_replaced_vertices_by_subpath():
    path = Path(np.zeros((4, 2)), [1, 2, 1, 2])
    path.vertices = np.ma.array(np.arange(8.0).reshape(4, 2))
    path.vertices[1, 0] = np.ma.masked
    np.testing.assert_array_equal(path.interpolated(2).vertices, [
        (0, 1), (np.nan, 2), (np.nan, 3), (4, 5), (5, 6), (6, 7)])
    path.vertices = np.zeros((3, 2))
    with pytest.raises(ValueError, match=r"vertices have shape \(1, 2\)"):
        path.interpolated(2)


@pytest.mark.parametrize("setting", ["should_simplify", "simplify_threshold"])
def test_setting_can_change_the_next_subpath(setting):
    path = Path([(0, 0), (2, 0), (4, 0), (6, 0)], [1, 2, 1, 2])

    class Setting:
        def __float__(self):
            path.vertices[-1] = (8, 0)
            return 0.5

        def __bool__(self):
            return bool(float(self))

    setattr(path, setting, Setting())
    result = path.interpolated(2)
    np.testing.assert_array_equal(result.vertices[-2:], [(6, 0), (8, 0)])


@pytest.mark.parametrize("on_class", [False, True])
def test_interpolation_calls_a_replaced_make_compound_path(monkeypatch, on_class):
    path = Path([(0, 0), (2, 0), (4, 0), (6, 0)], [1, 2, 1, 2])
    monkeypatch.setattr(Path if on_class else path, "make_compound_path",
                        lambda *parts: parts[-1])
    result = path.interpolated(2)
    np.testing.assert_array_equal(result.vertices, [(4, 0), (5, 0), (6, 0)])
