//! The [`Renderer`] implementation: one method per `RendererAgg` entry
//! point, each conditioning and clipping exactly like `_backend_agg.h`.

use std::ops::Range;

use pltrs_core::hatch;
use pltrs_core::path::convert::{SnapMode as PathSnap, VertexSource};
use pltrs_core::{Affine2D, Bbox, Path, PathCode, Point, Rgba};
use pltrs_raster::{Antialias, Clip, ClipBox, FillRule, Pixmap, RasterError, Rgba8};
use pltrs_text::TextRun;
use pltrs_text::tex::{TexError, TexText};

use super::RasterRenderer;
use super::condition::{Conditioning, cached_mask, mpl_round, sketch_params, snap_mode};
use crate::collection::{ItemCycle, PathCollection};
use crate::filter::FilterFn;
use crate::gc::{GraphicsContext, Hatch};
use crate::image::RgbaImage;
use crate::quad_mesh::QuadMesh;
use crate::renderer::{Renderer, draw_text_as_path};

/// Whether an 8-bit colour would draw anything.
fn visible(color: Rgba) -> bool {
    Rgba8::from(color).a != 0
}

impl RasterRenderer {
    /// `RendererAgg::_draw_path`: face, hatch and stroke of an already
    /// conditioned path, under the clip box and mask prepared by the caller.
    fn draw_conditioned(
        &mut self,
        gc: &GraphicsContext,
        path: &Path,
        face: Option<Rgba>,
        rect: Option<ClipBox>,
        masked: bool,
    ) {
        let aa = Antialias::from(gc.antialiased);
        if let Some(face) = face {
            let clip = Clip {
                rect,
                mask: cached_mask(self.clip_cache.as_ref(), masked),
            };
            let result =
                self.painter
                    .fill_path(&mut self.pixmap, path, face, FillRule::NonZero, aa, &clip);
            self.record(result);
        }
        if let Some(spec) = &gc.hatch {
            self.draw_hatch(spec, path, rect, masked);
        }
        if gc.linewidth != 0.0 {
            let style = self.stroke_style(gc);
            let clip = Clip {
                rect,
                mask: cached_mask(self.clip_cache.as_ref(), masked),
            };
            let result = self.painter.stroke_path(
                &mut self.pixmap,
                path,
                gc.stroke_color(),
                &style,
                aa,
                &clip,
            );
            self.record(result);
        }
    }

    fn draw_hatch(&mut self, spec: &Hatch, path: &Path, rect: Option<ClipBox>, masked: bool) {
        let mut fresh = None;
        let tile = if let Some((_, tile)) = self.hatch_tiles.iter().find(|(key, _)| key == spec) {
            tile
        } else {
            let Some(tile) = self.hatch_tile(spec) else {
                return;
            };
            fresh.insert(tile)
        };
        let clip = Clip {
            rect,
            mask: cached_mask(self.clip_cache.as_ref(), masked),
        };
        let result = self.painter.fill_path_with_pattern(
            &mut self.pixmap,
            path,
            tile,
            FillRule::NonZero,
            &clip,
        );
        self.record(result);

        // Collections can alternate hatch colors. Keep two tiles of at most
        // 2 MiB each, enough for a 600 dpi tile and its pattern.
        if let Some(tile) = fresh
            && tile.data().len() + spec.pattern.len() <= 2 * 1024 * 1024
        {
            if self.hatch_tiles.len() == 2 {
                self.hatch_tiles.remove(0);
            }
            self.hatch_tiles.push((spec.clone(), tile));
        }
    }

    // A tile covers one square inch and can exceed the canvas size.
    // Between draws, limit each of the two entries to half the canvas buffer.
    fn trim_hatch_tiles(&mut self) {
        let limit = self.pixmap.data().len() / 2;
        self.hatch_tiles
            .retain(|(key, tile)| tile.data().len() + key.pattern.len() <= limit);
    }

    /// The hatch tile of `spec`: matplotlib's hatch path (density 6) scaled
    /// to an `int(dpi)`-pixel tile, filled and stroked with square caps.
    fn hatch_tile(&mut self, spec: &Hatch) -> Option<Pixmap> {
        let unit = hatch::pattern_path(&spec.pattern, hatch::DEFAULT_DENSITY).ok()?;
        if unit.is_empty() {
            return None;
        }
        let size = self.dpi as u32;
        let s = f64::from(size);
        let tile_path = unit.transformed(&Affine2D::from_values(s, 0.0, 0.0, -s, 0.0, s));
        let linewidth = self.px(spec.linewidth);
        match self.painter.hatch_tile(
            size,
            &tile_path,
            spec.color,
            linewidth,
            Rgba8::TRANSPARENT_WHITE,
        ) {
            Ok(tile) => Some(tile),
            Err(err) => {
                self.errors.push(err);
                None
            }
        }
    }

    /// The marker path in stamp coordinates (`draw_markers`): flipped,
    /// snapped, and moved to pixel centres when not snapping.
    fn marker_geometry(
        &self,
        gc: &GraphicsContext,
        marker: &Path,
        marker_transform: &Affine2D,
    ) -> Path {
        let trans = marker_transform.then(Affine2D::scaling(1.0, -1.0));
        let has_codes = marker.codes().is_some();
        let width = self.px(gc.linewidth);
        let snapped = marker
            .iter_vertices()
            .transform(trans)
            .remove_nans(true, has_codes)
            .snap(snap_mode(gc.snap), marker.len(), width);
        if snapped.is_snapping() {
            return snapped.flatten_curves(true).collect_path();
        }
        // matplotlib shifts the (shared) marker transform by half a pixel
        // after the snapping decision was taken.
        marker
            .iter_vertices()
            .transform(trans.then(Affine2D::translation(0.5, 0.5)))
            .remove_nans(true, has_codes)
            .snap(PathSnap::Never, marker.len(), width)
            .flatten_curves(true)
            .collect_path()
    }

    /// The clip box enlarged for a repeated circle, and its centre before offsets.
    fn marker_region(
        &self,
        gc: &GraphicsContext,
        batch: &PathCollection<'_>,
        rect: ClipBox,
    ) -> Option<(Bbox, Point)> {
        let [path] = batch.paths else {
            return None;
        };
        if batch.offsets.len() < 2
            || batch.path_transforms.len() > 1
            || batch.linewidths.len() > 1
            || batch.facecolors.is_empty()
            || gc.clip_path.is_some()
            || gc.sketch.is_some()
            || gc.hatch.is_some()
            || gc.snap == crate::SnapMode::Always
            || gc.join == crate::JoinStyle::Miter
            || !gc.dashes.is_solid()
            || !batch.dashes.iter().all(crate::Dashes::is_solid)
        {
            return None;
        }
        let own = batch.path_transforms.first().copied().unwrap_or_default();
        let transform = own.agg_then(batch.master_transform);
        let [scale, _, _, _, x, y] = transform.values();
        let r = -path.vertices().first()?.y;
        let radius = (scale * r).abs();
        let width = self.px(*batch.linewidths.first().unwrap_or(&gc.linewidth));
        // A small unsnapped circle stays non-flat under translation.
        if transform != Affine2D::scaling(scale, scale).translate(x, y)
            || !(0.25..=64.0).contains(&radius)
            || !(width == 0.0 || (1e-6..=16.0).contains(&width))
            || path != &Path::circle(Point::ORIGIN, r)
        {
            return None;
        }
        // Subdivision stays in the control box. Allow its diagonal for inner
        // joins, the full stroke width for outer joins and a pixel for rounding.
        let reach = 4.0 * radius + width + 1.0;
        let region = Bbox::from_extents(
            f64::from(rect.x0()) - reach,
            f64::from(rect.y0()) - reach,
            f64::from(rect.x1()) + reach,
            f64::from(rect.y1()) + reach,
        );
        Some((region, transform.translation_part()))
    }
}

impl Renderer for RasterRenderer {
    fn canvas_size(&self) -> (f64, f64) {
        self.size
    }

    fn dpi(&self) -> f64 {
        self.dpi
    }

    fn draw_path(
        &mut self,
        gc: &GraphicsContext,
        path: &Path,
        transform: &Affine2D,
        fill: Option<Rgba>,
    ) {
        let chunked = fill.is_none()
            && gc.hatch.is_none()
            && self.chunksize > 100
            && path.len() > self.chunksize
            && self.simplify.applies_to(path);
        if chunked {
            for chunk in chunks(path, self.chunksize) {
                self.draw_whole_path(gc, &chunk, transform, None);
            }
        } else if (fill.is_some() || gc.hatch.is_some())
            && gc.sketch.is_some_and(|sketch| sketch.scale.is_infinite())
        {
            // Agg rasterizes the fill of an infinite sketch into more cells
            // than it allows, and matplotlib cannot split the path.
            self.errors.push(RasterError::UnsplittablePath {
                filled: fill.is_some(),
                hatched: gc.hatch.is_some(),
                simplifiable: self.simplify.applies_to(path),
            });
        } else {
            self.draw_whole_path(gc, path, transform, fill);
        }
    }

    fn draw_markers(
        &mut self,
        gc: &GraphicsContext,
        marker: &Path,
        marker_transform: &Affine2D,
        path: &Path,
        transform: &Affine2D,
        fill: Option<Rgba>,
    ) {
        let marker_path = self.marker_geometry(gc, marker, marker_transform);
        let to_pixels = transform
            .then(Affine2D::scaling(1.0, -1.0))
            .then(Affine2D::translation(0.5, f64::from(self.height()) + 0.5));
        let positions: Vec<Point> = path
            .iter_vertices()
            .transform(to_pixels)
            .remove_nans(false, false)
            .flatten_curves(true)
            .map(|v| v.point)
            .collect();
        let face = fill.map(|c| gc.fill_color(c)).filter(|c| c.a != 0.0);
        let edge = Some(gc.stroke_color()).filter(|&c| visible(c));
        let style = self.solid_stroke_style(gc);
        let stamp =
            match self
                .painter
                .marker_stamp(&marker_path, face.is_some(), edge.map(|_| &style))
            {
                Ok(stamp) => stamp,
                Err(err) => {
                    self.errors.push(err);
                    return;
                }
            };
        // Markers clip to the clip box inclusively; under a clip path
        // (rasterized unclipped here) the clip box is not applied at all.
        let masked = self.prepare_clip_mask(gc, None);
        let rect = if masked {
            None
        } else {
            self.clip_box(gc).map(ClipBox::inclusive)
        };
        let clip = Clip {
            rect,
            mask: cached_mask(self.clip_cache.as_ref(), masked),
        };
        let result = stamp.draw(&mut self.pixmap, &positions, face, edge, &clip);
        self.record(result);
    }

    fn draw_path_collection(&mut self, gc: &GraphicsContext, collection: &PathCollection<'_>) {
        if collection.is_empty() {
            return;
        }
        let rect = self.clip_box(gc);
        let bounds = rect.unwrap_or_else(|| self.full_box());
        let masked = self.prepare_clip_mask(gc, Some(bounds));
        let clip = collection.facecolors.is_empty() && gc.hatch.is_none();
        let region = self.marker_region(gc, collection, bounds);
        // Look one finite offset ahead, in the same order as items_cycled.
        // Peeking at the items would copy the graphics context at every step.
        let mut following = collection
            .offsets
            .iter()
            .zip(collection.facecolors.iter().cycle())
            .filter(|(p, _)| p.is_finite())
            .skip(1);
        // Stay well inside Agg's fixed-point range.
        let height = f64::from(self.height());
        let bounded = |p: Point| p.x.abs() <= 2e6 && (height - p.y).abs() <= 2e6;
        let mut conditioned = std::mem::take(&mut self.conditioned);
        let mut flattened = std::mem::take(&mut self.flattened);
        for item in collection.items_cycled(gc, ItemCycle::Agg) {
            let transform = self.to_device(&item.transform);
            // A later path with an invalid first point can reuse the previous
            // outline's start. Skip only if the next fill sets a valid start.
            if let Some((region, origin)) = region
                && let Some((&offset, &face)) = following.next()
                && !region.contains(transform.translation_part())
                && bounded(item.transform.translation_part())
                && bounded(origin + offset)
                && !face.is_transparent()
                && visible(gc.fill_color(face))
            {
                continue;
            }
            let conditioning = Conditioning {
                has_codes: true,
                clip,
                snap: snap_mode(item.gc.snap),
                snap_width: self.px(item.gc.linewidth),
                simplify: None,
                sketch: sketch_params(item.gc.sketch),
            };
            self.condition_into(item.path, transform, &conditioning, &mut conditioned);
            // The fill and the stroke would each flatten the curves (of a
            // marker, say) the same way: flatten them once.
            let path = if conditioned.has_curves() {
                conditioned
                    .iter_vertices()
                    .flatten_curves(true)
                    .collect_path_into(&mut flattened);
                &flattened
            } else {
                &conditioned
            };
            let face = item.fill.map(|c| item.gc.fill_color(c));
            self.draw_conditioned(&item.gc, path, face, rect, masked);
        }
        if gc.hatch.is_some() {
            self.trim_hatch_tiles();
        }
        self.conditioned = conditioned;
        self.flattened = flattened;
    }

    fn draw_gouraud_triangles(
        &mut self,
        gc: &GraphicsContext,
        triangles: &[[Point; 3]],
        colors: &[[Rgba; 3]],
        transform: &Affine2D,
    ) {
        let rect = self.clip_box(gc);
        let masked = self.prepare_clip_mask(gc, Some(rect.unwrap_or_else(|| self.full_box())));
        let to_pixels = self.to_device(transform);
        for (triangle, colors) in triangles.iter().zip(colors) {
            let points = triangle.map(|p| to_pixels.agg_transform_point(p));
            if points.iter().any(|p| p.x.is_nan() || p.y.is_nan()) {
                continue;
            }
            let clip = Clip {
                rect,
                mask: cached_mask(self.clip_cache.as_ref(), masked),
            };
            let result = self
                .painter
                .gouraud_triangle(&mut self.pixmap, points, *colors, &clip);
            self.record(result);
        }
    }

    /// matplotlib's wrapper rounds the position and forces the image alpha
    /// to 1 (images arrive with their opacity applied).
    fn draw_image(
        &mut self,
        gc: &GraphicsContext,
        origin: Point,
        image: &RgbaImage,
        _transform: Option<&Affine2D>,
    ) {
        let (Ok(width), Ok(height)) = (u32::try_from(image.width()), u32::try_from(image.height()))
        else {
            return;
        };
        let Ok(source) = Pixmap::from_vec(width, height, image.data().to_vec()) else {
            return;
        };
        let x = mpl_round(origin.x);
        let y = mpl_round(origin.y);
        let top = f64::from(self.height()) - (y + f64::from(height));
        let rect = self.clip_box(gc);
        let raster_box = rect.unwrap_or_else(|| self.full_box());
        let masked = self.prepare_clip_mask(gc, Some(raster_box));
        // Masked images go through the rasterizer clip box; unmasked ones
        // through `renderer_base`, which includes the far edges.
        let clip = if masked {
            Clip {
                rect: Some(raster_box),
                mask: cached_mask(self.clip_cache.as_ref(), true),
            }
        } else {
            Clip::rect(rect.map_or(raster_box, ClipBox::inclusive))
        };
        let result =
            pltrs_raster::draw_image(&mut self.pixmap, &source, x as i32, top as i32, 1.0, &clip);
        self.record(result);
    }

    /// Glyph outlines filled at `FreeType`'s pen positions, unsnapped; see
    /// the `text` module. While the thread draws text as paths
    /// ([`set_texts_as_paths`](super::set_texts_as_paths)), the outlines
    /// `TextToPath` makes are filled as paths instead.
    fn draw_text(&mut self, gc: &GraphicsContext, run: &TextRun, origin: Point, angle: f64) {
        if super::texts_as_paths() {
            draw_text_as_path(self, gc, run, origin, angle);
        } else {
            self.draw_text_run(gc, run, origin, angle);
        }
    }

    /// Glyphs are placed on the 26.6 grid as matplotlib's Agg renderer
    /// rounds them, unless they are drawn as paths.
    fn rounds_glyph_positions(&self) -> bool {
        !super::texts_as_paths()
    }

    /// TeX text from its DVI glyphs or `dvipng`'s image; see the `tex`
    /// module.
    fn draw_tex(
        &mut self,
        gc: &GraphicsContext,
        _run: &TextRun,
        tex: &TexText,
        origin: Point,
        angle: f64,
    ) -> Result<(), TexError> {
        self.draw_tex_text(gc, tex, origin, angle)
    }

    /// Fill snapped rectangles directly. For other meshes, draw the
    /// outlines in Agg order, one block at a time when colours permit.
    fn draw_quad_mesh(&mut self, gc: &GraphicsContext, mesh: &QuadMesh<'_>) {
        let cells = mesh.cell_count();
        if cells == 0 || self.draw_snapped_mesh(gc, mesh) {
            return;
        }
        let widths = [gc.linewidth];
        let flags = [mesh.antialiased];
        let splits = |colors: &[Rgba]| colors.len() <= 1 || colors.len() == cells;
        if !(splits(mesh.facecolors) && splits(mesh.edgecolors)) {
            let paths = mesh.agg_cell_paths();
            self.draw_path_collection(gc, &mesh.collection(&paths, &widths, &flags));
            return;
        }
        let mut paths = Vec::new();
        for start in (0..cells).step_by(MESH_BLOCK) {
            let block = start..cells.min(start + MESH_BLOCK);
            mesh.agg_cell_paths_into(block.clone(), &mut paths);
            let collection = PathCollection {
                facecolors: block_colors(mesh.facecolors, &block),
                edgecolors: block_colors(mesh.edgecolors, &block),
                ..mesh.collection(&paths, &widths, &flags)
            };
            self.draw_path_collection(gc, &collection);
        }
    }

    fn start_filter(&mut self) {
        self.start_filtering();
    }

    fn stop_filter(&mut self, filter: &FilterFn<'_>) {
        self.stop_filtering(filter);
    }

    /// Agg composites each image straight onto the canvas.
    fn option_image_nocomposite(&self) -> bool {
        true
    }
}

/// Cells of a quad mesh drawn as one path collection.
const MESH_BLOCK: usize = 4096;

/// The colours of the cells in `block`: their own when given per cell,
/// else the one colour (or none) for all.
fn block_colors<'a>(colors: &'a [Rgba], block: &Range<usize>) -> &'a [Rgba] {
    if colors.len() > 1 {
        &colors[block.clone()]
    } else {
        colors
    }
}

impl RasterRenderer {
    /// With no stroke, both Auto and Always snap the four sides of a
    /// rectangle to pixel edges. Each pixel then has full or zero coverage
    /// with either antialiasing setting.
    fn draw_snapped_mesh(&mut self, gc: &GraphicsContext, mesh: &QuadMesh<'_>) -> bool {
        if gc.snap == crate::gc::SnapMode::Never
            || gc.clip_path.is_some()
            || gc.hatch.is_some()
            || gc.sketch.is_some()
            || gc.alpha.is_some()
            || !mesh.edgecolors.is_empty()
            || mesh.facecolors.is_empty()
            || !mesh.master_transform.is_separable()
        {
            return false;
        }
        let stride = mesh.columns + 1;
        let first = &mesh.coordinates[..stride];
        let rows = mesh.coordinates.chunks_exact(stride);
        if !rows.clone().all(|row| {
            row.iter()
                .zip(first)
                .all(|(&p, q)| p == Point::new(q.x, row[0].y))
        }) {
            return false;
        }
        if !mesh
            .facecolors
            .iter()
            .take(mesh.cell_count())
            .all(|c| c.a >= 1.0 || c.is_transparent())
        {
            return false;
        }

        let clip = self.clip_box(gc).unwrap_or_else(|| self.full_box());
        let device = self.to_device(&mesh.master_transform);
        let xs = first.iter().map(|&p| device.agg_transform_point(p).x);
        let ys = rows.map(|row| device.agg_transform_point(row[0]).y);
        let Some(mut columns) = mesh_spans(xs, clip.x0(), clip.x1(), self.width()) else {
            return false;
        };
        let Some(rows) = mesh_spans(ys, clip.y0(), clip.y1(), self.height()) else {
            return false;
        };

        // Reuse up to one block of visible columns across rows. Read any
        // remaining columns in order, even when the grid folds back.
        let mut cached = Vec::new();
        if cached
            .try_reserve_exact(mesh.columns.min(MESH_BLOCK))
            .is_ok()
        {
            cached.extend(columns.by_ref().take(MESH_BLOCK));
        }
        let width = self.width() as usize;
        let pixels = self.pixmap.data_mut().as_chunks_mut::<4>().0;
        for (row, vertical) in rows {
            for (col, horizontal) in cached.iter().cloned().chain(columns.clone()) {
                let face = mesh.facecolors[(row * mesh.columns + col) % mesh.facecolors.len()];
                if face.is_transparent() {
                    continue;
                }
                let color = face.to_rgba8();
                for y in vertical.clone() {
                    let start = y * width;
                    pixels[start + horizontal.start..start + horizontal.end].fill(color);
                }
            }
        }
        true
    }

    /// Draws `path` in one piece (matplotlib's `_renderer.draw_path`).
    fn draw_whole_path(
        &mut self,
        gc: &GraphicsContext,
        path: &Path,
        transform: &Affine2D,
        fill: Option<Rgba>,
    ) {
        let face = fill.map(|c| gc.fill_color(c)).filter(|c| c.a != 0.0);
        let rect = self.clip_box(gc);
        let masked = self.prepare_clip_mask(gc, Some(rect.unwrap_or_else(|| self.full_box())));
        let clip = face.is_none() && gc.hatch.is_none();
        let snap_width = if gc.stroke_color().a == 0.0 {
            0.0
        } else {
            self.px(gc.linewidth)
        };
        let conditioning = Conditioning {
            has_codes: path.codes().is_some(),
            clip,
            snap: snap_mode(gc.snap),
            snap_width,
            simplify: if clip {
                self.simplify.for_path(path)
            } else {
                None
            },
            sketch: sketch_params(gc.sketch),
        };
        let mut conditioned = std::mem::take(&mut self.conditioned);
        self.condition_into(
            path,
            self.to_device(transform),
            &conditioning,
            &mut conditioned,
        );
        self.draw_conditioned(gc, &conditioned, face, rect, masked);
        if gc.hatch.is_some() {
            self.trim_hatch_tiles();
        }
        self.conditioned = conditioned;
    }
}

/// Check every edge before drawing. Keep only the previous edge so a long
/// row or column needs constant space even when most cells snap flat.
fn mesh_spans(
    values: impl Iterator<Item = f64> + Clone,
    low: i32,
    high: i32,
    size: u32,
) -> Option<impl Iterator<Item = (usize, Range<usize>)> + Clone> {
    // Agg clamps the 8-bit subpixel coordinates at 2^30 - 1.
    const MAX_EDGE: f64 = ((1 << 22) - 1) as f64;
    let snapped = values.map(|v| (v + 0.5).floor());
    if !snapped
        .clone()
        .all(|edge| (-MAX_EDGE..=MAX_EDGE).contains(&edge))
    {
        return None;
    }
    // The clip box can extend beyond the canvas.
    let mut edges =
        snapped.map(move |v| (v as i32).clamp(low, high).clamp(0, size as i32) as usize);
    let mut previous = edges.next()?;
    let spans = edges.map(move |edge| {
        let span = previous.min(edge)..previous.max(edge);
        previous = edge;
        span
    });
    Some(spans.enumerate().filter(|(_, span)| !span.is_empty()))
}

/// The pieces matplotlib's `RendererAgg.draw_path` splits a long path into
/// for `agg.path.chunksize`: equal runs of vertices, each starting with a
/// move, where the vertex before each run's start is left out.
fn chunks(path: &Path, chunksize: usize) -> Vec<Path> {
    let points = path.len();
    let count = points.div_ceil(chunksize);
    let size = points.div_ceil(count);
    let starts: Vec<usize> = (0..points).step_by(size).collect();
    starts
        .iter()
        .enumerate()
        .map(|(i, &start)| {
            let end = starts.get(i + 1).map_or(points, |next| next - 1);
            let vertices = path.vertices()[start..end].to_vec();
            match path.codes() {
                Some(codes) => {
                    let mut codes = codes[start..end].to_vec();
                    if let Some(first) = codes.first_mut() {
                        *first = PathCode::MoveTo;
                    }
                    Path::new(vertices, codes).expect("chunks start with a move")
                }
                None => Path::polyline(vertices),
            }
        })
        .collect()
}
