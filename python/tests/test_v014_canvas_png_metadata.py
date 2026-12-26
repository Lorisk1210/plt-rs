import io

import pytest
from PIL import Image

from pltrs.figure import Figure


@pytest.mark.parametrize("key, value, expected", [
    (b"Author", "Ada", "Ada"),
    ("Author", b"Ren\xe9", "René"),
    ("CreationDate", "2026-01-17", "2026-01-17"),
])
def test_png_metadata_text(key, value, expected):
    output = io.BytesIO()
    Figure(figsize=(1, 1)).savefig(output, format="png", metadata={key: value})
    with Image.open(output) as image:
        name = key.decode("latin-1") if isinstance(key, bytes) else key
        assert image.text[name] == expected


def test_png_metadata_keys_must_encode_as_latin1():
    with pytest.raises(UnicodeEncodeError):
        Figure(figsize=(1, 1)).savefig(io.BytesIO(), format="png", metadata={"台": "title"})
