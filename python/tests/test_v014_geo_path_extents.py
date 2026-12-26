import numpy as np
import pytest

from pltrs.path import Path


@pytest.mark.parametrize("options, expected", [
    ({"snap": True}, [0.5, 0.5, 4.5, 3.5]),
    ({"curves": False}, [0, 0, 4, 2.8125]),
    ({"simplify": True}, [0, 0, 4, 6]),
])
def test_curve_extents_follow_segment_options(options, expected):
    path = Path([(0, 0), (2, 6), (4, 0)], [Path.MOVETO, Path.CURVE3, Path.CURVE3])

    np.testing.assert_allclose(path.get_extents(**options).extents, expected)
