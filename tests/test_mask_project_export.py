"""Mask openings survive the actual epro2 ZIP as native layer 5/6 fills."""
import json
import zipfile

import numpy as np
import pytest

from pcbart.artboard import ArtBoard, BoardOutlineSpec, ImagePlacement
from pcbart.export import export_design
from pcbart.image_prep import imwrite_unicode


def read_records(path):
    with zipfile.ZipFile(path) as archive:
        name = next(name for name in archive.namelist() if name.endswith('.epru'))
        return [tuple(map(json.loads, line.rstrip('|').split('||', 1)))
                for line in archive.read(name).decode('utf-8').splitlines() if '||' in line]


@pytest.mark.parametrize('layer, layer_id', [('顶层阻焊层', 5), ('底层阻焊层', 6)])
@pytest.mark.parametrize('color_print', [False, True])
@pytest.mark.parametrize('processed', [False, True])
def test_mask_artwork_written_in_both_order_modes(tmp_path, layer, layer_id, color_print, processed):
    source = tmp_path / '开窗.png'
    image = np.zeros((100, 100), dtype=np.uint8)
    image[35:65, 35:65] = 255
    imwrite_unicode(str(source), image)
    board = ArtBoard(outline=BoardOutlineSpec(width_mm=60, height_mm=60), outline_ready=True)
    board.add_placement(ImagePlacement(path=str(source), processed_path=str(source) if processed else '',
                                       width_mm=20, height_mm=20, x_mm=7, y_mm=-3, layer=layer))
    destination = tmp_path / 'mask.epro2'
    report = export_design(board, destination, color_print=color_print)
    fills = [body for header, body in read_records(destination) if header['type'] == 'IMAGE']
    assert fills, '阻焊图案不能在工程导出时被跳过'
    assert {body['layerId'] for body in fills} == {layer_id}
    assert any(len(body['path']) == 2 for body in fills), '开窗图案内部孔洞必须保留'
    assert report['artwork_exported']
    assert '阻焊层未写入' not in report['note']
    ring = fills[0]['path'][0]
    numbers = [value for value in ring if isinstance(value, (int, float))]
    xs, ys = np.array(numbers[::2]) * 0.0254, np.array(numbers[1::2]) * 0.0254
    assert (xs.min(), ys.min(), xs.max(), ys.max()) == pytest.approx((-3, -13, 17, 7), abs=0.21)


def test_mask_and_copper_group_retains_both_layers(tmp_path):
    source = tmp_path / 'solid.png'
    imwrite_unicode(str(source), np.zeros((100, 100), dtype=np.uint8))
    board = ArtBoard(outline=BoardOutlineSpec(width_mm=60, height_mm=60), outline_ready=True)
    for layer in ('顶层', '顶层阻焊层', '底层阻焊层'):
        board.add_placement(ImagePlacement(path=str(source), width_mm=20, height_mm=20, layer=layer))
    group = board.make_group(board.placements, name='铜与开窗')
    destination = tmp_path / 'group.epro2'
    export_design(board, destination, color_print=False)
    records = read_records(destination)
    members = [body for header, body in records
               if header['type'] == 'IMAGE' and body.get('groupId') == group.id]
    assert {body['layerId'] for body in members} == {1, 5, 6}
    assert any(header['type'] == 'GROUP' for header, _ in records)
