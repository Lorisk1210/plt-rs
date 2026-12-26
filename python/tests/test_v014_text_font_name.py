"""Font names for files outside the font catalog."""

import shutil

import pytest

from pltrs.font_manager import FontProperties, findfont


def test_font_name_comes_from_file(tmp_path):
    path = tmp_path / "custom.ttf"
    shutil.copyfile(findfont("DejaVu Serif"), path)
    assert FontProperties(fname=path).get_name() == "DejaVu Serif"


def test_font_name_requires_readable_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        FontProperties(fname=tmp_path / "missing.ttf").get_name()
