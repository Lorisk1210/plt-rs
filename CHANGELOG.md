# Changelog

## <!--fact:version-->0.1.3 (2026-12-13)

* Annotation arrows keep the `gid`, `url` and `snap` settings in
  `arrowprops`. In SVG files, each arrow path links to the given URL.
* If a scatter plot has a missing coordinate (`None`), `get_offsets()`
  returns an unmasked NaN there. The point stays hidden.
* Scatter plots keep the mask and the values under it when you replace
  the offsets with `set_offsets` or read the figure back from a pickle.
* In the modern looks, `Table.add_cell` and `Cell` use the same colors
  as `Axes.table`. This keeps light text readable on a dark background.
  You can still set the face and edge colors of each cell.
* With `C` and `marginals=True`, `hexbin` passes lists to a custom
  `reduce_C_function` for the hexagons and arrays for the marginal bars.
  Both keep the data type of `C`.
* With `marginals=True`, you can read and change the bars of a
  `hexbin` plot through its `hbar` and `vbar` attributes.
* `bar` and `barh` raise `TypeError` for a `None` height or width,
  even after a valid bar. As in matplotlib, the preceding bars stay
  on the axes. Use NaN for missing data.
* At startup, pltrs ignores an invalid look setting and applies the
  valid ones. For example, a typo in `PLTRS_CHROME_LOOK` no longer
  cancels `PLTRS_LOOK=matplotlib`.
* In the modern looks, the default layout makes room for titles and
  tick labels on a `GridSpec` made without `figure=`. If you specify
  margins or spacing on the grid, pltrs keeps them.
* In the dashboard example, the percentages now fit inside the ring.

## 0.1.2 (2026-12-11)

All changes are in the modern look. The matplotlib look did not change.

### Figures

* Legends have a background in the color of the axes, with no edge
  (`legend.frameon: True`, `legend.edgecolor: none`). Before, a legend
  had no background, and its labels were hard to read on top of data.
* Date axes use the concise date labels (`date.converter: concise`). A
  tick shows only the part of the date that changes, for example `Mar`
  or `12:00`. Set `rcParams["date.converter"]` to `"auto"` to get the
  matplotlib labels.
* pltrs (Python) draws these marks in the ink color of the look, as
  pltrs (Rust) does: quiver arrows, the error bars of bar charts, size
  bars, the markers of size legends and the marks of check and radio
  buttons. Before, they were black, also on the dark background of the
  `pltrs-modern-dark` look.
* In pltrs (Python), buttons, text boxes and sliders have the colors of
  the look. Buttons, text boxes, check buttons and radio buttons have a
  frame. Before, a button of the dark look had light text on a light
  face.
* The cursor of a text box has the ink color of the look.

### Layout

* `subplots_adjust` ends the constrained layout that the look gave the
  figure. The subplot parameters then place the subplots, as in
  matplotlib. Before, pltrs (Python) gave the matplotlib warning and did
  not move the subplots, and pltrs (Rust) moved them back at the next
  draw. Axes that a program added with `fig.add_axes` could then cover
  the subplots.
* `tight_layout()` followed by `subplots_adjust(...)` gives the
  matplotlib result.
* A layout engine that the program chose stays, as in matplotlib.
* The pltrs-only parameter `pltrs.subplots_adjust.replace_constrained`
  controls this behavior. The modern looks set it.
* pltrs (Rust) has the new method `Figure::place_by_subplot_params`. It
  removes the layout engine and places the subplots by the subplot
  parameters.

### Other changes

* In pltrs (Python), `style.use("default")` also sets the `pltrs.*`
  parameters to their defaults, as in pltrs (Rust).
* The README and the page of the crate on docs.rs show four figures of
  the examples.

## 0.1.1 (2026-11-23)

* The documentation is shorter and uses Simplified Technical English.
  This includes the README, the API documentation on docs.rs and the
  documents in the repository.
* The API documentation has an overview of what you can do. The page of
  the crate lists each capability by topic with a link. The pages of
  `Figure`, `Axes`, `Axes3D` and `pyplot` group their methods by task.
* The behavior of pltrs did not change.

## 0.1.0 (2026-11-20)

The first release.

### Packages

* pltrs (Python) is the package `pltrs` on PyPI. It has the matplotlib
  3.11 API. It needs Python 3.12 or later and numpy, cycler, Pillow,
  python-dateutil and packaging.
* The `matplotlib` alias package has the version `3.11.2+pltrs.0.1.0`.
  It lets libraries that import `matplotlib`, such as pandas and seaborn,
  run on pltrs. Its wheel is on the GitHub release and not on PyPI.
* pltrs (Rust) is the crate `pltrs` on crates.io. It uses eight more
  crates: `pltrs-core`, `pltrs-codec`, `pltrs-font`, `pltrs-raster`,
  `pltrs-platform`, `pltrs-text`, `pltrs-render` and `pltrs-ui`. All
  nine crates have the same version.

### Features

* Two looks. The modern look is the default for `import pltrs` and for
  Rust. The matplotlib look is the default for `import matplotlib`. The
  environment variable `PLTRS_LOOK` overrides the default.
* In the matplotlib look, PNG output has the same pixels as the
  matplotlib output. SVG, PDF, PostScript and PGF documents draw the same
  items.
* Figure windows on Wayland, X11, macOS and Windows, and figures in a
  web browser.
* pltrs (Python) runs in Jupyter with the inline, nbAgg and ipympl
  backends.
* pltrs (Python) runs the matplotlib backends for Qt, GTK 3, GTK 4, Tk,
  wx and Cairo.
* pltrs (Python) runs the matplotlib extensions for Sphinx.

### Supported systems

* CPython 3.12, 3.13 and 3.14. Each platform has one `cp312-abi3` wheel
  for all Python versions.
* Linux on x86_64 and aarch64, with glibc 2.17 or later or musl 1.2 or
  later.
* macOS 10.12 or later on Intel and macOS 11 or later on Apple silicon,
  in one `universal2` wheel.
* Windows 10 or later, 64-bit.
* On other systems, pip builds the source distribution. The build needs
  Rust 1.99 or later and no other tool. pltrs (Rust) needs the same Rust
  version.

### Limits

* The Rust API is not stable. A 0.x release can change types and
  functions.
* The output is not identical to the matplotlib output in every byte.
  [`DIFFERENCES.md`](DIFFERENCES.md) lists the known differences and the
  features that pltrs does not have.
* The `matplotlib` alias package does not replace the matplotlib wheels
  on PyPI. You must download it from the GitHub release.

### Test results

* pltrs passes all 10,205 tests of the matplotlib 3.11 test suite that
  pass with matplotlib on the same machine.
* pltrs passes 24,559 of the 24,559 tests of 75 libraries that pass with
  matplotlib.
* pltrs passes all 1,091 Jupyter comparisons and tests that pass with
  matplotlib.
* The differential tester runs the programs of 178 collections of user
  code with matplotlib and with pltrs. Of 4,102 programs, 3,970 give the
  same result.
* The conformance tests hold about 48,500 values and 3,400 figures that
  matplotlib produced. pltrs reproduces them.
* pltrs (Python) is 4.3× faster than matplotlib for a figure in a
  running program and 1.79× faster for a complete script. pltrs (Rust)
  is 5.3× and 16× faster. `benchmarks/README.md` has the measurements.
