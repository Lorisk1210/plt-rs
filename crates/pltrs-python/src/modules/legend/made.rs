//! The handles of legend entries as Python finds and makes them: those of
//! the containers of an axes (matplotlib's containers are handles), and
//! entries whose artists a handler of the program's made (the
//! `legend_artist` of a Python handler), which cross as `("made",
//! [(artist, follows), ...])`, each artist's native object with how it
//! follows the handle box (`"box"`, `"offsets"` or `"own"`), and come back
//! as the artists the legend draws in each entry (`entry_artists`).

use pltrs::artist::{ArtistId, RawHandle};
use pltrs::container::Container;
use pltrs::legend::{Attach, Legend, LegendHandle};

use crate::binding::prelude::*;

/// How a made artist follows the handle box, by name.
fn attach(name: &str) -> PyResult<Attach> {
    match name {
        "box" => Ok(Attach::Transform),
        "offsets" => Ok(Attach::Offsets),
        "own" => Ok(Attach::Own),
        _ => Err(PyErr::value_error(format!(
            "{name:?} is not a way to follow a handle box"
        ))),
    }
}

/// The entry drawn by `artists`, which move into the legend made with it.
pub(super) fn made_handle(artists: Vec<(RawHandle, String)>) -> PyResult<LegendHandle> {
    let artists = artists
        .into_iter()
        .map(|(artist, follows)| Ok((artist, attach(&follows)?)))
        .collect::<PyResult<Vec<_>>>()?;
    Ok(LegendHandle::made(artists)?)
}

/// The handle a legend shows `container` with (matplotlib's containers
/// are legend handles).
fn container_entry(container: Native<Container>) -> PyResult<LegendHandle> {
    Ok(LegendHandle::from(&*container.borrow()))
}

/// The artist id used to index the containers of one axes.
fn container_key(entry: Native<LegendHandle>) -> PyResult<Option<u32>> {
    Ok(entry.borrow().container_artist_id().map(ArtistId::index))
}

/// The label recorded by the axes, before any Python label changes.
fn container_label(container: Native<Container>) -> PyResult<String> {
    Ok(container.borrow().label().unwrap_or_default().to_owned())
}

/// Whether two handles with the same key show the same container.
fn same_entry(left: Native<LegendHandle>, right: Native<LegendHandle>) -> PyResult<bool> {
    Ok(*left.borrow() == *right.borrow())
}

/// The artists drawing the handle of each entry of `legend`, in entry
/// order.
fn entry_artists(legend: Legend) -> PyResult<Vec<Vec<RawHandle>>> {
    Ok(legend.entry_artists())
}

/// Registers the module's functions.
pub(super) fn register(module: &Module<'_>) -> PyResult<()> {
    module.add("container_entry", container_entry)?;
    module.add("container_key", container_key)?;
    module.add("container_label", container_label)?;
    module.add("same_entry", same_entry)?;
    module.add("entry_artists", entry_artists)
}
