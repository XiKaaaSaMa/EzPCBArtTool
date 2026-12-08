"""Group geometry and membership survive saving, undo and native export."""

from __future__ import annotations

import json
import sys
import zipfile
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pcbart.artboard import ArtBoard, BoardOutlineSpec, ImagePlacement, TextElement
from pcbart.draft import board_from_dict, board_to_dict, load_draft, save_draft
from pcbart.undo import UndoStack


def _mixed_board():
    board = ArtBoard(
        outline=BoardOutlineSpec(width_mm=100, height_mm=80),
        outline_ready=True,
        placements=[
            ImagePlacement(x_mm=-12, y_mm=8, width_mm=10, height_mm=6,
                           layer="顶层", rotation_deg=27),
            ImagePlacement(x_mm=17, y_mm=-4, width_mm=8, height_mm=12,
                           layer="底层丝印层"),
        ],
        texts=[TextElement(text="GROUP", x_mm=2, y_mm=13, size_mm=2.5)],
    )
    board.make_group([*board.placements, *board.texts], name="跨层图文")
    return board


def test_saved_group_retains_all_members_and_transformed_geometry(tmp_path):
    from pcbart.group_transform import apply_transform, snapshot

    board = _mixed_board()
    apply_transform(snapshot(board.group_all_members(board.groups[0])),
                    scale=1.5, origin=(0, 0), offset=(4, -3))
    before = board_to_dict(board)
    destination = tmp_path / "组合草稿.pcbdraft"

    save_draft(board, destination)
    restored = load_draft(destination)

    assert json.loads(json.dumps(board_to_dict(restored))) == json.loads(json.dumps(before))
    assert len(restored.group_all_members(restored.groups[0])) == 3
    # These absolute coordinates are calculated from the fixture, independently
    # of the group's bounds and transform implementation.
    assert (restored.placements[0].x_mm, restored.placements[0].y_mm) == (-14, 9)
    assert (restored.placements[1].x_mm, restored.placements[1].y_mm) == (29.5, -9)
    assert restored.texts[0].size_mm == 3.75
    assert restored.placements[0].rotation_deg == 27
    assert [item.layer for item in restored.placements] == ["顶层", "底层丝印层"]


def test_undo_restores_grouped_text_and_images_after_scaling():
    from pcbart.group_transform import apply_transform, snapshot

    board = _mixed_board()
    before = board_to_dict(board)
    history = UndoStack(board)
    apply_transform(snapshot(board.group_all_members(board.groups[0])),
                    scale=2, origin=(5, -2), offset=(-3, 4))
    history.record()

    assert history.undo()
    assert board_to_dict(board) == before
    assert len(board.group_all_members(board.groups[0])) == 3


@pytest.mark.parametrize("restore", ["draft", "undo"])
def test_allocating_ids_after_restore_cannot_attach_new_elements_to_old_group(restore):
    board = _mixed_board()
    saved = board_to_dict(board)
    original_ids = {item.element_id for item in (*board.placements, *board.texts)}
    if restore == "draft":
        board = board_from_dict(saved)
    else:
        # A new board with this saved state is the same state an undo can
        # restore before its first post-load allocation.
        from pcbart.draft import apply_board_dict

        restored = ArtBoard()
        apply_board_dict(restored, saved)
        board = restored

    new_image = board.add_placement(ImagePlacement(x_mm=30, y_mm=20))
    new_text = TextElement(text="NEW", x_mm=31, y_mm=22)
    board.texts.append(new_text)
    new_group = board.make_group([new_image, new_text], name="新增")

    assert not original_ids.intersection(new_group.members)
    assert len(board.groups) == 2
    assert len(board.group_all_members(board.groups[0])) == 3
    assert board.group_of(new_image) is new_group
    assert board.group_of(new_text) is new_group


def test_cross_layer_export_retains_group_and_scaled_member_positions(tmp_path):
    from pcbart.export import export_design
    from pcbart.group_transform import apply_transform, snapshot
    from pcbart.image_prep import imwrite_unicode

    # A filled source touching every edge makes the expected geometry exact:
    # source aspect is the same as each placement and no antialiasing is used.
    source = tmp_path / "solid.png"
    imwrite_unicode(str(source), np.zeros((80, 80), dtype=np.uint8))
    board = ArtBoard(outline=BoardOutlineSpec(width_mm=100, height_mm=80),
                     outline_ready=True)
    a = board.add_placement(ImagePlacement(path=str(source), x_mm=-10, y_mm=4,
                                           width_mm=8, height_mm=8, layer="顶层"))
    b = board.add_placement(ImagePlacement(path=str(source), x_mm=10, y_mm=-4,
                                           width_mm=6, height_mm=6,
                                           layer="底层丝印层"))
    group = board.make_group([a, b], name="跨层缩放")
    apply_transform(snapshot([a, b]), scale=1.5, origin=(0, 0), offset=(2, -1))
    destination = tmp_path / "cross-layer.epro2"
    export_design(board, str(destination), title="跨层组合", color_print=False)

    # Parse the actual ZIP payload with the standard JSON reader rather than
    # using the project's reader to validate its own writer.
    with zipfile.ZipFile(destination) as archive:
        name = next(name for name in archive.namelist() if name.endswith(".epru"))
        records = []
        for line in archive.read(name).decode("utf-8").splitlines():
            header, payload = line.rstrip("|").split("||", 1)
            records.append((json.loads(header), json.loads(payload)))

    groups = [body for header, body in records if header["type"] == "GROUP"]
    assert groups == [{"groupName": "跨层缩放"}]
    members = [(header, body) for header, body in records
               if isinstance(body, dict) and body.get("groupId") == group.id]
    assert len(members) == 2
    assert {body["layerId"] for _, body in members} == {1, 4}
    for _, body in members:
        # The polygon payload is inspected numerically below after decoding
        # its path representation, without depending on transform helpers.
        assert body["path"]
        coordinates = body["path"][0]
        # Plain source rectangles export a ring of straight coordinates.
        numbers = [value for value in coordinates if isinstance(value, (int, float))]
        xs = np.asarray(numbers[::2]) * 0.0254
        ys = np.asarray(numbers[1::2]) * 0.0254
        actual = (float(xs.min()), float(ys.min()), float(xs.max()), float(ys.max()))
        expected = (-19, -1, -7, 11) if body["layerId"] == 1 else (12.5, -11.5, 21.5, -2.5)
        assert actual == pytest.approx(expected, abs=0.16)
