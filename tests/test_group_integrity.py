"""Editing a mixed group preserves its complete membership and layout."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication

from pcbart.artboard import ArtBoard, ImagePlacement, TextElement


@pytest.fixture
def canvas():
    from tools.design_canvas import DesignCanvas

    app = QApplication.instance() or QApplication([])
    widget = DesignCanvas()
    board = ArtBoard(
        placements=[
            ImagePlacement(x_mm=-8, y_mm=2, width_mm=8, height_mm=4, layer="顶层"),
            ImagePlacement(x_mm=12, y_mm=-7, width_mm=6, height_mm=10,
                           layer="底层丝印层"),
        ],
        texts=[TextElement(text="GROUP", x_mm=3, y_mm=14, size_mm=2)],
    )
    board.make_group([*board.placements, *board.texts], name="图与字")
    widget.set_board(board)
    widget.select(board.texts[0])
    yield widget
    widget.deleteLater()
    app.processEvents()


def test_arrow_move_from_text_keeps_every_member_in_register(canvas):
    before = [(item.x_mm, item.y_mm) for item in (*canvas.board.placements, *canvas.board.texts)]

    assert canvas.nudge_selection(4, -3)

    for item, (x, y) in zip((*canvas.board.placements, *canvas.board.texts), before):
        assert (item.x_mm, item.y_mm) == (x + 4, y - 3)


def test_delete_from_text_deletes_the_entire_group(canvas):
    assert canvas.delete_selection()
    assert canvas.board.placements == []
    assert canvas.board.texts == []
    assert canvas.board.groups == []
    assert canvas.selected is None


@pytest.mark.parametrize("duplicate", [False, True])
def test_copied_group_gets_fresh_members_and_keeps_relative_positions(canvas, duplicate):
    originals = [*canvas.board.placements, *canvas.board.texts]
    old_group = canvas.board.groups[0]
    old_ids = {item.element_id for item in originals}

    if duplicate:
        assert canvas.duplicate_selection() is not None
    else:
        assert canvas.copy_selection()
        assert canvas.clipboard_size == 3
        assert canvas.paste() is not None

    assert len(canvas.board.placements) == 4
    assert len(canvas.board.texts) == 2
    assert len(canvas.board.groups) == 2
    new_group = next(group for group in canvas.board.groups if group is not old_group)
    copies = canvas.board.group_all_members(new_group)
    assert len(copies) == 3
    assert not old_ids.intersection(new_group.members)
    assert {item.element_id for item in originals} == old_ids
    assert len(canvas.board.group_all_members(old_group)) == 3
    dx, dy = copies[0].x_mm - originals[0].x_mm, copies[0].y_mm - originals[0].y_mm
    assert (dx, dy) != (0, 0)
    for original, copied in zip(originals, copies):
        assert copied is not original
        assert (copied.x_mm - original.x_mm, copied.y_mm - original.y_mm) == (dx, dy)
        assert copied.layer == original.layer
    assert copies[-1].text == "GROUP"
    assert copies[-1].size_mm == 2


def test_centre_group_changes_only_translation(canvas):
    originals = [*canvas.board.placements, *canvas.board.texts]
    offsets = [(item.x_mm - originals[0].x_mm, item.y_mm - originals[0].y_mm)
               for item in originals]

    assert canvas.centre_selection()

    for item, expected in zip(originals, offsets):
        assert (item.x_mm - originals[0].x_mm, item.y_mm - originals[0].y_mm) == pytest.approx(expected)
    x0, y0, x1, y1 = canvas.group_bounds()
    assert ((x0 + x1) / 2, (y0 + y1) / 2) == pytest.approx((0, 0))


@pytest.mark.parametrize("operation", ["centre", "rotate", "flip"])
def test_multiple_selected_groups_keep_each_groups_internal_distances(canvas, operation):
    # Use image-only groups so every transform, including reflection, is
    # available. A second selected group must not turn either group into a
    # collection of individually transformed images.
    board = ArtBoard(placements=[
        ImagePlacement(x_mm=-14, y_mm=4),
        ImagePlacement(x_mm=-6, y_mm=4),
        ImagePlacement(x_mm=9, y_mm=-8),
        ImagePlacement(x_mm=9, y_mm=3),
    ])
    a, b, c, d = board.placements
    board.make_group([a, b], name="甲")
    board.make_group([c, d], name="乙")
    canvas.set_board(board)
    canvas.select(a)
    canvas.toggle_selection(c)

    if operation == "centre":
        assert canvas.centre_selection()
    elif operation == "rotate":
        assert canvas.rotate_selection(90)
    else:
        assert canvas.flip_selection(horizontal=True)

    assert (a.x_mm - b.x_mm) ** 2 + (a.y_mm - b.y_mm) ** 2 == pytest.approx(64)
    assert (c.x_mm - d.x_mm) ** 2 + (c.y_mm - d.y_mm) ** 2 == pytest.approx(121)
    # Reflection/rotation must move centres as well as the image-local pose.
    if operation == "rotate":
        assert a.x_mm == pytest.approx(b.x_mm)
        assert abs(a.y_mm - b.y_mm) == pytest.approx(8)
    elif operation == "flip":
        assert a.x_mm > b.x_mm


def _source_image(tmp_path):
    import numpy as np
    from pcbart.image_prep import imwrite_unicode

    destination = tmp_path / "figure.png"
    pixels = np.full((160, 100), 255, np.uint8)
    pixels[20:140, 15:85] = 0
    imwrite_unicode(str(destination), pixels)
    return str(destination)


@pytest.mark.parametrize("entry", ["start", "reset", "automatic", "apply", "fit", "window", "zoom"])
def test_framing_cannot_reposition_or_crop_members_of_a_manual_group(canvas, tmp_path, entry):
    from pcbart.badge_card import BADGE_REGIONS, badge_spec
    from pcbart.draft import board_to_dict

    first = canvas.board.placements[0]
    first.path = _source_image(tmp_path)
    region = BADGE_REGIONS[0]
    first.region = region.key
    first.source_window = (0.1, 0.2, 0.8, 0.9)
    canvas.board.outline = badge_spec()
    canvas.select(first)
    before = board_to_dict(canvas.board)

    if entry == "start":
        canvas.start_framing(first, region)
    elif entry == "reset":
        assert canvas.reset_framing(first) is False
    elif entry == "automatic":
        assert canvas.frame_into_card_region(first, reframe=True) is False
    elif entry == "apply":
        canvas._apply_region(first, region)
    elif entry == "fit":
        canvas._fit_window_to_region(first, region)
    elif entry == "window":
        canvas._set_window(first, (0.2, 0.3, 0.7, 0.8))
    else:
        assert canvas.window_zoom(1.5) is False

    assert board_to_dict(canvas.board) == before
    assert canvas.framing is None
    assert not hasattr(canvas.board.texts[0], "width_mm")
    assert not hasattr(canvas.board.texts[0], "source_window")


def test_forming_manual_group_exits_an_active_framing_session(canvas, tmp_path):
    from pcbart.badge_card import BADGE_REGIONS

    source = _source_image(tmp_path)
    first = ImagePlacement(path=source)
    caption = TextElement(text="CAPTION", x_mm=20, y_mm=20)
    canvas.set_board(ArtBoard(placements=[first], texts=[caption]))
    canvas.start_framing(first, BADGE_REGIONS[0])
    assert canvas.framing is first
    canvas.toggle_selection(caption)

    group = canvas.group_selection("立绘与字")

    assert group is not None
    assert canvas.framing is None
    assert canvas.framing_region is None
    assert canvas.window_zoom(1.5) is False


def test_board_painting_pair_still_frames_and_zooms_together(canvas, tmp_path):
    from pcbart.badge_card import BADGE_REGIONS

    source = _source_image(tmp_path)
    white = ImagePlacement(path=source, tone="white", import_id="pair", layer="顶层丝印层")
    black = ImagePlacement(path=source, tone="black", import_id="pair", layer="顶层")
    board = ArtBoard(placements=[white, black])
    group = board.make_group([white, black], name="板画")
    canvas.set_board(board)
    region = BADGE_REGIONS[0]

    canvas.start_framing(white, region)

    assert canvas.framing is white
    for item in (white, black):
        assert (item.x_mm, item.y_mm) == (region.centre_x_mm, region.centre_y_mm)
        assert (item.width_mm, item.height_mm) == (region.width_mm, region.height_mm)
        assert item.region == region.key
        assert item.source_window is not None
    assert white.source_window == black.source_window
    before = white.source_window
    assert canvas.window_zoom(1.5)
    assert white.source_window == black.source_window
    assert white.source_window != before
    assert board.group_of(white) is group
    assert board.group_of(black) is group
