//! Categorical axes (matplotlib's `category` module).

use std::collections::HashMap;

use crate::ticker::{FormattedTicks, Formatter, Locator, TickContext, TickerError};

/// Category names of one axis in order of first appearance; the n-th
/// category sits at position n (matplotlib's `UnitData`).
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Categories {
    names: Vec<String>,
}

pltrs_core::archive_struct!(Categories { names });

impl Categories {
    /// The names, in position order.
    pub fn names(&self) -> &[String] {
        &self.names
    }

    /// The position of `name`, if it is a category.
    pub fn position(&self, name: &str) -> Option<usize> {
        self.names.iter().position(|known| known == name)
    }

    /// The categories `names`, in that order; a repeated name keeps its
    /// first position (matplotlib's `UnitData(names)`).
    ///
    /// ```
    /// use pltrs::units::Categories;
    /// let categories = Categories::from_names(["b", "a", "b"].map(String::from));
    /// assert_eq!(categories.names(), ["b", "a"]);
    /// ```
    pub fn from_names(names: impl IntoIterator<Item = String>) -> Self {
        let mut categories = Self::default();
        for name in names {
            if categories.position(&name).is_none() {
                categories.names.push(name);
            }
        }
        categories
    }

    /// Positions of `names`, adding the unknown ones as new categories.
    pub fn convert(&mut self, names: &[String]) -> Vec<f64> {
        let mut positions = vec![0.0; names.len()];
        // A short search costs less than a hash lookup. On an existing
        // axis, wait until long searches cost about as much as an index.
        let mut comparisons_left = self.names.len().saturating_mul(16);
        for (i, name) in names.iter().enumerate() {
            let index = self.position(name).unwrap_or_else(|| {
                self.names.push(name.clone());
                self.names.len() - 1
            });
            positions[i] = index as f64;
            if index < 32 {
                continue;
            }
            comparisons_left = comparisons_left.saturating_sub(index);
            let next = i + 1;
            if comparisons_left == 0 && names.len() - next >= 32 {
                self.convert_indexed(&names[next..], &mut positions[next..]);
                break;
            }
        }
        positions
    }

    fn convert_indexed(&mut self, names: &[String], positions: &mut [f64]) {
        let mut indices = HashMap::with_capacity(self.names.len());
        for (i, name) in self.names.iter().enumerate() {
            indices.entry(name).or_insert(i);
        }
        // The index borrows the old names. Append new names after the last lookup.
        let mut added = Vec::new();
        for (name, position) in names.iter().zip(positions) {
            let index = indices.entry(name).or_insert_with(|| {
                let i = self.names.len() + added.len();
                added.push(name);
                i
            });
            *position = *index as f64;
        }
        self.names.extend(added.into_iter().cloned());
    }
}

/// A tick at every category (matplotlib's `StrCategoryLocator`).
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct CategoryLocator {
    count: usize,
}

pltrs_core::archive_struct!(CategoryLocator { count });

impl CategoryLocator {
    /// Ticks for the current `categories`.
    pub fn new(categories: &Categories) -> Self {
        Self {
            count: categories.names.len(),
        }
    }
}

impl Locator for CategoryLocator {
    fn tick_values(&self, _: f64, _: f64, _: &TickContext<'_>) -> Result<Vec<f64>, TickerError> {
        Ok((0..self.count).map(|i| i as f64).collect())
    }
}

/// Labels ticks with the name of the category at the nearest position,
/// or nothing between categories (matplotlib's `StrCategoryFormatter`).
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct CategoryFormatter {
    names: Vec<String>,
}

pltrs_core::archive_struct!(CategoryFormatter { names });

impl CategoryFormatter {
    /// Labels for the current `categories`.
    pub fn new(categories: &Categories) -> Self {
        Self {
            names: categories.names.clone(),
        }
    }

    /// The name at the position nearest to `value`, or nothing.
    ///
    /// # Errors
    ///
    /// For a value that is not finite, which Python's `round` refuses
    /// (matplotlib's `ValueError` and `OverflowError`).
    fn label(&self, value: f64) -> Result<String, TickerError> {
        if !value.is_finite() {
            return Err(TickerError::NotAnInteger {
                infinite: value.is_infinite(),
            });
        }
        // Python's round() ties to even.
        let nearest = value.round_ties_even();
        Ok(if nearest >= 0.0 && nearest < self.names.len() as f64 {
            self.names[nearest as usize].clone()
        } else {
            String::new()
        })
    }
}

impl Formatter for CategoryFormatter {
    fn format_ticks(
        &self,
        locs: &[f64],
        _: &TickContext<'_>,
    ) -> Result<FormattedTicks, TickerError> {
        Ok(FormattedTicks {
            labels: locs
                .iter()
                .map(|&value| self.label(value))
                .collect::<Result<_, _>>()?,
            offset: String::new(),
        })
    }

    fn format_data(&self, value: f64, _: &TickContext<'_>) -> Result<String, TickerError> {
        self.label(value)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn names(values: &[&str]) -> Vec<String> {
        values.iter().map(|&v| v.to_owned()).collect()
    }

    #[test]
    fn positions_follow_first_appearance() {
        let mut categories = Categories::default();
        assert_eq!(
            categories.convert(&names(&["north", "south", "east"])),
            [0.0, 1.0, 2.0]
        );
        assert_eq!(categories.convert(&names(&["west", "north"])), [3.0, 0.0]);
        assert_eq!(categories.position("west"), Some(3));
        assert_eq!(categories.position("up"), None);
    }

    #[test]
    fn large_batches_keep_old_positions_and_add_each_new_name_once() {
        let labels: Vec<_> = (0..128).rev().map(|i| format!("station {i}")).collect();
        let mut categories = Categories::default();
        let positions: Vec<_> = (0..128).map(f64::from).collect();
        assert_eq!(categories.convert(&labels), positions);

        let mut batch = labels.clone();
        batch.reverse();
        batch.extend(names(&["東", "", "station 127", "東", "station 0", ""]));
        let mut expected = positions;
        expected.reverse();
        expected.extend([128.0, 129.0, 0.0, 128.0, 127.0, 129.0]);
        assert_eq!(categories.convert(&batch), expected);
        assert_eq!(categories.convert(&batch), expected);
        assert_eq!(categories.convert(&[]), Vec::<f64>::new());
        assert_eq!(&categories.names()[..128], labels);
        assert_eq!(&categories.names()[128..], ["東", ""]);
    }

    #[test]
    fn repeated_names_in_an_archive_keep_their_first_position() {
        let mut categories = Categories {
            names: (0..128).map(|i| i.to_string()).collect(),
        };
        categories.names.push("0".to_owned());
        let mut batch = categories.names.clone();
        batch.push("new".to_owned());
        let positions = categories.convert(&batch);
        assert_eq!(&positions[128..], [0.0, 129.0]);
    }

    #[test]
    fn labels_round_to_the_nearest_category() {
        let mut categories = Categories::default();
        categories.convert(&names(&["a", "b", "c"]));
        let formatter = CategoryFormatter::new(&categories);
        assert_eq!(formatter.label(1.2).unwrap(), "b");
        assert_eq!(formatter.label(0.5).unwrap(), "a");
        assert_eq!(formatter.label(2.5).unwrap(), "c");
        assert_eq!(formatter.label(-1.0).unwrap(), "");
        // Python's round refuses them.
        assert_eq!(
            formatter.label(f64::NAN).unwrap_err(),
            TickerError::NotAnInteger { infinite: false }
        );
        assert_eq!(
            formatter.label(f64::INFINITY).unwrap_err(),
            TickerError::NotAnInteger { infinite: true }
        );
    }
}
