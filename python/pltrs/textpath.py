"""
Paths made of the outlines of text (matplotlib's ``textpath``).

pltrs (Rust) typesets and outlines the text (``pltrs::text::text_path``, and
``text_path_tex`` for TeX); this module keeps matplotlib's classes. The
glyph lists of mathtext and of a font (`TextToPath.get_glyphs_mathtext`,
`TextToPath.get_glyphs_with_font`) are matplotlib's, from matplotlib
3.11.2 under the Matplotlib License, over pltrs' mathtext parser and
`.FT2Font`.
"""

from collections import OrderedDict

import numpy as np

from . import _text_helpers
from .font_manager import FontManager, FontProperties, fontManager, get_font
from .ft2font import FT2Font, LoadFlags
from .mathtext import MathTextParser
from .path import Path
from .texmanager import TexManager
from .transforms import Affine2D
from ._native import textpath as _textpath


def _tex_text(s, prop):
    """The text *s* and font properties *prop* as TeX typesets them for a
    `TextToPath`: *s* formatted, as matplotlib's `.TexManager` writes it
    into its source, and *prop* as given if it is font properties (else
    the default ones: matplotlib's TeX typesetting reads none)."""
    return f"{s}", prop if isinstance(prop, FontProperties) else FontProperties()


def _glyph_repr(psname, glyph):
    """Return a unique id for the glyph index *glyph* of the font whose
    PostScript name is *psname* (matplotlib's ``_get_glyph_repr``)."""
    # Imported here, not with the module: `urllib.parse` costs `import
    # pltrs.pyplot` a few milliseconds, and only vector output asks.
    import urllib.parse
    return urllib.parse.quote(f"{psname}-{glyph:x}")


class TextToPath:
    """A class that converts strings to paths."""

    FONT_SCALE = 100.
    DPI = 72

    def __init__(self):
        self.mathtext_parser = MathTextParser('path')
        self._texmanager = None

    def _get_font(self, prop):
        """
        Find the `FT2Font` matching font properties *prop*, with its size set.
        """
        filenames = fontManager._find_fonts_by_props(prop)
        font = get_font(filenames)
        font.set_size(self.FONT_SCALE, self.DPI)
        return font

    def _get_hinting_flag(self):
        return LoadFlags.NO_HINTING

    def _get_glyph_repr(self, font, glyph):
        """Return a unique id for the given font and glyph index."""
        return _glyph_repr(font.postscript_name, glyph)

    def get_text_width_height_descent(self, s, prop, ismath):
        fontsize = prop.get_size_in_points()

        if ismath == "TeX":
            return TexManager().get_text_width_height_descent(s, fontsize)

        scale = fontsize / self.FONT_SCALE

        if ismath:
            prop = prop.copy()
            prop.set_size(self.FONT_SCALE)
            width, height, descent, *_ = \
                self.mathtext_parser.parse(s, 72, prop)
            return width * scale, height * scale, descent * scale

        font = self._get_font(prop)
        font.set_text(s, 0.0, flags=LoadFlags.NO_HINTING)
        w, h = font.get_width_height()
        w /= 64.0  # convert from subpixels
        h /= 64.0
        d = font.get_descent()
        d /= 64.0
        return w * scale, h * scale, d * scale

    def get_text_path(self, prop, s, ismath=False, *, features=None, language=None):
        """
        Convert text *s* to path (a tuple of vertices and codes for
        matplotlib.path.Path).

        Parameters
        ----------
        prop : `~matplotlib.font_manager.FontProperties`
            The font properties for the text.
        s : str
            The text to be converted.
        ismath : {False, True, "TeX"}
            If True, use mathtext parser.  If "TeX", use tex for rendering.
        language : str, optional
            The language of the text in a format accepted by libraqm, namely `a BCP47
            language code <https://www.w3.org/International/articles/language-tags/>`_.

        Returns
        -------
        verts : list
            A list of arrays containing the (x, y) coordinates of the vertices.
        codes : list
            A list of path codes.

        Examples
        --------
        Create a list of vertices and codes from a text, and create a `.Path`
        from those::

            from matplotlib.path import Path
            from matplotlib.text import TextToPath
            from matplotlib.font_manager import FontProperties

            fp = FontProperties(family="Comic Neue", style="italic")
            verts, codes = TextToPath().get_text_path(fp, "ABC")
            path = Path(verts, codes, closed=False)

        Also see `TextPath` for a more direct way to create a path from a text.
        """
        typesetting = ismath == "TeX", False
        if typesetting[0]:
            # Typeset as `get_glyphs_tex` typesets it.
            s, prop = _tex_text(s, prop)
        elif ismath:
            # The whole of *s* as mathtext (`get_glyphs_mathtext`).
            typesetting = False, True
        else:
            # Arguments the font cannot lay out, as `get_glyphs_with_font`
            # would lay it out.
            layout = (s, LoadFlags.NO_HINTING), dict(features=features, language=language)
            if FT2Font._layout.refuses((None, *layout[0]), layout[1]):
                font = self._get_font(prop)
                font._layout.check(font, *layout[0], **layout[1])
        if language is None or isinstance(language, str):
            language = (language, [])
        else:
            language = (None, list(language))
        verts, codes = _textpath.get_text_path(
            s, FontManager._props(prop), typesetting,
            None if features is None else list(features), language)
        # matplotlib extends lists with the rows of its glyphs' vertices
        # and their codes (numpy values), and makes an empty path's
        # vertices an empty array.
        verts = list(np.asarray(verts, dtype=float).reshape(-1, 2))
        codes = list(np.asarray(codes, dtype=np.uint8))
        if not verts:
            verts = np.empty((0, 2))
        return verts, codes

    def get_glyphs_with_font(self, font, s, glyph_map=None,
                             return_new_glyphs_only=False, *, features=None,
                             language=None):
        """
        Convert string *s* to vertices and codes using the provided ttf font.
        """

        if glyph_map is None:
            glyph_map = OrderedDict()

        if return_new_glyphs_only:
            glyph_map_new = OrderedDict()
        else:
            glyph_map_new = glyph_map

        xpositions = []
        ypositions = []
        glyph_reprs = []
        for item in _text_helpers.layout(s, font, features=features,
                                         language=language):
            glyph_repr = self._get_glyph_repr(item.ft_object, item.glyph_index)
            glyph_reprs.append(glyph_repr)
            xpositions.append(item.x)
            ypositions.append(item.y)
            if glyph_repr not in glyph_map:
                glyph_map_new[glyph_repr] = item.ft_object.get_path()

        sizes = [1.] * len(xpositions)

        rects = []

        return (list(zip(glyph_reprs, xpositions, ypositions, sizes)),
                glyph_map_new, rects)

    def get_glyphs_mathtext(self, prop, s, glyph_map=None,
                            return_new_glyphs_only=False):
        """
        Parse mathtext string *s* and convert it to a (vertices, codes) pair.
        """

        prop = prop.copy()
        prop.set_size(self.FONT_SCALE)

        parse = self.mathtext_parser.parse
        width, height, descent, glyphs, rects = parse(s, self.DPI, prop)

        if not glyph_map:
            glyph_map = OrderedDict()

        glyph_map_new = OrderedDict() if return_new_glyphs_only else glyph_map

        # A custom parser can return an iterator. Custom names and map
        # lookups can change between occurrences of the same glyph.
        get_name = self._get_glyph_repr
        reuse = (type(glyph_map) in (dict, OrderedDict)
                 and getattr(parse, "__func__", None) is MathTextParser.parse
                 and getattr(get_name, "__func__", None) is TextToPath._get_glyph_repr)
        last = {}
        if reuse and glyph_map_new is not glyph_map:
            # Keep the first occurrence in the map, but load each glyph
            # at its last use so each font keeps its final glyph.
            last = {(font, index): i
                    for i, (font, _, _, index, _, _) in enumerate(glyphs)}

        names = {}
        positions = []
        for i, (font, fontsize, ccode, glyph_index, ox, oy) in enumerate(glyphs):
            if reuse:
                key = font, glyph_index
                if key not in names:
                    names[key] = get_name(font, glyph_index)
                glyph_repr = names[key]
            else:
                glyph_repr = get_name(font, glyph_index)
            positions.append((glyph_repr, ox, oy, fontsize / self.FONT_SCALE))
            if glyph_repr in glyph_map:
                continue
            if last and last[key] != i:
                glyph_map_new[glyph_repr] = None
                continue
            font.clear()
            font.set_size(self.FONT_SCALE, self.DPI)
            font.load_glyph(glyph_index, flags=LoadFlags.NO_HINTING)
            glyph_map_new[glyph_repr] = font.get_path()

        myrects = []
        for ox, oy, w, h in rects:
            vert1 = [(ox, oy), (ox, oy + h), (ox + w, oy + h),
                     (ox + w, oy), (ox, oy), (0, 0)]
            code1 = [Path.MOVETO,
                     Path.LINETO, Path.LINETO, Path.LINETO, Path.LINETO,
                     Path.CLOSEPOLY]
            myrects.append((vert1, code1))

        return positions, glyph_map_new, myrects

    def get_glyphs_tex(self, prop, s, glyph_map=None,
                       return_new_glyphs_only=False):
        """Convert the string *s* to vertices and codes using usetex mode."""
        s, prop = _tex_text(s, prop)
        glyphs, paths, boxes = _textpath.get_glyphs_tex(
            s, FontManager._props(prop))
        paths = {_glyph_repr(psname, index): (vertices, codes)
                 for psname, index, vertices, codes in paths}

        if glyph_map is None:
            glyph_map = OrderedDict()

        if return_new_glyphs_only:
            glyph_map_new = OrderedDict()
        else:
            glyph_map_new = glyph_map

        glyph_reprs, xpositions, ypositions, sizes = [], [], [], []

        for psname, index, x, y, size in glyphs:
            glyph_repr = _glyph_repr(psname, index)
            if glyph_repr not in glyph_map:
                glyph_map_new[glyph_repr] = paths[glyph_repr]

            glyph_reprs.append(glyph_repr)
            xpositions.append(x)
            ypositions.append(y)
            sizes.append(size)

        myrects = []

        for ox, oy, h, w in boxes:
            vert1 = [(ox, oy), (ox + w, oy), (ox + w, oy + h),
                     (ox, oy + h), (ox, oy), (0, 0)]
            code1 = [Path.MOVETO,
                     Path.LINETO, Path.LINETO, Path.LINETO, Path.LINETO,
                     Path.CLOSEPOLY]
            myrects.append((vert1, code1))

        return (list(zip(glyph_reprs, xpositions, ypositions, sizes)),
                glyph_map_new, myrects)


text_to_path = TextToPath()


class TextPath(Path):
    """
    Create a path from the text.
    """

    def __init__(self, xy, s, size=None, prop=None,
                 _interpolation_steps=1, usetex=False):
        r"""
        Create a path from the text. Note that it simply is a path,
        not an artist. You need to use the `.PathPatch` (or other artists)
        to draw this path onto the canvas.

        Parameters
        ----------
        xy : tuple or array of two float values
            Position of the text. For no offset, use ``xy=(0, 0)``.

        s : str
            The text to convert to a path.

        size : float, optional
            Font size in points. Defaults to the size specified via the font
            properties *prop*.

        prop : `~matplotlib.font_manager.FontProperties`, optional
            Font property. If not provided, will use a default
            `.FontProperties` with parameters from the
            :ref:`rcParams<customizing-with-dynamic-rc-settings>`.

        _interpolation_steps : int, optional
            (Currently ignored)

        usetex : bool, default: False
            Whether to use tex rendering.

        Examples
        --------
        The following creates a path from the string "ABC" with Helvetica
        font face; and another path from the latex fraction 1/2::

            from matplotlib.text import TextPath
            from matplotlib.font_manager import FontProperties

            fp = FontProperties(family="Helvetica", style="italic")
            path1 = TextPath((12, 12), "ABC", size=12, prop=fp)
            path2 = TextPath((0, 0), r"$\frac{1}{2}$", size=12, usetex=True)

        Also see :doc:`/gallery/text_labels_and_annotations/demo_text_path`.
        """
        prop = FontProperties._from_any(prop)
        if size is None:
            size = prop.get_size_in_points()

        self._xy = xy
        self.set_size(size)

        self._cached_vertices = None
        from .text import Text
        s, ismath = Text(usetex=usetex)._preprocess_math(s)
        super().__init__(
            *text_to_path.get_text_path(prop, s, ismath=ismath),
            _interpolation_steps=_interpolation_steps,
            readonly=True)
        self._should_simplify = False

    @classmethod
    def _of_outline(cls, vertices, codes):
        """The text path at the origin, of the default font size, whose
        outline at that size pltrs (Rust) typeset (*vertices*, *codes*):
        `TextPath` ``(xy=(0, 0), s)`` for the text it typeset."""
        path = cls.__new__(cls)
        size = FontProperties().get_size_in_points()
        path._xy = (0, 0)
        path.set_size(size)
        path._cached_vertices = None
        Path.__init__(path, np.asarray(vertices, float) * (text_to_path.FONT_SCALE / size),
                      codes, readonly=True)
        path._should_simplify = False
        return path

    def set_size(self, size):
        """Set the text size."""
        self._size = size
        self._invalid = True

    def get_size(self):
        """Get the text size."""
        return self._size

    @property
    def vertices(self):
        """
        Return the cached path after updating it if necessary.
        """
        self._revalidate_path()
        return self._cached_vertices

    @property
    def codes(self):
        """
        Return the codes
        """
        return self._codes

    def _revalidate_path(self):
        """
        Update the path if necessary.

        The path for the text is initially create with the font size of
        `.FONT_SCALE`, and this path is rescaled to other size when necessary.
        """
        if self._invalid or self._cached_vertices is None:
            tr = (Affine2D()
                  .scale(self._size / text_to_path.FONT_SCALE)
                  .translate(*self._xy))
            self._cached_vertices = tr.transform(self._vertices)
            self._cached_vertices.flags.writeable = False
            self._invalid = False


# What matplotlib's module also has from its imports, which programs
# import from it.
import logging  # noqa: E402, F401
import urllib  # noqa: E402, F401
from . import dviread  # noqa: E402, F401
