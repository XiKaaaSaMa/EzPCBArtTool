"""Mouse gestures resize a complete group, including hidden and text members."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication

from pcbart.artboard import ArtBoard, ImagePlacement, TextElement
from pcbart.draft import board_to_dict


@pytest.fixture(scope="module")
def app():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def canvas(app):
    from tools.design_canvas import DesignCanvas

    widget = DesignCanvas()
    board = ArtBoard(
        placements=[
            ImagePlacement(x_mm=-12, y_mm=5, width_mm=8, height_mm=4,
                           rotation_deg=17, keep_aspect=False, layer="顶层"),
            ImagePlacement(x_mm=12, y_mm=-7, width_mm=6, height_mm=10,
                           rotation_deg=-23, layer="底层丝印层"),
        ],
        texts=[TextElement(text="PCB", x_mm=3, y_mm=14, size_mm=2,
                           rotation_deg=31, layer="顶层丝印层")],
    )
    board.make_group([*board.placements, *board.texts], name="图文组合")
    widget.set_board(board)
    widget.resize(900, 700)
    widget.refit_view()
    widget.select(board.placements[0])
    widget.history.reset(board)
    yield widget
    widget.deleteLater()
    app.processEvents()


def _mouse(canvas, kind, point):
    event = QMouseEvent(
        kind, QPointF(point), QPointF(canvas.mapToGlobal(point.toPoint())),
        Qt.NoButton if kind == QMouseEvent.MouseMove else Qt.LeftButton,
        Qt.NoButton if kind == QMouseEvent.MouseButtonRelease else Qt.LeftButton,
        Qt.NoModifier,
    )
    QApplication.sendEvent(canvas, event)


def _handle_target(canvas, handle, factor, bounds=None):
    x0, y0, x1, y1 = bounds or canvas.group_bounds()
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    if handle == "right":
        target = (x0 + (x1 - x0) * factor, cy)
    elif handle == "left":
        target = (x1 - (x1 - x0) * factor, cy)
    elif handle == "top":
        target = (cx, y0 + (y1 - y0) * factor)
    else:
        target = (cx, y1 - (y1 - y0) * factor)
    return canvas.to_screen(*target)


def _resize(canvas, handle, factor, *, steps=1):
    bounds = canvas.group_bounds()
    start = canvas.handle_centres()[handle]
    _mouse(canvas, QMouseEvent.MouseButtonPress, start)
    assert canvas._mode == "resize"
    for index in range(1, steps + 1):
        target = _handle_target(canvas, handle, 1 + (factor - 1) * index / steps, bounds)
        _mouse(canvas, QMouseEvent.MouseMove, target)
    _mouse(canvas, QMouseEvent.MouseButtonRelease, target)


def _members(canvas):
    return [*canvas.board.placements, *canvas.board.texts]


def _geometry(canvas):
    return [
        (item.x_mm, item.y_mm,
         (item.width_mm, item.height_mm) if isinstance(item, ImagePlacement) else (item.size_mm,))
        for item in _members(canvas)
    ]


@pytest.mark.parametrize("handle", ["left", "right", "top", "bottom"])
def test_every_group_handle_preserves_ratio_spacing_and_the_opposite_edge(canvas, handle):
    before_bounds = canvas.group_bounds()
    before = _geometry(canvas)
    layers = [item.layer for item in _members(canvas)]
    rotations = [item.rotation_deg for item in _members(canvas)]

    _resize(canvas, handle, 1.5)

    after_bounds = canvas.group_bounds()
    x0, y0, x1, y1 = before_bounds
    ax0, ay0, ax1, ay1 = after_bounds
    assert (ax1 - ax0, ay1 - ay0) == pytest.approx(((x1 - x0) * 1.5, (y1 - y0) * 1.5))
    if handle in ("left", "right"):
        assert (ay0 + ay1) / 2 == pytest.approx((y0 + y1) / 2)
        assert (ax1 if handle == "left" else ax0) == pytest.approx(x1 if handle == "left" else x0)
    else:
        assert (ax0 + ax1) / 2 == pytest.approx((x0 + x1) / 2)
        assert (ay1 if handle == "bottom" else ay0) == pytest.approx(y1 if handle == "bottom" else y0)
    after = _geometry(canvas)
    for (bx, by, sizes), (ax, ay, after_sizes) in zip(before, after):
        assert after_sizes == pytest.approx(tuple(size * 1.5 for size in sizes))
        assert ax - after[0][0] == pytest.approx((bx - before[0][0]) * 1.5)
        assert ay - after[0][1] == pytest.approx((by - before[0][1]) * 1.5)
    assert [item.layer for item in _members(canvas)] == layers
    assert [item.rotation_deg for item in _members(canvas)] == rotations


def test_resize_from_a_text_member_uses_the_original_gesture_geometry(canvas):
    canvas.select(canvas.board.texts[0])
    before = _geometry(canvas)
    bounds = canvas.group_bounds()
    cx, cy = (bounds[0] + bounds[2]) / 2, (bounds[1] + bounds[3]) / 2
    _mouse(canvas, QMouseEvent.MouseButtonPress, canvas.handle_centres()["right"])
    for factor in (1.05, 1.1, 1.4, 1.8, 2.1, 1.3, 1.7, 1.5):
        target = _handle_target(canvas, "right", factor, bounds)
        _mouse(canvas, QMouseEvent.MouseMove, target)
    _mouse(canvas, QMouseEvent.MouseButtonRelease, target)

    for (bx, by, sizes), (ax, ay, after_sizes) in zip(before, _geometry(canvas)):
        assert ax == pytest.approx(bounds[0] + (bx - bounds[0]) * 1.5)
        assert ay == pytest.approx(cy + (by - cy) * 1.5)
        assert after_sizes == pytest.approx(tuple(size * 1.5 for size in sizes))
    assert canvas.history.depth == 1


def test_one_undo_restores_a_whole_resize_gesture(canvas):
    before = board_to_dict(canvas.board)
    _resize(canvas, "bottom", 1.8, steps=25)
    assert canvas.history.depth == 1

    assert canvas.undo()

    assert board_to_dict(canvas.board) == before
    assert canvas.history.depth == 0


def test_two_immediate_resize_gestures_are_undone_separately(canvas):
    initial = board_to_dict(canvas.board)
    _resize(canvas, "right", 1.2, steps=3)
    first_resize = board_to_dict(canvas.board)
    _resize(canvas, "top", 1.3, steps=3)
    assert canvas.history.depth == 2

    assert canvas.undo()
    assert board_to_dict(canvas.board) == first_resize
    assert canvas.undo()
    assert board_to_dict(canvas.board) == initial
    assert canvas.history.depth == 0


def test_two_immediate_move_gestures_are_undone_separately(canvas):
    initial = board_to_dict(canvas.board)
    first_move = None
    for index, delta in enumerate((QPointF(21, -11), QPointF(-13, 19))):
        start = canvas.to_screen(canvas.selected.x_mm, canvas.selected.y_mm)
        _mouse(canvas, QMouseEvent.MouseButtonPress, start)
        _mouse(canvas, QMouseEvent.MouseMove, start + delta)
        _mouse(canvas, QMouseEvent.MouseButtonRelease, start + delta)
        if index == 0:
            first_move = board_to_dict(canvas.board)
    assert canvas.history.depth == 2

    assert canvas.undo()
    assert board_to_dict(canvas.board) == first_move
    assert canvas.undo()
    assert board_to_dict(canvas.board) == initial
    assert canvas.history.depth == 0


def test_hidden_layer_members_scale_and_move_with_visible_members(canvas):
    hidden = canvas.board.placements[1]
    canvas.board.layers.set_visible(hidden.layer_key, False)
    before = _geometry(canvas)
    _resize(canvas, "left", 2)
    after_resize = _geometry(canvas)
    assert (hidden.width_mm, hidden.height_mm) == pytest.approx((12, 20))
    start = canvas.to_screen(canvas.selected.x_mm, canvas.selected.y_mm)
    target = start + QPointF(43, -29)
    _mouse(canvas, QMouseEvent.MouseButtonPress, start)
    _mouse(canvas, QMouseEvent.MouseMove, target)
    _mouse(canvas, QMouseEvent.MouseButtonRelease, target)

    after_move = _geometry(canvas)
    for (sx, sy, _), (mx, my, _) in zip(after_resize, after_move):
        assert mx - sx == pytest.approx(43 / canvas._px_per_mm)
        assert my - sy == pytest.approx(29 / canvas._px_per_mm)
    for (bx, by, _), (mx, my, _) in zip(before, after_move):
        assert mx - after_move[0][0] == pytest.approx((bx - before[0][0]) * 2)
        assert my - after_move[0][1] == pytest.approx((by - before[0][1]) * 2)
    assert not canvas.board.layers.is_visible(hidden.layer_key)


def test_ungrouping_restores_independent_nonuniform_image_resize(canvas):
    first = canvas.board.placements[0]
    before = _geometry(canvas)
    assert canvas.ungroup_selection()
    assert canvas.selected_group() is None
    assert canvas.extra_selection == []
    start = canvas.handle_centres()["right"]
    target = canvas.to_screen(first.x_mm + first.width_mm * 1.5, first.y_mm)
    _mouse(canvas, QMouseEvent.MouseButtonPress, start)
    _mouse(canvas, QMouseEvent.MouseMove, target)
    _mouse(canvas, QMouseEvent.MouseButtonRelease, target)

    assert first.width_mm == pytest.approx(before[0][2][0] * 2)
    assert first.height_mm == before[0][2][1]
    assert _geometry(canvas)[1:] == before[1:]


@pytest.mark.parametrize("handle", ["left", "right", "top", "bottom"])
def test_clicking_a_group_handle_without_dragging_is_not_an_edit(canvas, handle):
    before = board_to_dict(canvas.board)
    point = canvas.handle_centres()[handle]
    _mouse(canvas, QMouseEvent.MouseButtonPress, point)
    _mouse(canvas, QMouseEvent.MouseButtonRelease, point)
    assert board_to_dict(canvas.board) == before
    assert canvas.history.depth == 0
