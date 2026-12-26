"""Font lookups follow every change of the font parameters."""

import logging
import os

import pytest

import pltrs as mpl
import pltrs.pyplot as plt
from pltrs import font_manager

from test_smoke import close_figures  # noqa: F401 (autouse: rcdefaults)


def found(family):
    return os.path.basename(font_manager.findfont(font_manager.FontProperties(family=family and [family])))


def test_a_lookup_follows_the_parameters():
    mpl.rcParams["font.sans-serif"] = ["DejaVu Serif"]
    assert found("sans-serif") == "DejaVuSerif.ttf"
    # The list changed in place.
    mpl.rcParams["font.sans-serif"].insert(0, "DejaVu Sans Mono")
    assert found("sans-serif") == "DejaVuSansMono.ttf"
    with mpl.rc_context({"font.sans-serif": ["DejaVu Sans"]}):
        assert found("sans-serif") == "DejaVuSans.ttf"
    assert found("sans-serif") == "DejaVuSansMono.ttf"
    mpl.rcParams["font.family"] = "serif"
    mpl.rcParams["font.serif"] = ["DejaVu Serif"]
    assert found(None) == "DejaVuSerif.ttf"


def test_each_draw_warns_of_a_missing_family(caplog):
    mpl.rcParams["font.family"] = ["no such font", "DejaVu Sans"]
    fig, ax = plt.subplots()
    ax.set_title("title")
    counts = []
    for _ in range(3):
        caplog.clear()
        with caplog.at_level(logging.WARNING):
            fig.canvas.draw()
        counts.append(sum("'no such font' not found" in record.getMessage()
                          for record in caplog.records))
    assert counts[0] > 0 and counts[1] == counts[2] > 0


@pytest.mark.skipif(plt.__name__.startswith("matplotlib"), reason="matplotlib reads them each time")
def test_a_draw_reads_the_font_parameters_once(monkeypatch):
    mpl.rcParams["font.family"] = ["no such font", "DejaVu Sans"]
    fig, ax = plt.subplots()
    ax.set_title("title")
    fig.canvas.draw()
    mpl.rcParams["font.size"] = 11
    reads = []
    read = mpl.RcParams._get
    monkeypatch.setattr(mpl.RcParams, "_get",
                        lambda params, key: reads.append(key) or read(params, key))
    fig.canvas.draw()
    assert reads.count("font.fantasy") == 1
