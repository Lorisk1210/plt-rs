"""Text and binary output streams for vector images."""

import io

import pytest

from pltrs.image import imsave


@pytest.mark.parametrize("fmt, prefix", [
    ("svg", "<?xml"), ("ps", "%!PS-"), ("eps", "%!PS-"),
])
def test_vector_images_accept_text_and_binary_streams(fmt, prefix):
    text = io.StringIO()
    binary = io.BytesIO()
    for stream in (text, binary):
        imsave(stream, [[0, 1]], format=fmt)
    assert text.getvalue().startswith(prefix)
    assert binary.getvalue().startswith(prefix.encode())


def test_pdf_images_still_require_a_binary_stream():
    with pytest.raises(TypeError):
        imsave(io.StringIO(), [[0, 1]], format="pdf")


def test_svg_rejects_an_invalid_target():
    with pytest.raises(ValueError, match="fname must be a PathLike or file handle"):
        imsave(object(), [[0, 1]], format="svg")
