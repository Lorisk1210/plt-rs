import bz2
import gzip

import pytest

from pltrs.figure import Figure


@pytest.mark.parametrize("suffix, decompress", [("gz", gzip.decompress), ("bz2", bz2.decompress)])
@pytest.mark.parametrize("fmt, header", [
    ("svg", b"<?xml"), ("pdf", b"%PDF-"), ("eps", b"%!PS-"), ("raw", b"\xff" * 4),
])
def test_savefig_compresses_the_output_path(tmp_path, fmt, header, suffix, decompress):
    fig = Figure(figsize=(1, 1), facecolor="white")
    path = tmp_path / f"plot.{fmt}.{suffix}"
    fig.savefig(path, format=fmt)
    assert decompress(path.read_bytes()).startswith(header)


def test_pillow_formats_ignore_the_compression_suffix(tmp_path):
    path = tmp_path / "plot.png.gz"
    Figure(figsize=(1, 1)).savefig(path, format="png")
    assert path.read_bytes().startswith(b"\x89PNG")
