import numpy as np

from pltrs.transforms import Bbox


class InsetBox(Bbox):
    @property
    def bounds(self):
        return 2, 3, 6, 8

    @property
    def size(self):
        return self.bounds[2:]


def test_anchor_uses_the_container_bounds():
    container = InsetBox([[0, 0], [10, 14]])
    anchored = Bbox.unit().anchored("NE", container)

    np.testing.assert_array_equal(anchored.bounds, [7, 10, 1, 1])


def test_aspect_uses_the_container_size():
    container = InsetBox([[0, 0], [10, 14]])
    shrunk = Bbox.unit().shrunk_to_aspect(2, container)

    np.testing.assert_array_equal(shrunk.size, [4, 8])
