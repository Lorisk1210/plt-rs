"""Annotation arrow properties and SVG links in matplotlib 3.11.2."""

import io
import xml.etree.ElementTree as ET

import pytest

from pltrs.figure import Figure
from pltrs.offsetbox import AnnotationBbox, TextArea


@pytest.mark.parametrize("kind, path_count", [("legacy", 1), ("fancy", 2), ("box", 2)])
def test_annotation_arrow_links_each_svg_path(kind, path_count):
    fig = Figure()
    ax = fig.subplots()
    url = "https://example.org/?x=1&y=2"
    props = dict(gid="arrow", url=url, snap=True)
    if kind != "legacy":
        props["arrowstyle"] = "->"
    if kind == "box":
        note = ax.add_artist(AnnotationBbox(
            TextArea("point"), (0.3, 0.3), (0.7, 0.7), arrowprops=props))
    else:
        note = ax.annotate("point", (0.3, 0.3), (0.7, 0.7), arrowprops=props)

    output = io.BytesIO()
    fig.savefig(output, format="svg")
    svg = ET.fromstring(output.getvalue())
    groups = svg.findall(".//{*}g[@id='arrow']")
    assert len(groups) == 1
    links = groups[0].findall("{*}a")
    assert len(links) == path_count
    for link in links:
        assert link.get("{http://www.w3.org/1999/xlink}href") == url
        assert link.find("{*}path") is not None

    assert note.arrow_patch.get_gid() == "arrow"
    assert note.arrow_patch.get_url() == url
    assert note.arrow_patch.get_snap() is True
