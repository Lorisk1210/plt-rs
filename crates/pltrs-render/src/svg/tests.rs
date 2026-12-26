//! Behavioural tests of the SVG backend; conformance with matplotlib's
//! documents is checked by pltrs-spec's vector tests.

use pltrs_core::{Affine2D, Bbox, Path, Point, Rgba};

use super::*;
use crate::gc::{ClipPath, Hatch};
use crate::testing::square;
use crate::vector::{SvgMetadata, Timestamp};

fn renderer() -> SvgRenderer {
    SvgRenderer::new(
        100.0,
        50.0,
        72.0,
        SvgOptions {
            hashsalt: Some("test".to_owned()),
            metadata: Metadata::none(),
            ..SvgOptions::default()
        },
    )
    .expect("valid canvas")
}

#[test]
fn document_skeleton() {
    let svg = renderer().finish().expect("document");
    assert!(svg.starts_with("<?xml version=\"1.0\" encoding=\"utf-8\" standalone=\"no\"?>"));
    assert!(svg.contains(
        "<svg xmlns:xlink=\"http://www.w3.org/1999/xlink\" width=\"100pt\" height=\"50pt\" \
         viewBox=\"0 0 100 50\" xmlns=\"http://www.w3.org/2000/svg\" version=\"1.1\">"
    ));
    assert!(!svg.contains("<metadata>"), "no metadata, no block");
    assert!(svg.ends_with("</svg>\n"));
    assert!(SvgRenderer::new(0.0, 1.0, 72.0, SvgOptions::default()).is_err());
}

/// The `<metadata>` block of a document with `metadata`.
fn metadata_block(metadata: Metadata) -> String {
    let options = SvgOptions {
        hashsalt: Some("test".to_owned()),
        metadata,
        ..SvgOptions::default()
    };
    let svg = SvgRenderer::new(10.0, 10.0, 72.0, options)
        .and_then(SvgRenderer::finish)
        .expect("document");
    let start = svg.find("<metadata>").expect("a metadata block");
    let end = svg.find("</metadata>").expect("a closed block");
    svg[start..end].to_owned()
}

#[test]
fn default_metadata_records_type_date_format_and_creator() {
    let block = metadata_block(Metadata {
        date: Some(Timestamp(19_680_801)),
        ..Metadata::default()
    });
    let tags: Vec<&str> = block
        .lines()
        .filter_map(|line| line.trim_start().strip_prefix("<dc:"))
        .collect();
    assert_eq!(tags.len(), 5);
    assert!(tags[0].starts_with("type rdf:resource=\"http://purl.org/dc/dcmitype/StillImage\""));
    assert_eq!(tags[1], "date>1970-08-16T18:53:21+00:00</dc:date>");
    assert_eq!(tags[2], "format>image/svg+xml</dc:format>");
    assert_eq!(tags[3], "creator>");
    assert!(tags[4].starts_with("title>pltrs v"), "the creator agent");
}

#[test]
fn dublin_core_entries_follow_matplotlibs_order() {
    let block = metadata_block(Metadata {
        title: Some("Title".to_owned()),
        keywords: Some("ignored for the list".to_owned()),
        svg: SvgMetadata {
            description: Some("about".to_owned()),
            creators: vec!["A".to_owned(), "B".to_owned()],
            rights: vec!["R".to_owned()],
            keywords: vec!["k1".to_owned(), "k2".to_owned()],
            dates: vec!["1968-08-01".to_owned(), "1968-08-02T01:02:03".to_owned()],
            ..SvgMetadata::none()
        },
        ..Metadata::none()
    });
    let order: Vec<usize> = [
        "<dc:title>Title",
        "<dc:date>1968-08-01/1968-08-02T01:02:03",
        "<dc:description>about",
        "<dc:creator>",
        "<dc:title>B",
        "<dc:rights>",
        "<rdf:li>k1",
        "<rdf:li>k2",
    ]
    .iter()
    .map(|entry| block.find(entry).expect(entry))
    .collect();
    assert!(order.is_sorted(), "{block}");
    assert!(!block.contains("dc:type") && !block.contains("ignored"));
}

#[test]
fn paths_are_flipped_and_styled() {
    let mut r = renderer();
    let gc = GraphicsContext {
        linewidth: 0.0,
        ..GraphicsContext::default()
    };
    r.draw_path(&gc, &square(), &Affine2D::IDENTITY, Some(Rgba::WHITE));
    let svg = r.finish().expect("document");
    assert!(svg.contains(
        "<path d=\"M 0 50 \nL 10 50 \nL 10 40 \nL 0 40 \nz\n\" style=\"fill: #ffffff\"/>"
    ));
}

#[test]
fn clips_and_hatches_are_defined_at_the_end() {
    let mut r = renderer();
    let gc = GraphicsContext {
        clip_rect: Some(Bbox::from_extents(1.0, 2.0, 11.0, 22.0)),
        hatch: Some(Hatch {
            pattern: "/".to_owned(),
            color: Rgba::BLACK,
            linewidth: 1.0,
        }),
        ..GraphicsContext::default()
    };
    r.draw_path(&gc, &square(), &Affine2D::IDENTITY, Some(Rgba::WHITE));
    let clipped = GraphicsContext {
        clip_path: Some(ClipPath::new(square(), Affine2D::IDENTITY)),
        ..GraphicsContext::default()
    };
    r.draw_path(&clipped, &square(), &Affine2D::IDENTITY, None);
    let svg = r.finish().expect("document");
    let rect = svg.find("<rect x=\"1\" y=\"28\" width=\"10\" height=\"20\"/>");
    let pattern = svg.find("<pattern id=\"h");
    let clip_path = svg.find("<clipPath id=\"p");
    assert!(rect.is_some() && pattern.is_some() && clip_path.is_some());
    assert!(svg.contains("style=\"fill: url(#h"));
    assert!(svg.contains("stroke-width: 1.0; stroke-linecap: butt"));
}

#[test]
fn markers_are_defined_once() {
    let mut r = renderer();
    let gc = GraphicsContext::default();
    let positions = Path::polyline(vec![
        Point::new(1.0, 1.0),
        Point::new(f64::NAN, 2.0),
        Point::new(3.0, 3.0),
    ]);
    let marker = Path::polyline(vec![Point::new(0.0, 0.0), Point::new(0.0, 3.5)]);
    for _ in 0..2 {
        r.draw_markers(
            &gc,
            &marker,
            &Affine2D::IDENTITY,
            &positions,
            &Affine2D::IDENTITY,
            None,
        );
    }
    let svg = r.finish().expect("document");
    assert_eq!(svg.matches("<path id=\"m").count(), 1);
    assert_eq!(svg.matches("<use ").count(), 4);
    assert!(svg.contains("x=\"3\" y=\"47\""));
}

#[test]
fn collection_clips_only_the_items_it_draws() {
    let mut r = renderer();
    let skipped = Point::new(f64::NAN, 1.0);
    let mut collection = PathCollection {
        paths: &[Path::unit_circle()],
        offsets: &[skipped, skipped],
        facecolors: &[Rgba::WHITE, Rgba::BLACK],
        urls: &[Some("one".to_owned()), None],
        ..PathCollection::default()
    };
    let mut gc = GraphicsContext {
        clip_rect: Some(Bbox::UNIT),
        ..GraphicsContext::default()
    };
    r.draw_path_collection(&gc, &collection);
    gc.clip_path = Some(ClipPath::new(square(), Affine2D::IDENTITY));
    let offsets = [Point::ORIGIN, Point::new(1.0, 2.0)];
    collection.offsets = &offsets;
    r.draw_path_collection(&gc, &collection);
    let svg = r.finish().expect("document");
    assert!(!svg.contains("<rect "));
    assert_eq!(svg.matches("<clipPath ").count(), 1);
    let (linked, unlinked) = svg.split_once("</a>").expect("first item has a link");
    for part in [linked, unlinked] {
        assert_eq!(part.matches("<g clip-path=").count(), 1);
        assert_eq!(part.matches("<use ").count(), 1);
    }
}

#[test]
fn collection_clip_definitions_match_individual_paths() {
    fn clips(svg: &str) -> &str {
        svg.find("<clipPath ").map_or("", |start| &svg[start..])
    }

    let invalid = Path::polyline(vec![Point::new(f64::NAN, 0.0)]);
    let shifted = |x| ClipPath::new(square(), Affine2D::translation(x, 0.0));
    for (clip_path, clip_rect) in [
        (Some(shifted(f64::NAN)), None),
        (Some(shifted(f64::INFINITY)), None),
        (None, Some(Bbox::NULL)),
        (
            Some(ClipPath::new(invalid, Affine2D::IDENTITY)),
            Some(Bbox::UNIT),
        ),
        (
            Some(ClipPath::new(Path::default(), Affine2D::IDENTITY)),
            Some(Bbox::UNIT),
        ),
    ] {
        let gc = GraphicsContext {
            clip_rect,
            clip_path,
            ..GraphicsContext::default()
        };
        let collection = PathCollection {
            paths: &[Path::unit_circle()],
            offsets: &[Point::ORIGIN, Point::new(1.0, 2.0)],
            facecolors: &[Rgba::WHITE],
            ..PathCollection::default()
        };
        let mut batch = renderer();
        batch.draw_path_collection(&gc, &collection);
        let mut single = renderer();
        for item in collection.items(&gc) {
            single.draw_path(&item.gc, item.path, &item.transform, item.fill);
        }
        let svg = batch.finish().expect("collection");
        assert_eq!(svg.matches("<use ").count(), 2);
        assert_eq!(clips(&svg), clips(&single.finish().expect("paths")));
    }
}

#[test]
fn images_go_beside_the_document_when_not_inline() {
    let options = SvgOptions {
        hashsalt: Some("plt-rs".into()),
        image_files: Some("out.svg".into()),
        ..SvgOptions::default()
    };
    let mut r = SvgRenderer::new(100.0, 50.0, 72.0, options).expect("a canvas");
    let image = RgbaImage::new(2, 1, vec![255, 0, 0, 255, 0, 0, 255, 255]).expect("2x1");
    r.draw_image(
        &GraphicsContext::default(),
        Point::new(5.0, 5.0),
        &image,
        None,
    );
    let (svg, images) = r.finish_with_images().expect("document");
    // matplotlib's id: 'Im_' + _make_id('image', filename).
    assert!(svg.contains("xlink:href=\"out.svg.image0.png\" id=\"Im_imagebe253fa883\""));
    assert_eq!(images.len(), 1);
    assert_eq!(images[0].name, "out.svg.image0.png");
    assert!(images[0].png.starts_with(b"\x89PNG"));
}

#[test]
fn documents_without_a_salt_get_ids_of_their_own() {
    // matplotlib salts with a fresh `uuid4` when `svg.hashsalt` is None, so
    // two saves of one figure give different ids (pytest-mpl relies on it).
    let image_id = || {
        let options = SvgOptions {
            image_files: Some("out.svg".into()),
            metadata: Metadata::none(),
            ..SvgOptions::default()
        };
        let mut r = SvgRenderer::new(100.0, 50.0, 72.0, options).expect("a canvas");
        let image = RgbaImage::new(1, 1, vec![255, 0, 0, 255]).expect("1x1");
        r.draw_image(
            &GraphicsContext::default(),
            Point::new(5.0, 5.0),
            &image,
            None,
        );
        let (svg, _) = r.finish_with_images().expect("document");
        let start = svg.find("id=\"Im_").expect("an image id");
        svg[start..start + 24].to_owned()
    };
    assert_ne!(image_id(), image_id());
}

#[test]
fn images_are_inlined() {
    let mut r = renderer();
    let image = RgbaImage::new(2, 1, vec![255, 0, 0, 255, 0, 0, 255, 255]).expect("2x1");
    r.draw_image(
        &GraphicsContext::default(),
        Point::new(5.0, 5.0),
        &image,
        None,
    );
    let svg = r.finish().expect("document");
    assert!(svg.contains("xlink:href=\"data:image/png;base64,\niVBORw0KGgo"));
    assert!(svg.contains("transform=\"scale(1 -1) translate(0 -1)\" x=\"5\" y=\"-44\""));
}
