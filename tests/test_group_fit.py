"""The board-wide fit command treats each group as one geometric unit."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pcbart.artboard import ArtBoard, BoardOutlineSpec, ImagePlacement, TextElement
from pcbart.draft import board_to_dict
from pcbart.group_transform import selection_bounds


def test_fit_uses_the_group_extent_even_when_each_member_already_fits():
    a = ImagePlacement(x_mm=-20, width_mm=10, height_mm=8, layer="顶层")
    b = ImagePlacement(x_mm=20, width_mm=10, height_mm=8, layer="底层丝印层")
    board = ArtBoard(outline=BoardOutlineSpec(width_mm=30, height_mm=30), placements=[a, b])
    group = board.make_group([a, b], name="跨层")
    before = board_to_dict(board)

    fitted = board.fit_image_to_board(margin_mm=5)

    assert fitted is not board
    assert board_to_dict(board) == before
    fa, fb = fitted.placements
    assert (fa.x_mm, fb.x_mm) == pytest.approx((-8, 8))
    assert (fa.width_mm, fb.width_mm) == pytest.approx((4, 4))
    assert (fa.height_mm, fb.height_mm) == pytest.approx((3.2, 3.2))
    assert (fa.layer, fb.layer) == (a.layer, b.layer)
    assert fitted.groups[0].id == group.id
    assert fitted.groups[0].name == "跨层"
    assert fitted.groups[0].members == group.members
    assert fitted.groups[0] is not group
    assert fitted.groups[0].members is not group.members
    fitted.groups[0].members.clear()
    assert len(group.members) == 2


def test_fit_scales_text_and_positions_in_each_group_but_leaves_other_text_alone():
    a = ImagePlacement(x_mm=-15, width_mm=10, height_mm=10)
    b = ImagePlacement(x_mm=15, width_mm=10, height_mm=10)
    c = ImagePlacement(x_mm=100, width_mm=4, height_mm=4)
    d = ImagePlacement(x_mm=110, width_mm=4, height_mm=4)
    independent = ImagePlacement(x_mm=200, y_mm=30, width_mm=6, height_mm=8)
    caption = TextElement(text="A", x_mm=-2, y_mm=-1, size_mm=2)
    unrelated = TextElement(text="KEEP", x_mm=210, y_mm=40, size_mm=3)
    board = ArtBoard(outline=BoardOutlineSpec(width_mm=22, height_mm=22),
                     placements=[a, b, c, d, independent], texts=[caption, unrelated])
    board.make_group([a, b, caption], name="图文")
    board.make_group([c, d], name="另一组")
    before = board_to_dict(board)

    fitted = board.fit_image_to_board(margin_mm=1)

    assert board_to_dict(board) == before
    fa, fb, fc, fd, fi = fitted.placements
    assert (fa.x_mm, fb.x_mm) == pytest.approx((-7.5, 7.5))
    assert (fc.x_mm, fd.x_mm) == pytest.approx((102.5, 107.5))
    assert (fa.width_mm, fc.width_mm) == pytest.approx((5, 2))
    assert (fi.x_mm, fi.y_mm, fi.width_mm, fi.height_mm) == (200, 30, 3, 4)
    assert (fitted.texts[0].x_mm, fitted.texts[0].y_mm, fitted.texts[0].size_mm) == (-1, -0.5, 1)
    assert fitted.texts[1] == unrelated
    assert all(fitted.group_of(item) is fitted.groups[0]
               for item in (fa, fb, fitted.texts[0]))


def test_fit_measures_rotated_group_bounds_and_preserves_rotation():
    a = ImagePlacement(y_mm=0, width_mm=20, height_mm=10, rotation_deg=90)
    b = ImagePlacement(y_mm=40, width_mm=20, height_mm=10, rotation_deg=90)
    board = ArtBoard(outline=BoardOutlineSpec(width_mm=20, height_mm=30), placements=[a, b])
    board.make_group([a, b])

    fitted = board.fit_image_to_board()

    fa, fb = fitted.placements
    assert (fa.y_mm, fb.y_mm) == pytest.approx((10, 30))
    assert (fa.width_mm, fa.height_mm) == pytest.approx((10, 5))
    assert (fa.rotation_deg, fb.rotation_deg) == (90, 90)
    assert selection_bounds([fa, fb]) == pytest.approx((-2.5, 5, 2.5, 35))


def test_a_text_only_group_can_be_fitted_without_any_image():
    a = TextElement(text="A", x_mm=0, y_mm=0, size_mm=4)
    b = TextElement(text="B", x_mm=100, y_mm=0, size_mm=4)
    board = ArtBoard(outline=BoardOutlineSpec(width_mm=30, height_mm=30), texts=[a, b])
    board.make_group([a, b])
    original_bounds = selection_bounds([a, b])

    fitted = board.fit_image_to_board()

    assert fitted is not board
    bounds = selection_bounds(fitted.texts)
    assert bounds[2] - bounds[0] == pytest.approx(30)
    assert (bounds[0] + bounds[2]) / 2 == pytest.approx((original_bounds[0] + original_bounds[2]) / 2)
    scale = fitted.texts[0].size_mm / a.size_mm
    assert fitted.texts[1].x_mm - fitted.texts[0].x_mm == pytest.approx(100 * scale)


def test_an_already_fitting_group_is_not_enlarged():
    board = ArtBoard(outline=BoardOutlineSpec(width_mm=100, height_mm=100),
                     placements=[ImagePlacement(x_mm=-10, width_mm=4, height_mm=4),
                                 ImagePlacement(x_mm=10, width_mm=4, height_mm=4)])
    board.make_group(board.placements)
    assert board.fit_image_to_board() is board
