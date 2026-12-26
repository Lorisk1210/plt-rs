//! Behavioural tests of the raster backend; pixel parity with matplotlib
//! is checked by `tests/agg_backend.rs`.

use pltrs_core::{Affine2D, Bbox, Path, Point, Rgba};

use super::*;
use crate::gc::{GraphicsContext, SnapMode};
use crate::quad_mesh::QuadMesh;
use crate::renderer::Renderer;

fn square(x0: f64, y0: f64, x1: f64, y1: f64) -> Path {
    Path::polygon([
        Point::new(x0, y0),
        Point::new(x1, y0),
        Point::new(x1, y1),
        Point::new(x0, y1),
    ])
}

fn alpha_at(r: &RasterRenderer, x: u32, y: u32) -> u8 {
    r.pixmap().pixel(x, y).expect("in bounds").a
}

fn hatched(pattern: &str, color: Rgba, linewidth: f64) -> GraphicsContext {
    GraphicsContext {
        linewidth: 0.0,
        hatch: Some(Hatch {
            pattern: pattern.into(),
            color,
            linewidth,
        }),
        ..GraphicsContext::default()
    }
}

#[test]
fn hatch_tiles_follow_the_style_and_use_the_current_clip() {
    let path = square(0.0, 0.0, 48.0, 48.0);
    let ink = Rgba::BLACK.with_alpha(0.5);
    for dpi in [72.0, 100.75] {
        let mut r = RasterRenderer::new(160.0, 160.0, dpi).unwrap();
        let base = hatched("//", ink, 1.0);
        for mut gc in [
            base.clone(),
            hatched("//", Rgba::BLACK, 1.0),
            base.clone(),
            hatched("//", ink, 2.0),
            hatched("xxoo", ink, 2.0),
            hatched("xxoo", Rgba::TRANSPARENT, 2.0),
            base,
        ] {
            r.clear();
            r.draw_path(&gc, &path, &Affine2D::translation(200.0, 0.0), None);
            gc.clip_rect = Some(Bbox::from_extents(2.0, 2.0, 42.0, 42.0));
            gc.clip_path = Some(ClipPath::new(
                square(0.0, 0.0, 24.0, 48.0),
                Affine2D::identity(),
            ));
            let mut fresh = RasterRenderer::new(160.0, 160.0, dpi).unwrap();
            for renderer in [&mut r, &mut fresh] {
                renderer.draw_path(&gc, &path, &Affine2D::identity(), None);
                assert_eq!(renderer.take_errors(), []);
            }
            assert_eq!(r.pixmap(), fresh.pixmap());
        }
        assert_eq!(r.hatch_tiles.len(), 2);
    }
}

#[test]
fn empty_and_invalid_hatches_do_not_reuse_a_previous_tile() {
    let mut r = RasterRenderer::new(160.0, 160.0, 100.0).unwrap();
    let path = square(0.0, 0.0, 32.0, 32.0);
    let draw = |r: &mut RasterRenderer, pattern| {
        r.draw_path(
            &hatched(pattern, Rgba::BLACK, 1.0),
            &path,
            &Affine2D::identity(),
            None,
        );
    };
    draw(&mut r, "/");
    r.clear();
    for pattern in ["", "?", &"o".repeat(100)] {
        draw(&mut r, pattern);
    }
    assert_eq!(r.hatch_tiles.len(), 1);
    assert_eq!(r.take_errors(), []);
    assert_eq!(
        r.pixmap(),
        &Pixmap::filled(160, 160, Rgba8::TRANSPARENT_WHITE).unwrap()
    );
}

#[test]
fn small_canvases_release_large_tiles_after_a_path_or_collection() {
    use crate::collection::PathCollection;

    let mut r = RasterRenderer::new(128.0, 128.0, 600.0).unwrap();
    let gc = hatched("//", Rgba::BLACK, 1.0);
    let path = square(0.0, 0.0, 60.0, 60.0);
    let offsets = [Point::ORIGIN, Point::new(64.0, 64.0)];
    for p in offsets {
        r.draw_path(&gc, &path, &Affine2D::translation(p.x, p.y), None);
        assert_eq!(r.hatch_tiles, []);
    }
    let expected = r.pixmap().clone();
    r.clear();
    let collection = PathCollection {
        paths: &[path],
        offsets: &offsets,
        hatchcolors: &[Rgba::BLACK],
        ..PathCollection::default()
    };
    r.draw_path_collection(&gc, &collection);
    assert_eq!(r.pixmap(), &expected);
    assert_eq!(r.hatch_tiles, []);
    assert_eq!(r.take_errors(), []);
}

#[test]
fn large_hatch_tiles_draw_without_retention_and_failures_repeat() {
    let gc = hatched("/", Rgba::BLACK, 1.0);
    let path = square(0.0, 0.0, 256.0, 256.0);
    // This tile fits in half the canvas buffer but exceeds the 2 MiB limit.
    let mut r = RasterRenderer::new(1536.0, 1536.0, 1024.0).unwrap();
    r.draw_path(&gc, &path, &Affine2D::identity(), None);
    let (pixels, _) = r.pixmap().data().as_chunks::<4>();
    assert!(pixels.iter().any(|p| p[3] != 0));
    assert_eq!(r.hatch_tiles, []);
    assert_eq!(r.take_errors(), []);

    let size = pltrs_raster::MAX_DIMENSION;
    let mut r = RasterRenderer::new(32.0, 32.0, f64::from(size)).unwrap();
    for _ in 0..2 {
        r.draw_path(&gc, &path, &Affine2D::identity(), None);
        assert_eq!(
            r.take_errors(),
            [RasterError::InvalidDimensions {
                width: size,
                height: size
            }]
        );
        assert_eq!(r.hatch_tiles, []);
    }
}

#[test]
fn text_is_drawn_as_paths_while_the_thread_asks() {
    use pltrs_text::{FontQuery, FontRequest, TextEngine};

    let request = FontRequest::new(FontQuery {
        size: 20.0,
        ..FontQuery::families(["DejaVu Sans"])
    });
    let run = TextEngine::global()
        .layout_line("fi", &request, 72.0)
        .expect("bundled font");
    let gc = GraphicsContext::default();
    let origin = Point::new(5.0, 8.0);
    set_texts_as_paths(Some(Rc::new(|| true)));
    let mut paths = RasterRenderer::new(40.0, 30.0, 72.0).unwrap();
    paths.draw_text(&gc, &run, origin, 0.0);
    set_texts_as_paths(None);
    let mut expected = RasterRenderer::new(40.0, 30.0, 72.0).unwrap();
    crate::renderer::draw_text_as_path(&mut expected, &gc, &run, origin, 0.0);
    assert_eq!(paths.pixmap(), expected.pixmap());
    assert!(paths.pixmap().data().iter().any(|&byte| byte != 0));
    let mut glyphs = RasterRenderer::new(40.0, 30.0, 72.0).unwrap();
    glyphs.draw_text(&gc, &run, origin, 0.0);
    assert!(glyphs.pixmap().data().iter().any(|&byte| byte != 0));
}

#[test]
fn construction_validates_and_truncates() {
    assert!(matches!(
        RasterRenderer::new(10.0, 10.0, 0.0),
        Err(RasterBackendError::Dpi(_))
    ));
    let r = RasterRenderer::new(640.000_000_000_000_1, 480.9, 100.0).unwrap();
    assert_eq!((r.pixmap().width(), r.pixmap().height()), (640, 480));
    assert_eq!(r.canvas_size(), (640.000_000_000_000_1, 480.9));
    assert_eq!(
        r.pixmap().pixel(0, 0),
        Some(pltrs_raster::Rgba8::TRANSPARENT_WHITE)
    );
}

#[test]
fn draws_in_display_coordinates_with_y_up() {
    let mut r = RasterRenderer::new(10.0, 10.0, 72.0).unwrap();
    let gc = GraphicsContext {
        linewidth: 0.0,
        ..GraphicsContext::default()
    };
    r.draw_path(
        &gc,
        &square(0.0, 0.0, 4.0, 2.0),
        &Affine2D::identity(),
        Some(Rgba::BLACK),
    );
    // The bottom-left square ends up in the bottom rows of the buffer.
    assert_eq!(alpha_at(&r, 1, 9), 255);
    assert_eq!(alpha_at(&r, 1, 0), 0);
    assert_eq!(r.take_errors(), []);
}

#[test]
fn infinite_sketches_of_filled_paths_exceed_aggs_cell_limit() {
    let mut r = RasterRenderer::new(10.0, 10.0, 72.0).unwrap();
    let sketch = |scale| crate::gc::Sketch {
        scale,
        length: 128.0,
        randomness: 16.0,
    };
    let gc = GraphicsContext {
        sketch: Some(sketch(f64::INFINITY)),
        ..GraphicsContext::default()
    };
    let path = square(0.0, 0.0, 4.0, 2.0);
    r.draw_path(&gc, &path, &Affine2D::identity(), None);
    assert_eq!(r.take_errors(), [], "a stroke alone stays within it");
    r.draw_path(&gc, &path, &Affine2D::identity(), Some(Rgba::BLACK));
    let errors = r.take_errors();
    assert_eq!(
        errors,
        [RasterError::UnsplittablePath {
            filled: true,
            hatched: false,
            simplifiable: false,
        }]
    );
    assert_eq!(
        errors[0].to_string(),
        "Exceeded cell block limit in Agg, however for the following reasons:\n\n\
         - cannot split filled path\n- path.should_simplify is False\n\n\
         we cannot automatically split up this path to draw.\n\n\
         Please manually simplify your path."
    );
    let nan = GraphicsContext {
        sketch: Some(sketch(f64::NAN)),
        ..GraphicsContext::default()
    };
    r.draw_path(&nan, &path, &Affine2D::identity(), Some(Rgba::BLACK));
    assert_eq!(r.take_errors(), [], "a NaN sketch stays within it");
}

#[test]
fn repeated_markers_keep_edge_pixels_and_cycle_colours_at_the_clip() {
    let paths = [Path::unit_circle(), Path::unit_circle()];
    let gc = GraphicsContext {
        clip_rect: Some(Bbox::from_extents(8.4, 5.2, 40.2, 27.1)),
        ..GraphicsContext::default()
    };
    let offsets = [
        Point::new(-200.0, 10.0),
        Point::new(1.0, 12.0),
        Point::new(f64::NAN, 4.0),
        Point::new(20.0, 31.0),
        Point::new(44.0, 12.0),
        Point::new(20.0, 0.0),
        Point::new(10.0, 1e30),
    ];
    let collection = crate::PathCollection {
        paths: &paths[..1],
        master_transform: Affine2D::translation(1.0, -0.5),
        path_transforms: &[Affine2D::scaling(5.0, 5.0)],
        offsets: &offsets,
        facecolors: &[Rgba::WHITE, Rgba::BLACK],
        edgecolors: &[Rgba::BLACK, Rgba::WHITE],
        linewidths: &[3.0],
        ..crate::PathCollection::default()
    };
    let mut repeated = RasterRenderer::new(48.0, 32.0, 72.0).unwrap();
    repeated.draw_path_collection(&gc, &collection);
    // Two paths force the rasterizer to condition every item.
    let mut all = RasterRenderer::new(48.0, 32.0, 72.0).unwrap();
    all.draw_path_collection(
        &gc,
        &crate::PathCollection {
            paths: &paths,
            ..collection
        },
    );
    assert!(
        alpha_at(&repeated, 8, 20) > 0,
        "only the stroke reaches the clip"
    );
    assert_eq!(repeated.pixmap(), all.pixmap());
    assert_eq!(repeated.take_errors(), all.take_errors());
}

#[test]
fn offscreen_markers_preserve_the_start_of_the_next_outline() {
    let paths = [Path::unit_circle(), Path::unit_circle()];
    let p = Point::new;
    // The first edge overflows when the painter expands the triangle.
    // The invalid move leaves the start of the preceding outline in use.
    let triangle = [p(-f64::MAX, 1.0), p(f64::MAX, 1.0), p(10.0, 12.0)];
    let gc = GraphicsContext::default();
    let check = |offsets: &[Point], radius, faces: &[Rgba]| {
        let draw = |paths: &[Path]| {
            let mut r = RasterRenderer::new(16.0, 16.0, 100.0).unwrap();
            r.draw_path_collection(
                &gc,
                &crate::PathCollection {
                    paths,
                    offsets,
                    path_transforms: &[Affine2D::scaling(radius, radius)],
                    facecolors: faces,
                    ..crate::PathCollection::default()
                },
            );
            r.draw_gouraud_triangles(&gc, &[triangle], &[[Rgba::BLACK; 3]], &Affine2D::IDENTITY);
            assert_eq!(r.take_errors(), []);
            r.into_pixmap()
        };
        assert_eq!(draw(&paths[..1]), draw(&paths));
    };
    check(&[p(7.0, 7.0), p(150.0, 7.0)], 1.0, &[Rgba::BLACK]);
    check(
        &[p(0.0, 0.0), p(50.0, 7.0), p(f64::NAN, 3.0)],
        5.0,
        &[Rgba::BLACK],
    );
    for alpha in [0.0, 0.1 / 255.0] {
        check(
            &[p(200.0, 18.0), p(f64::NAN, 1.0), p(500.0, 60.0)],
            5.0,
            &[Rgba::BLACK, Rgba::BLACK, Rgba::WHITE.with_alpha(alpha)],
        );
    }
}

#[test]
fn an_offscreen_marker_can_have_a_visible_miter() {
    let gc = GraphicsContext {
        join: crate::JoinStyle::Miter,
        linewidth: 10.0,
        ..GraphicsContext::default()
    };
    let tip = Path::polygon([
        Point::new(0.0, -0.12),
        Point::new(1.0, 0.0),
        Point::new(0.0, 0.12),
    ]);
    let mut r = RasterRenderer::new(20.0, 20.0, 72.0).unwrap();
    r.draw_path_collection(
        &gc,
        &crate::PathCollection {
            paths: &[tip],
            offsets: &[Point::new(-30.0, 10.0), Point::new(300.0, 10.0)],
            facecolors: &[Rgba::WHITE],
            edgecolors: &[Rgba::BLACK],
            ..crate::PathCollection::default()
        },
    );
    assert!(alpha_at(&r, 1, 10) > 0);
    assert_eq!(r.take_errors(), []);
}

#[test]
fn offscreen_markers_report_each_clip_mask_size_error() {
    let mut r = RasterRenderer::new(10.0, 10.0, 72.0).unwrap();
    let gc = GraphicsContext {
        clip_path: Some(crate::ClipPath::new(
            Path::unit_rectangle(),
            Affine2D::IDENTITY,
        )),
        ..GraphicsContext::default()
    };
    let markers = crate::PathCollection {
        paths: &[Path::unit_circle()],
        offsets: &[Point::new(-200.0, 0.0), Point::new(500.0, 200.0)],
        facecolors: &[Rgba::BLACK],
        ..crate::PathCollection::default()
    };
    r.draw_path_collection(&gc, &markers);
    assert_eq!(r.take_errors(), []);
    *r.pixmap_mut() = Pixmap::new(12, 12).unwrap();
    r.draw_path_collection(&gc, &markers);
    let error = RasterError::MaskSize {
        mask: (10, 10),
        target: (12, 12),
    };
    assert_eq!(r.take_errors(), [error.clone(), error]);
}

#[test]
fn clip_rect_and_clip_path_restrict_drawing() {
    let mut r = RasterRenderer::new(20.0, 20.0, 72.0).unwrap();
    let gc = GraphicsContext {
        linewidth: 0.0,
        clip_rect: Some(Bbox::from_extents(0.0, 0.0, 10.0, 20.0)),
        clip_path: Some(crate::gc::ClipPath::new(
            square(0.0, 0.0, 20.0, 10.0),
            Affine2D::identity(),
        )),
        ..GraphicsContext::default()
    };
    r.draw_path(
        &gc,
        &square(0.0, 0.0, 20.0, 20.0),
        &Affine2D::identity(),
        Some(Rgba::BLACK),
    );
    assert_eq!(alpha_at(&r, 5, 15), 255);
    assert_eq!(alpha_at(&r, 15, 15), 0, "outside the clip rectangle");
    assert_eq!(alpha_at(&r, 5, 5), 0, "outside the clip path");
}

#[test]
fn markers_images_and_triangles_draw() {
    let mut r = RasterRenderer::new(20.0, 20.0, 72.0).unwrap();
    let gc = GraphicsContext::default();
    let positions = Path::polyline(vec![
        Point::new(5.0, 5.0),
        Point::new(f64::NAN, 1.0),
        Point::new(15.0, 15.0),
    ]);
    r.draw_markers(
        &gc,
        &square(-2.0, -2.0, 2.0, 2.0),
        &Affine2D::identity(),
        &positions,
        &Affine2D::identity(),
        Some(Rgba::opaque(1.0, 0.0, 0.0)),
    );
    assert_eq!(r.pixmap().pixel(5, 14).unwrap().r, 255);
    assert_eq!(alpha_at(&r, 10, 10), 0);

    let image = RgbaImage::new(2, 1, vec![0, 0, 255, 255, 0, 255, 0, 255]).unwrap();
    r.draw_image(&gc, Point::new(0.0, 0.0), &image, None);
    assert_eq!(r.pixmap().pixel(0, 19).unwrap().b, 255);
    assert_eq!(r.pixmap().pixel(1, 19).unwrap().g, 255);

    let triangle = [[
        Point::new(10.0, 1.0),
        Point::new(19.0, 1.0),
        Point::new(19.0, 9.0),
    ]];
    r.draw_gouraud_triangles(&gc, &triangle, &[[Rgba::BLACK; 3]], &Affine2D::identity());
    assert_eq!(alpha_at(&r, 17, 16), 255);
}

#[test]
fn png_round_trip() {
    let mut r = RasterRenderer::new(3.0, 2.0, 100.0).unwrap();
    r.draw_path(
        &GraphicsContext::default(),
        &square(0.0, 0.0, 3.0, 2.0),
        &Affine2D::identity(),
        Some(Rgba::WHITE),
    );
    let png = r.to_png().unwrap();
    let decoded = pltrs_codec::png::decode(&png).unwrap();
    assert_eq!(decoded.to_rgba8(), r.pixmap().data());
    assert_eq!(r.to_image().data(), r.pixmap().data());
    r.clear();
    assert_eq!(
        r.into_pixmap().pixel(0, 0),
        Some(pltrs_raster::Rgba8::TRANSPARENT_WHITE)
    );
}

#[test]
fn large_quad_meshes_draw_as_one_collection_would() {
    // More cells than one block, a wavy grid and per-cell colours, some
    // with edges: drawing block by block must match one collection.
    let (rows, columns) = (40, 150);
    let coordinates: Vec<Point> = (0..=rows)
        .flat_map(|r| {
            (0..=columns).map(move |c| {
                let (r, c) = (f64::from(r), f64::from(c));
                Point::new(c * 0.37 + (r * 0.3).sin(), r * 0.41 + (c * 0.2).cos())
            })
        })
        .collect();
    let faces: Vec<Rgba> = (0..rows * columns)
        .map(|i| Rgba::new(f64::from(i % 7) / 7.0, f64::from(i % 11) / 11.0, 0.5, 1.0))
        .collect();
    let mesh = QuadMesh {
        master_transform: Affine2D::scaling(1.1, 1.1),
        columns: columns as usize,
        coordinates: &coordinates,
        facecolors: &faces,
        edgecolors: &[Rgba::BLACK],
        antialiased: true,
    };
    let gc = GraphicsContext {
        linewidth: 0.3,
        ..GraphicsContext::default()
    };
    let mut blocks = RasterRenderer::new(64.0, 24.0, 72.0).unwrap();
    blocks.draw_quad_mesh(&gc, &mesh);
    let mut whole = RasterRenderer::new(64.0, 24.0, 72.0).unwrap();
    let paths = mesh.agg_cell_paths();
    whole.draw_path_collection(&gc, &mesh.collection(&paths, &[0.3], &[true]));
    assert_eq!(blocks.pixmap(), whole.pixmap());
}

fn check_mesh_against_paths(gc: &GraphicsContext, mesh: QuadMesh<'_>) {
    let mut actual = RasterRenderer::new(17.5, 11.5, 100.0).unwrap();
    let mut expected = RasterRenderer::new(17.5, 11.5, 100.0).unwrap();
    for r in [&mut actual, &mut expected] {
        r.pixmap_mut().fill(Rgba8::new(10, 20, 30, 150));
    }
    actual.draw_quad_mesh(gc, &mesh);
    let paths = mesh.agg_cell_paths();
    let widths = [gc.linewidth];
    let flags = [mesh.antialiased];
    expected.draw_path_collection(gc, &mesh.collection(&paths, &widths, &flags));
    assert_eq!(actual.take_errors(), expected.take_errors());
    assert_eq!(actual.pixmap(), expected.pixmap(), "{mesh:?} {gc:?}");
}

#[test]
fn snapped_mesh_matches_paths_at_pixel_edges() {
    // The grid folds back, repeats edges and crosses both canvas bounds.
    let xs = [-2.0, 3.5_f64.next_down(), 3.5, 3.6, 8.5, 7.0, 19.0];
    let coords: Vec<_> = [-3.0, 2.5, 2.5, 9.5, 5.2, 15.0]
        .into_iter()
        .flat_map(|y| xs.map(|x| Point::new(x, y)))
        .collect();
    let faces: Vec<_> = (0..30)
        .map(|n| {
            if n % 5 == 0 {
                Rgba::TRANSPARENT
            } else {
                Rgba::opaque(f64::from(n) / 30.0, 0.6, 0.9)
            }
        })
        .collect();
    for master_transform in [
        Affine2D::IDENTITY,
        Affine2D::scaling(-1.0, 1.0).translate(17.0, 0.0),
        Affine2D::scaling(1.0, -1.0).translate(0.0, 11.0),
        Affine2D::scaling(-0.9, -1.2).translate(16.7, 10.1),
    ] {
        let mut mesh = QuadMesh {
            master_transform,
            columns: xs.len() - 1,
            coordinates: &coords,
            facecolors: &faces,
            edgecolors: &[],
            antialiased: false,
        };
        let gc = GraphicsContext {
            snap: SnapMode::Always,
            clip_rect: Some(Bbox::from_extents(1.5, -8.0, 13.4, 9.5)),
            ..GraphicsContext::default()
        };
        check_mesh_against_paths(&gc, mesh);
        mesh.antialiased = true;
        mesh.facecolors = &faces[..4];
        check_mesh_against_paths(&GraphicsContext::default(), mesh);
    }
}

#[test]
fn thin_meshes_keep_face_indices_across_collapsed_and_overlapping_cells() {
    // Straight grids leave a few visible cells. The folded grid draws
    // more than one block of visible columns over the same pixels.
    for (columns, rows, folded) in [(8193, 2, false), (2, 8193, false), (8193, 2, true)] {
        let coords: Vec<_> = (0..=rows)
            .flat_map(|r| {
                (0..=columns).map(move |c| {
                    let x = if folded { c % 2 * columns } else { c };
                    Point::new(f64::from(x), f64::from(r))
                })
            })
            .collect();
        let mesh = QuadMesh {
            master_transform: Affine2D::scaling(17.0 / f64::from(columns), 11.0 / f64::from(rows)),
            columns: columns as usize,
            coordinates: &coords,
            facecolors: &[Rgba::WHITE, Rgba::TRANSPARENT, Rgba::BLACK],
            edgecolors: &[],
            antialiased: false,
        };
        check_mesh_against_paths(&GraphicsContext::default(), mesh);
    }
}

#[test]
fn mesh_matches_paths_for_partial_coverage_and_irregular_cells() {
    let coords = [
        Point::new(-1.0, 1.5),
        Point::new(5.1, 1.5),
        Point::new(16.7, 1.5),
        Point::new(-1.0, 9.7),
        Point::new(5.1, 9.7),
        Point::new(16.7, 9.7),
    ];
    let mesh = QuadMesh {
        master_transform: Affine2D::IDENTITY,
        columns: 2,
        coordinates: &coords,
        facecolors: &[Rgba::WHITE, Rgba::BLACK],
        edgecolors: &[],
        antialiased: true,
    };
    let gc = GraphicsContext::default();
    let circle = ClipPath::new(
        Path::unit_circle(),
        Affine2D::scaling(5.0, 5.0).translate(6.0, 5.0),
    );
    for setting in [
        GraphicsContext {
            snap: SnapMode::Never,
            ..gc.clone()
        },
        GraphicsContext {
            alpha: Some(0.5),
            ..gc.clone()
        },
        GraphicsContext {
            clip_path: Some(circle),
            ..gc.clone()
        },
    ] {
        check_mesh_against_paths(&setting, mesh);
    }
    let translucent = [Rgba::WHITE, Rgba::BLACK.with_alpha(0.4)];
    for changed in [
        QuadMesh {
            facecolors: &translucent,
            ..mesh
        },
        QuadMesh {
            master_transform: Affine2D::rotation(0.3),
            ..mesh
        },
        QuadMesh {
            edgecolors: &[Rgba::BLACK],
            ..mesh
        },
    ] {
        check_mesh_against_paths(&gc, changed);
    }
    for (a, b) in [(5.1, 9.0), (5.1, f64::NAN), (f64::MAX, f64::MAX)] {
        let mut points = coords;
        points[1].x = a;
        points[4].x = b;
        let changed = QuadMesh {
            coordinates: &points,
            ..mesh
        };
        check_mesh_against_paths(&gc, changed);
    }
}
