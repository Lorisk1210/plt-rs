import gzip

import numpy as np

from pltrs import rc_context
from pltrs.figure import Figure


def test_svgz_saves_external_images(tmp_path):
    plot = tmp_path / "plot.svgz"
    fig = Figure(figsize=(1, 1))
    fig.figimage(np.array([[0, 1], [2, 3]]))
    with rc_context({"svg.image_inline": False}):
        fig.savefig(plot)

    svg = gzip.decompress(plot.read_bytes())
    image = tmp_path / "plot.svgz.image0.png"
    assert image.name.encode() in svg
    assert b"data:image" not in svg
    assert image.read_bytes().startswith(b"\x89PNG")
