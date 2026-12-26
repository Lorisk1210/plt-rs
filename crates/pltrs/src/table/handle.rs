//! Handles to a table and to its cells (matplotlib's `Table` and the
//! `Cell`s of `table[row, col]`).

use pltrs_core::{Bbox, Path};
use pltrs_text::HAlign;

use super::TableArtist;
use super::cell::{Cell, CellEdges};
use crate::artist::{Artist, ArtistHandle, LayoutContext, RawHandle, TypedHandle};
use crate::axes::Axes;
use crate::colors::Color;
use crate::fonts::FontProperties;

/// A handle to a table (matplotlib's `Table`).
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Table {
    raw: RawHandle,
}

impl ArtistHandle for Table {
    fn raw(&self) -> &RawHandle {
        &self.raw
    }
}

impl TypedHandle for Table {
    fn from_raw_handle(raw: &RawHandle) -> Option<Self> {
        raw.is::<TableArtist>().then(|| Self::from_raw(raw.clone()))
    }
}

impl Table {
    /// The table's box in display space where the figure of `axes` places
    /// it as it is now, for a table made for `axes` but not added
    /// (matplotlib's table takes the figure of its axes when it is made,
    /// and measures itself there); `None` when it takes no space.
    ///
    /// ```
    /// use pltrs::prelude::*;
    /// use pltrs::table::{Table, TableLoc};
    /// let ax = Figure::with_size(3.0, 3.0, 50.0).subplot();
    /// let table = Table::loose(Some(&ax), TableLoc::Center, None);
    /// table.add_cell(0, 0, 0.5, 0.1);
    /// let extent = table.extent_for(&ax).expect("a box");
    /// assert!(extent.width() > 0.0 && extent.height() > 0.0);
    /// ```
    pub fn extent_for(&self, axes: &Axes) -> Option<Bbox> {
        let raw = self.raw();
        let _standing = raw.standing_in();
        let table = raw
            .figure_state()
            .borrow()
            .store
            .shared_as::<TableArtist>(raw.id())?;
        let state = axes.raw().figure_state().borrow();
        table.window_extent(&LayoutContext::new(&state))
    }

    pub(crate) fn from_raw(raw: RawHandle) -> Self {
        Self { raw }
    }

    fn update(&self, f: impl FnOnce(&mut TableArtist)) -> &Self {
        self.raw.with_mut::<TableArtist, _>(f);
        self
    }

    /// Turns the shrinking of the font size to fit the cells on or off.
    pub fn auto_set_font_size(&self, on: bool) -> &Self {
        self.update(|t| t.auto_fontsize = on)
    }

    /// Sets the text size of every cell in points (still shrunk to fit
    /// unless [`auto_set_font_size`](Self::auto_set_font_size) is off).
    pub fn set_fontsize(&self, size: f64) -> &Self {
        self.update(|t| t.set_fontsize(size))
    }

    /// Scales column widths by `xscale` and row heights by `yscale`.
    pub fn scale(&self, xscale: f64, yscale: f64) -> &Self {
        self.update(|t| {
            for (_, cell) in &mut t.cells {
                cell.width.set(cell.width.get() * xscale);
                cell.height.set(cell.height.get() * yscale);
            }
        })
    }

    /// Fits the widths of these columns to their texts at draw time
    /// (`-1` is the row header column).
    pub fn auto_set_column_width(&self, columns: &[i32]) -> &Self {
        self.update(|t| t.auto_columns.extend_from_slice(columns))
    }

    /// Has the table place its cells from now on, as drawing or measuring
    /// it does (matplotlib's `_update_positions`): until one of them, each
    /// cell is where it was made, at the origin with its own size.
    ///
    /// ```
    /// use pltrs::prelude::*;
    /// use pltrs::table::TableOptions;
    /// let ax = Figure::new().subplot();
    /// let table = ax.table(TableOptions::with_text(vec![vec!["a".into(), "b".into()]]))?;
    /// let cell = table.cell(0, 1).expect("a cell");
    /// table.place_cells();
    /// assert!(cell.placed_corner().expect("placed").x > 0.0, "the second column");
    /// # Ok::<(), Box<dyn std::error::Error>>(())
    /// ```
    pub fn place_cells(&self) -> &Self {
        (self.raw).with::<TableArtist, _>(|table| table.positioned.set(true));
        self
    }

    /// The number of cells.
    pub fn len(&self) -> usize {
        self.raw.with::<TableArtist, _>(|t| t.cells.len())
    }

    /// Whether the table has no cells.
    pub fn is_empty(&self) -> bool {
        self.len() == 0
    }

    /// The `(row, column)` keys of the cells in the order they were made
    /// (matplotlib's `get_celld()`): the cells row by row, then the column
    /// headers in row 0, then the row headers in column -1.
    pub fn cell_keys(&self) -> Vec<(i32, i32)> {
        self.raw
            .with::<TableArtist, _>(|t| t.cells.iter().map(|(key, _)| *key).collect())
    }

    /// Adds a cell `width` × `height` axes fractions large at `(row,
    /// column)` and returns it for styling (matplotlib's `add_cell`). It
    /// starts with matplotlib's defaults: no text (aligned right) and all
    /// four edges drawn, in the `pltrs.table.*` colours (a white face and
    /// black edges). A cell already at
    /// that key is replaced and keeps its place among the
    /// [`cell_keys`](Self::cell_keys); the table lays its rows and columns
    /// out again at the next draw, so the new cell can grow or extend the
    /// grid (row 0 is the top row, column -1 the row headers).
    ///
    /// ```
    /// use pltrs::prelude::*;
    /// use pltrs::table::TableOptions;
    /// use pltrs::text::HAlign;
    /// let ax = Figure::new().subplot();
    /// let table = ax.table(TableOptions::with_text(vec![vec!["1".into(), "2".into()]]))?;
    /// table
    ///     .add_cell(1, 0, 0.5, 0.05)
    ///     .set_text("total")
    ///     .set_text_halign(HAlign::Center);
    /// assert_eq!(table.cell_keys(), [(0, 0), (0, 1), (1, 0)]);
    /// assert_eq!(table.cell(1, 0).expect("the new cell").text(), "total");
    /// # Ok::<(), pltrs::table::TableError>(())
    /// ```
    pub fn add_cell(&self, row: i32, column: i32, width: f64, height: f64) -> TableCell {
        self.update(|t| {
            let mut cell = Cell::new(width, height, &t.rc);
            cell.transform = t.own_transform();
            t.add_cell(row, column, cell);
        });
        TableCell {
            table: self.clone(),
            key: (row, column),
        }
    }

    /// Puts a copy of `cell`, a cell of this or any other table (or of a
    /// table holding cells made outside any, [`Table::loose`]), at `(row,
    /// column)`, and returns it (matplotlib's `table[row, col] = cell`). A
    /// cell already at that key is replaced and keeps its place among the
    /// [`cell_keys`](Self::cell_keys).
    ///
    /// ```
    /// use pltrs::prelude::*;
    /// use pltrs::table::{Table, TableLoc};
    /// let ax = Figure::new().subplot();
    /// let holder = Table::loose(None, TableLoc::Bottom, None);
    /// let made = holder.add_cell(0, 0, 1.0, 2.0);
    /// made.set_text("moved");
    /// let table = Table::loose(Some(&ax), TableLoc::Bottom, None);
    /// let put = table.put_cell(2, 1, &made);
    /// assert_eq!((put.key(), put.text(), put.height()), ((2, 1), "moved".into(), 2.0));
    /// ```
    pub fn put_cell(&self, row: i32, column: i32, cell: &TableCell) -> TableCell {
        // A cell put in a table is drawn in the table's coordinates, as
        // matplotlib's `Table.__setitem__` gives it the table's transform.
        let mut copy = cell.read(Cell::clone);
        self.update(|t| {
            copy.transform = t.own_transform();
            t.add_cell(row, column, copy);
        });
        TableCell {
            table: self.clone(),
            key: (row, column),
        }
    }

    /// Takes the cell at `(row, column)` out of the table, which lays its
    /// rows and columns out without it at the next draw (matplotlib's
    /// programs delete the cell from `get_celld()`); whether there was one.
    ///
    /// ```
    /// use pltrs::prelude::*;
    /// use pltrs::table::TableOptions;
    /// let ax = Figure::new().subplot();
    /// let table = ax.table(TableOptions::with_text(vec![vec!["a".into(), "b".into()]]))?;
    /// assert!(table.remove_cell(0, 1));
    /// assert_eq!(table.cell_keys(), [(0, 0)]);
    /// assert!(!table.remove_cell(0, 1));
    /// # Ok::<(), pltrs::table::TableError>(())
    /// ```
    pub fn remove_cell(&self, row: i32, column: i32) -> bool {
        let mut removed = false;
        self.update(|t| removed = t.remove_cell(row, column));
        removed
    }

    /// The cell at `(row, column)`, if there is one (matplotlib's
    /// `table[row, col]`).
    ///
    /// ```
    /// use pltrs::prelude::*;
    /// use pltrs::table::TableOptions;
    /// let ax = Figure::new().subplot();
    /// let table = ax.table(TableOptions {
    ///     col_labels: Some(vec!["day".into()]),
    ///     ..TableOptions::with_text(vec![vec!["Mon".into()]])
    /// })?;
    /// let header = table.cell(0, 0).expect("the column header");
    /// header.set_facecolor("#40466e").set_text_color("w");
    /// assert_eq!(header.text(), "day");
    /// assert!(table.cell(3, 0).is_none());
    /// # Ok::<(), pltrs::table::TableError>(())
    /// ```
    pub fn cell(&self, row: i32, column: i32) -> Option<TableCell> {
        self.raw
            .with::<TableArtist, _>(|t| t.cell_index((row, column)).is_some())
            .then(|| TableCell {
                table: self.clone(),
                key: (row, column),
            })
    }
}

/// A handle to one cell of a table (matplotlib's `Cell`): a rectangle,
/// some of whose edges are drawn, with a text inside.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct TableCell {
    table: Table,
    key: (i32, i32),
}

impl TableCell {
    /// The table the cell belongs to.
    pub(super) fn table(&self) -> &Table {
        &self.table
    }

    pub(super) fn read<R>(&self, f: impl FnOnce(&Cell) -> R) -> R {
        self.table.raw.with::<TableArtist, _>(|t| {
            let i = t
                .cell_index(self.key)
                .expect("table cells are never removed");
            f(&t.cells[i].1)
        })
    }

    pub(super) fn update(&self, f: impl FnOnce(&mut Cell)) -> &Self {
        self.table.update(|t| {
            if let Some(i) = t.cell_index(self.key) {
                f(&mut t.cells[i].1);
            }
        });
        self
    }

    /// Its `(row, column)` key.
    pub fn key(&self) -> (i32, i32) {
        self.key
    }

    /// The text.
    pub fn text(&self) -> String {
        self.read(|cell| cell.text.clone())
    }

    /// Replaces the text (matplotlib's `get_text().set_text`).
    pub fn set_text(&self, text: impl Into<String>) -> &Self {
        let text = text.into();
        self.update(|cell| cell.text = text)
    }

    /// The size of the text in points (matplotlib's `get_fontsize`).
    pub fn fontsize(&self) -> f64 {
        self.read(Cell::fontsize)
    }

    /// Sets the size of the text in points (matplotlib's `set_fontsize`).
    pub fn set_fontsize(&self, size: f64) -> &Self {
        let base = self.table.raw.with::<TableArtist, _>(|t| t.rc.font_size);
        self.update(|cell| cell.set_fontsize(size, base))
    }

    /// The font of the text.
    pub fn font(&self) -> FontProperties {
        self.read(Cell::font)
    }

    /// Sets the font of the text: its weight, style, family and size
    /// (matplotlib's `set_text_props` with font keywords).
    pub fn set_font(&self, font: FontProperties) -> &Self {
        self.update(|cell| cell.set_font(font))
    }

    /// Sets the colour of the text (`set_text_props(color=...)`).
    pub fn set_text_color(&self, color: impl Into<Color>) -> &Self {
        let color = color.into();
        self.update(|cell| cell.text_color = color)
    }

    /// Aligns the text to the left, centre or right of the cell, a tenth
    /// of the cell width from the edge it aligns to
    /// (`set_text_props(ha=...)`).
    pub fn set_text_halign(&self, halign: HAlign) -> &Self {
        self.update(|cell| cell.loc = halign)
    }

    /// Sets the background colour.
    pub fn set_facecolor(&self, color: impl Into<Color>) -> &Self {
        let color = color.into();
        self.update(|cell| cell.style.facecolor = Some(color))
    }

    /// Sets the colour of the drawn edges.
    pub fn set_edgecolor(&self, color: impl Into<Color>) -> &Self {
        let color = color.into();
        self.update(|cell| cell.style.edgecolor = Some(color))
    }

    /// Sets the width of the drawn edges in points.
    pub fn set_linewidth(&self, width: f64) -> &Self {
        self.update(|cell| cell.style.linewidth = Some(width))
    }

    /// Sets the opacity of the background and edges; the text keeps its
    /// own.
    pub fn set_alpha(&self, alpha: Option<f64>) -> &Self {
        self.update(|cell| cell.base.alpha = alpha)
    }

    /// Chooses which edges are drawn (matplotlib's `visible_edges`). The
    /// background is filled only when all four are.
    pub fn set_visible_edges(&self, edges: CellEdges) -> &Self {
        self.update(|cell| cell.edges = edges)
    }

    /// The edges drawn.
    pub fn visible_edges(&self) -> CellEdges {
        self.read(|cell| cell.edges)
    }

    /// The outline of the cell in its own unit square, drawing only its
    /// visible edges (matplotlib's `Cell.get_path`; see
    /// [`CellEdges::outline`]).
    pub fn path(&self) -> Path {
        self.visible_edges().outline()
    }

    /// The width in axes fractions.
    pub fn width(&self) -> f64 {
        self.read(|cell| cell.width.get())
    }

    /// Whether the width is one the table set since it was given (see
    /// [`Table::auto_set_column_width`]): when it fitted the column to its
    /// texts, or stretched the table over its box.
    pub fn width_fitted(&self) -> bool {
        self.read(|cell| cell.width_fitted.get())
    }

    /// Whether the height is one the table set since it was given: when
    /// it stretched the table over its box.
    pub fn height_fitted(&self) -> bool {
        self.read(|cell| cell.height_fitted.get())
    }

    /// The height in axes fractions.
    pub fn height(&self) -> f64 {
        self.read(|cell| cell.height.get())
    }

    /// Sets the width in axes fractions.
    pub fn set_width(&self, width: f64) -> &Self {
        self.update(|cell| {
            cell.width.set(width);
            cell.width_fitted.set(false);
        })
    }

    /// Sets the height in axes fractions.
    pub fn set_height(&self, height: f64) -> &Self {
        self.update(|cell| {
            cell.height.set(height);
            cell.height_fitted.set(false);
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::figure::Figure;
    use crate::table::{TableLoc, TableOptions};

    #[test]
    fn cells_are_keyed_like_matplotlib_and_styled_one_by_one() {
        let ax = Figure::new().subplot();
        let table = ax
            .table(TableOptions {
                col_labels: Some(vec!["A".into(), "B".into()]),
                row_labels: Some(vec!["r".into()]),
                ..TableOptions::with_text(vec![vec!["1".into(), "2".into()]])
            })
            .expect("a valid table");
        assert_eq!(table.cell_keys(), [(1, 0), (1, 1), (0, 0), (0, 1), (1, -1)]);
        assert!(table.cell(2, 0).is_none());
        let header = table.cell(0, 1).expect("a header cell");
        header
            .set_text("B2")
            .set_text_color("w")
            .set_facecolor("k")
            .set_linewidth(2.0)
            .set_alpha(Some(0.5))
            .set_visible_edges(CellEdges::OPEN)
            .set_height(0.2);
        assert_eq!(header.text(), "B2");
        header.read(|cell| {
            assert_eq!(cell.text_color, Color::from("w"));
            assert_eq!(cell.style.facecolor, Some(Color::from("k")));
            assert_eq!(
                (cell.style.linewidth, cell.base.alpha),
                (Some(2.0), Some(0.5))
            );
            assert_eq!((cell.edges, cell.height.get()), (CellEdges::OPEN, 0.2));
        });
    }

    #[test]
    fn cells_are_where_they_were_made_until_the_table_places_them() {
        let fig = Figure::new();
        let ax = fig.subplot();
        let rows = vec![vec!["a".into(), "b".into()], vec!["c".into(), "d".into()]];
        let table = ax
            .table(TableOptions::with_text(rows))
            .expect("a valid table");
        let cell = table.cell(0, 1).expect("a cell");
        // matplotlib's cells are made at the origin; `_update_positions`
        // runs when the table is drawn or measured.
        assert_eq!(cell.placed_corner().map(|corner| corner.x), Some(0.0));
        let alone = cell.text_bounds().unwrap().expect("in an axes");
        assert!(alone.x1() < cell.width(), "within the cell at the origin");
        fig.to_png().expect("drawn");
        let placed = cell.placed_corner().expect("placed");
        assert!((placed.x - 0.5).abs() < 1e-9, "the second column");
        // A table removed from its axes keeps its cells where it put them.
        table.remove();
        assert_eq!(cell.placed_corner(), Some(placed));
    }

    #[test]
    fn added_cells_start_from_the_defaults_and_replace_in_place() {
        let ax = Figure::new().subplot();
        let table = ax
            .table(TableOptions {
                cell_loc: Some(HAlign::Left),
                edges: CellEdges::OPEN,
                ..TableOptions::with_text(vec![vec!["1".into(), "2".into()]])
            })
            .expect("a valid table");
        let added = table.add_cell(-3, 5, 0.25, 0.0);
        assert_eq!(added.key(), (-3, 5));
        added.read(|cell| {
            assert_eq!((cell.width.get(), cell.height.get()), (0.25, 0.0));
            assert_eq!((cell.text.as_str(), cell.loc), ("", HAlign::Right));
            assert_eq!(cell.edges, CellEdges::CLOSED, "not the table's edges");
            assert_eq!(cell.style.facecolor, Some(Color::from("w")));
        });
        table.cell(0, 0).expect("a cell").set_text("old");
        let replaced = table.add_cell(0, 0, 0.5, 0.1);
        assert_eq!(replaced.text(), "", "a fresh cell");
        assert_eq!(table.cell_keys(), [(0, 0), (0, 1), (-3, 5)]);
        assert_eq!(table.len(), 3);
    }

    #[test]
    fn cell_handles_follow_keys_after_removals_and_replacements() {
        let table = Table::loose(None, TableLoc::Bottom, None);
        for row in 0..80 {
            table.add_cell(row, -row, f64::from(row), 0.1);
        }
        let last = table.add_cell(i32::MIN, i32::MAX, 0.25, 0.1);
        let middle = table.cell(40, -40).expect("a cell");
        assert!(table.remove_cell(40, -40));
        assert!(!table.remove_cell(40, -40));
        assert!(table.cell(40, -40).is_none());
        middle.set_width(0.5);
        assert_eq!(table.cell(41, -41).expect("next cell").width(), 41.0);
        last.set_width(0.75);
        table.put_cell(40, -40, &last);
        assert_eq!(middle.width(), 0.75);
        table.add_cell(i32::MIN, i32::MAX, 1.0, 0.1);
        assert_eq!(last.width(), 1.0);
        assert_eq!(table.len(), 81);
        assert_eq!(&table.cell_keys()[79..], &[last.key(), middle.key()]);
    }

    #[test]
    fn restored_cells_keep_the_first_match_for_duplicate_keys() {
        use pltrs_core::archive::NoProgram;

        let fig = Figure::new();
        let table = fig
            .subplot()
            .table(TableOptions::with_text(vec![vec!["a".into(); 8]; 10]))
            .expect("a table");
        // Only a malformed archive can supply two cells at the same key.
        table.update(|t| {
            let mut duplicate = t.cells[0].clone();
            "b".clone_into(&mut duplicate.1.text);
            t.cells.push(duplicate);
        });
        let (bytes, externals) = fig.to_archive(&NoProgram).expect("archived");
        let back = Figure::from_archive(&bytes, &externals, &NoProgram).expect("restored");
        let table = &back.axes()[0].tables()[0];
        assert_eq!(table.cell(0, 0).expect("first cell").text(), "a");
        assert!(table.remove_cell(0, 0));
        assert!(table.cell(0, 0).is_none());
        assert_eq!(table.len(), 79);
        assert_eq!(table.cell(9, 7).expect("last cell").text(), "a");
    }
}
