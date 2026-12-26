//! The cells of a table in the order they were added, each found by its
//! `(row, column)`: matplotlib's dictionary of cells.

use std::collections::HashMap;
use std::ops::Deref;

use pltrs_core::archive::{Archive, ArchiveError, Decoder, Encoder};

use super::cell::Cell;

/// The `(row, column)` of a cell.
type Key = (i32, i32);

/// Cells by `(row, column)`, read as a slice in insertion order.
#[derive(Clone, Debug, Default)]
pub(super) struct Cells {
    cells: Vec<(Key, Cell)>,
    /// Where the cell of each key is in `cells`.
    positions: HashMap<Key, usize>,
}

impl Deref for Cells {
    type Target = [(Key, Cell)];

    fn deref(&self) -> &Self::Target {
        &self.cells
    }
}

impl Cells {
    /// Where the cell at `key` is in insertion order.
    pub(super) fn position(&self, key: Key) -> Option<usize> {
        self.positions.get(&key).copied()
    }

    /// The cell at `key`.
    pub(super) fn at(&self, key: Key) -> Option<&Cell> {
        self.position(key).map(|index| &self.cells[index].1)
    }

    /// The cell at `key`, to change it.
    pub(super) fn at_mut(&mut self, key: Key) -> Option<&mut Cell> {
        self.position(key).map(|index| &mut self.cells[index].1)
    }

    /// Every cell in insertion order, to change them.
    pub(super) fn values_mut(&mut self) -> impl Iterator<Item = &mut Cell> {
        self.cells.iter_mut().map(|(_, cell)| cell)
    }

    /// Puts `cell` at `key`. A cell replacing another keeps its place in
    /// the insertion order. Whether there was none.
    pub(super) fn insert(&mut self, key: Key, cell: Cell) -> bool {
        if let Some(old) = self.at_mut(key) {
            *old = cell;
            return false;
        }
        self.positions.insert(key, self.cells.len());
        self.cells.push((key, cell));
        true
    }

    /// Takes the cell at `key` out.
    pub(super) fn remove(&mut self, key: Key) -> Option<Cell> {
        let index = self.positions.remove(&key)?;
        let (_, cell) = self.cells.remove(index);
        self.index_from(index);
        Some(cell)
    }

    /// Notes where the cells from `start` on are.
    fn index_from(&mut self, start: usize) {
        for (index, (key, _)) in self.cells.iter().enumerate().skip(start) {
            self.positions.insert(*key, index);
        }
    }
}

impl Archive for Cells {
    fn encode(&self, encoder: &mut Encoder<'_>) -> Result<(), ArchiveError> {
        self.cells.encode(encoder)
    }

    fn decode(decoder: &mut Decoder<'_>) -> Result<Self, ArchiveError> {
        let mut read = Self {
            cells: Archive::decode(decoder)?,
            positions: HashMap::new(),
        };
        read.index_from(0);
        Ok(read)
    }
}

#[cfg(test)]
mod tests {
    use pltrs_core::archive::{self, NoProgram};

    use super::*;

    fn cell(width: f64) -> Cell {
        Cell::new(width, 1.0, &crate::rc::params())
    }

    /// The keys and widths, after a check that each key finds its cell.
    fn listed(cells: &Cells) -> Vec<(Key, f64)> {
        cells
            .iter()
            .enumerate()
            .map(|(index, (key, cell))| {
                assert_eq!(cells.position(*key), Some(index));
                assert!(std::ptr::eq(cells.at(*key).expect("a cell"), cell));
                (*key, cell.width.get())
            })
            .collect()
    }

    #[test]
    fn cells_keep_the_order_of_a_dictionary() {
        let mut cells = Cells::default();
        for (width, key) in [(1.0, (0, 1)), (2.0, (0, 0)), (3.0, (i32::MIN, i32::MAX))] {
            assert!(cells.insert(key, cell(width)));
        }
        assert!(!cells.insert((0, 0), cell(4.0)), "replaced in its place");
        let far = (i32::MIN, i32::MAX);
        assert_eq!(listed(&cells), [((0, 1), 1.0), ((0, 0), 4.0), (far, 3.0)]);

        assert_eq!(cells.remove((0, 1)).map(|cell| cell.width.get()), Some(1.0));
        assert!(cells.remove((0, 1)).is_none());
        assert!(cells.at((0, 1)).is_none());
        assert_eq!(listed(&cells), [((0, 0), 4.0), (far, 3.0)]);

        assert!(cells.insert((0, 1), cell(5.0)), "added again, at the end");
        cells.at_mut(far).expect("a cell").width.set(6.0);
        assert_eq!(listed(&cells), [((0, 0), 4.0), (far, 6.0), ((0, 1), 5.0)]);
    }

    #[test]
    fn cells_read_back_from_an_archive_are_found() {
        let mut cells = Cells::default();
        for row in 0..5 {
            cells.insert((row, -row), cell(f64::from(row)));
        }
        cells.remove((1, -1));
        let (bytes, externals) = archive::to_bytes(&cells, &NoProgram).expect("archived");
        let mut back: Cells = archive::from_bytes(&bytes, &externals, &NoProgram).expect("read");
        assert_eq!(listed(&back), listed(&cells));
        assert!(back.remove((2, -2)).is_some());
        assert_eq!(listed(&back).len(), 3);
    }
}
