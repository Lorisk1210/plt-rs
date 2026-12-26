"""Wedge subclasses can extend the path built by the base class."""

import numpy as np

from pltrs.patches import Wedge


class OffsetWedge(Wedge):
    def _recompute_path(self):
        super()._recompute_path()
        self._path.vertices[:, 0] += 2


class CountingWedge(Wedge):
    calls = 0

    def _recompute_path(self):
        self.calls += 1
        super()._recompute_path()


def test_subclass_can_edit_the_base_wedge_path():
    wedge = OffsetWedge((0, 0), 1, 0, 90)
    np.testing.assert_allclose(wedge.get_extents().bounds, [2, 0, 1, 1])
    wedge.set_radius(2)
    np.testing.assert_allclose(wedge.get_extents().bounds, [2, 0, 2, 2])
    assert wedge.contains_point((3, 1), radius=0)


def test_wedge_recomputes_once_after_a_geometry_change():
    wedge = CountingWedge((0, 0), 1, 0, 90)
    original = wedge.get_path()
    assert wedge.get_path() is original
    assert wedge.calls == 1
    wedge.set_theta1(20)
    assert wedge._path is None
    assert wedge.get_path() is not original
    wedge.get_extents()
    assert wedge.calls == 2
