"""Native image export preserves pixel cells, including one-pixel features."""
import json
import zipfile

import numpy as np
import pytest
from shapely.geometry import Polygon, box
from shapely.ops import unary_union

from pcbart.artboard import ArtBoard, BoardOutlineSpec, ImagePlacement
from pcbart.export import build_copper, export_design
from pcbart.image_prep import imwrite_unicode


def fixture_board(tmp_path, layer='顶层', **kwargs):
    mask = np.full((24, 32), 255, np.uint8)
    mask[2:17, 2:15] = 0
    mask[5:14, 5:12] = 255
    mask[8, 8] = 0  # an island inside a hole
    mask[20, 2:24] = 0  # one-pixel stroke
    mask[2, 27] = 0  # isolated pixel
    mask[4, 26] = mask[5, 27] = 0  # corner-only contact
    source = tmp_path/'细线.png'
    imwrite_unicode(str(source), mask)
    p = ImagePlacement(path=str(source), processed_path=str(source), kind='lineart',
                       width_mm=3.2, height_mm=2.4, layer=layer, **kwargs)
    b = ArtBoard(outline=BoardOutlineSpec(width_mm=20, height_mm=20), outline_ready=True)
    b.add_placement(p)
    return b, p, mask


def expected_pixels(mask, p):
    left, top, right, bottom = p.source_rect(mask.shape[1], mask.shape[0])
    used = mask[top:bottom, left:right]
    h, w = used.shape
    from pcbart.artboard import drawn_size_mm
    dw, _ = drawn_size_mm(p.width_mm, p.height_mm, w/h)
    scale = dw/w
    polys = []
    for y, x in np.argwhere(used == 0):
        ring = [((x-w/2)*scale, (h/2-y)*scale),
                ((x+1-w/2)*scale, (h/2-y)*scale),
                ((x+1-w/2)*scale, (h/2-y-1)*scale),
                ((x-w/2)*scale, (h/2-y-1)*scale)]
        polys.append(Polygon(p.board_ring(ring)))
    return unary_union(polys)


from native_image_helpers import native_geometry


@pytest.mark.parametrize('layer', ['顶层', '底层', '顶层丝印层', '底层丝印层', '顶层阻焊层', '底层阻焊层'])
@pytest.mark.parametrize('color_print', [False, True])
def test_single_native_image_keeps_all_pixel_regions(tmp_path, layer, color_print):
    board, p, mask = fixture_board(tmp_path, layer, x_mm=1.3, y_mm=-.7,
                                   rotation_deg=27, flip_horizontal=True)
    dest = tmp_path/'native.epro2'
    export_design(board, dest, color_print=color_print)
    with zipfile.ZipFile(dest) as z:
        name = next(n for n in z.namelist() if n.endswith('.epru'))
        records = [tuple(map(json.loads,line.removesuffix('|').split('||',1)))
                   for line in z.read(name).decode('utf-8').splitlines() if '||' in line]
    images = [b for h,b in records if h['type']=='IMAGE']
    assert len(images) == 1, '同图同层应为一个原生 IMAGE'
    assert not any(h['type'] in ('FILL','OBJ') for h,b in records)
    actual = native_geometry(images[0])
    expected = expected_pixels(mask, p)
    assert actual.is_valid
    assert actual.symmetric_difference(expected).area < 1e-9


def test_manufacturing_geometry_keeps_single_pixel_cells(tmp_path):
    board, p, mask = fixture_board(tmp_path)
    records, _ = build_copper(board, include_text=False)
    actual = unary_union([Polygon(r.rings[0],r.rings[1:]) for r in records])
    assert actual.symmetric_difference(expected_pixels(mask,p)).area < 1e-12

@pytest.mark.parametrize('shape', [(1, 1), (1, 3000), (3000, 1), (0, 0), (7, 9)])
@pytest.mark.parametrize('filled', [False, True])
def test_pixel_geometry_extreme_sizes(shape, filled):
    from pcbart.pixel_geometry import pixel_polygons
    mask = np.full(shape, 0 if filled else 255, np.uint8)
    parts = pixel_polygons(mask, 100)
    actual = unary_union([Polygon(r[0], r[1:]) for r in parts])
    assert actual.area == pytest.approx(mask.size/10000 if filled else 0)
    assert actual.is_valid


def test_pixel_geometry_matches_every_two_by_two_pattern_and_random_masks():
    from pcbart.pixel_geometry import pixel_polygons
    rng = np.random.default_rng(103)
    masks = [np.array([(v >> bit) & 1 for bit in range(4)], np.uint8).reshape(2,2)*255
             for v in range(16)]
    masks += [rng.integers(0, 2, (12, 17), dtype=np.uint8)*255 for _ in range(8)]
    for mask in masks:
        p = ImagePlacement(width_mm=mask.shape[1], height_mm=mask.shape[0])
        actual = unary_union([Polygon(r[0],r[1:]) for r in pixel_polygons(mask,1)])
        assert actual.is_valid
        assert actual.symmetric_difference(expected_pixels(mask,p)).area == 0


def test_native_cropped_line_art_keeps_its_processed_pixels(tmp_path):
    board, p, mask = fixture_board(tmp_path, source_window=(.25, .1, .8, .9),
                                   flip_vertical=True, rotation_deg=-73)
    dest = tmp_path/'crop.epro2'
    export_design(board, dest)
    from pcbart.epru import EproArchive
    images = list(EproArchive.read(dest).document.iter_type('IMAGE'))
    assert len(images) == 1
    assert native_geometry(images[0].body).symmetric_difference(expected_pixels(mask,p)).area < 1e-10


def test_native_image_clipping_and_distinct_placements(tmp_path):
    from pcbart.badge_card import BADGE_REGIONS
    from pcbart.epru import EproArchive
    from copy import deepcopy
    region = BADGE_REGIONS[0]
    b, p, mask = fixture_board(tmp_path)
    x0,y0,x1,y1 = region.bounds
    p.region = region.key
    p.x_mm = x0; p.y_mm = y0
    second = deepcopy(p); second.region = ''; second.x_mm += 4
    b.add_placement(second)
    group = b.make_group(b.placements, name='同图两次导入')
    dest=tmp_path/'clip.epro2'
    export_design(b,dest,color_print=False)
    doc=EproArchive.read(dest).document
    images=list(doc.iter_type('IMAGE'))
    assert len(images)==2
    assert all(r.body['groupId']==group.id for r in images)
    expected=expected_pixels(mask,p).intersection(box(x0,y0,x1,y1))
    assert native_geometry(images[0].body).symmetric_difference(expected).area<1e-10
    assert native_geometry(images[1].body).symmetric_difference(expected_pixels(mask,second)).area<1e-10


def test_painting_native_images_tile_and_keep_one_pixel_features(tmp_path):
    from test_export import board_painting
    from pcbart.epru import EproArchive
    from PIL import Image
    b=board_painting(tmp_path)
    white=np.full((24,32),255,np.uint8);white[2,3:28]=0;white[7:21,7:25]=0;white[11:16,12:17]=255
    for p,mask in zip(b.placements,(white,255-white)):
        imwrite_unicode(p.processed_path,mask)
        p.width_mm=3.2;p.height_mm=2.4
    dest=tmp_path/'painting.epro2'
    export_design(b,dest)
    records=list(EproArchive.read(dest).document.iter_type('IMAGE'))
    assert len(records)==2
    for record,p,mask in zip(records,b.placements,(white,255-white)):
        assert native_geometry(record.body).symmetric_difference(expected_pixels(mask,p)).area<1e-10
    a,c=[native_geometry(r.body) for r in records]
    assert a.intersection(c).area<1e-12
    assert a.union(c).symmetric_difference(box(-1.6,-1.2,1.6,1.2)).area<1e-12


def test_group_only_names_surviving_native_objects(tmp_path):
    from copy import deepcopy
    from pcbart.epru import EproArchive
    b,p,_=fixture_board(tmp_path)
    hidden=deepcopy(p);hidden.layer='板框层'
    b.add_placement(hidden)
    b.make_group(b.placements,name='部分可导出')
    dest=tmp_path/'partial-group.epro2'
    export_design(b,dest,color_print=False)
    doc=EproArchive.read(dest).document
    assert not list(doc.iter_type('GROUP'))
    assert all(not r.body['groupId'] for r in doc.iter_type('IMAGE'))


def test_unimplemented_trace_style_cannot_silently_become_pixel_fills(tmp_path):
    from pcbart.vectorize import VectorizeParams, CopperStyle
    b,_,_=fixture_board(tmp_path)
    with pytest.raises(NotImplementedError):
        build_copper(b,params=VectorizeParams(style=CopperStyle.TRACE))


def test_region_clip_keeps_area_when_other_edges_only_touch_window():
    from pcbart.badge_card import BADGE_REGIONS
    from pcbart.export import _clip_to_region
    region=BADGE_REGIONS[0];x0,y0,x1,y1=region.bounds
    shape=unary_union([box(x0+1,y0-1,x0+2,y1+1),box(x1,y0-1,x1+1,y1+1),
                       box(x0+1,y1+.5,x1+1,y1+1)])
    expected=shape.intersection(box(x0,y0,x1,y1))
    assert expected.geom_type=='GeometryCollection'
    parts=_clip_to_region([list(shape.exterior.coords)],region.key)
    actual=unary_union([Polygon(r[0],r[1:]) for r in parts])
    assert actual.area==pytest.approx(y1-y0)
    assert actual.symmetric_difference(expected).area<1e-10
