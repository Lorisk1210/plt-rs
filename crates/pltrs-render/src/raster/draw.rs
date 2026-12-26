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
use crate::gc::GraphicsContext;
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
        if let Some(tile) = self.hatch_tile(gc) {
            let clip = Clip {
                rect,
                mask: cached_mask(self.clip_cache.as_ref(), masked),
            };
            let result = self.painter.fill_path_with_pattern(
                &mut self.pixmap,
                path,
                &tile,
                FillRule::NonZero,
                &clip,
            );
            self.record(result);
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

    /// The hatch tile of `gc`: matplotlib's hatch path (density 6) scaled
    /// to an `int(dpi)`-pixel tile, filled and stroked with square caps.
    fn hatch_tile(&mut self, gc: &GraphicsContext) -> Option<Pixmap> {
        let spec = gc.hatch.as_ref()?;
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

    /// The clip box enlarged to include every offset where the marker can draw.
    fn marker_region(
        &self,
        gc: &GraphicsContext,
        batch: &PathCollection<'_>,
        rect: ClipBox,
    ) -> Option<Bbox> {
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
            || !gc.dashes.is_solid()
            || !batch.dashes.iter().all(crate::Dashes::is_solid)
        {
            return None;
        }
        let own = batch.path_transforms.first().copied().unwrap_or_default();
        let [a, b, c, d, _, _] = own.agg_then(batch.master_transform).values();
        let linear = Affine2D::from_values(a, b, c, d, 0.0, 0.0);
        let width = self.px(*batch.linewidths.first().unwrap_or(&gc.linewidth));
        let reach = marker_reach(path, linear, gc, width)?;
        Some(Bbox::from_extents(
            f64::from(rect.x0()) - reach,
            f64::from(rect.y0()) - reach,
            f64::from(rect.x1()) + reach,
            f64::from(rect.y1()) + reach,
        ))
    }
}

/// A bound in pixels for a small closed marker with a solid stroke.
/// Leave complex shapes and extreme sizes to the rasterizer's cell limit checks.
fn marker_reach(path: &Path, linear: Affine2D, gc: &GraphicsContext, width: f64) -> Option<f64> {
    // Closures keep their untransformed coordinates. A truncated curve can
    // read a point at the origin. Neither can supply a control point here.
    let [PathCode::MoveTo, middle @ .., PathCode::ClosePoly] = path.codes()? else {
        return None;
    };
    if path.len() > 64
        || middle.contains(&PathCode::ClosePoly)
        || path.segments().last() != Some(pltrs_core::Segment::Close)
        || !(width == 0.0 || (1e-6..=16.0).contains(&width))
    {
        return None;
    }
    let mut radius = 0.0_f64;
    for &vertex in path.vertices() {
        let p = linear.agg_transform_point(vertex);
        if !p.is_finite() {
            return None;
        }
        radius = radius.max(p.x.abs()).max(p.y.abs());
    }
    if radius > 64.0 {
        return None;
    }
    // At nearly straight round and bevel joins Agg intersects two offset
    // lines without a miter limit. Only bound unsnapped circles in this case.
    if width != 0.0 && gc.join != crate::JoinStyle::Miter {
        let [a, _, _, d, _, _] = linear.values();
        if gc.snap == crate::SnapMode::Always
            || !linear.is_separable()
            || !(0.5..=2.0).contains(&(a / d).abs())
            || radius < 0.25
            || path != &Path::circle(Point::ORIGIN, -path.vertices()[0].y)
        {
            return None;
        }
    }
    // Snapping moves each coordinate by at most one pixel. Subdivision
    // stays inside the control box. Allow its diagonal for inner joins
    // and half the width times the miter limit (the width) for outer joins.
    Some(4.0 * (radius + 1.0) + width.max(0.5 * width * width))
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
        let mut conditioned = std::mem::take(&mut self.conditioned);
        let mut flattened = std::mem::take(&mut self.flattened);
        for item in collection.items_cycled(gc, ItemCycle::Agg) {
            let transform = self.to_device(&item.transform);
            let center = transform.translation_part();
            // Stay well inside Agg's fixed-point range.
            if let Some(region) = region
                && center.x.abs() <= 2e6
                && center.y.abs() <= 2e6
                && !region.contains(center)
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

    /// Agg's quad mesh generator walks every cell down its first column
    /// first. Colours given per cell (or one for all) are split with the
    /// cells, which are then drawn a block at a time, so that their
    /// outlines need not all exist at once.
    fn draw_quad_mesh(&mut self, gc: &GraphicsContext, mesh: &QuadMesh<'_>) {
        let widths = [gc.linewidth];
        let flags = [mesh.antialiased];
        let cells = mesh.cell_count();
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
        self.conditioned = conditioned;
    }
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
