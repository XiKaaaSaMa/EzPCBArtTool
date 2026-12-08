"""Real window clicks can select and group coincident cross-layer artwork."""

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from pcbart.artboard import ImagePlacement
from tools.gui_mockup import build_window, show_layers


@pytest.fixture
def window():
    app = QApplication.instance() or QApplication([])
    widget = build_window()
    widget.setAttribute(Qt.WA_DontShowOnScreen)
    widget.resize(1400, 900)
    canvas = widget.design_canvas
    canvas.board.placements[:] = [
        ImagePlacement(path="same.png", width_mm=30, height_mm=40, layer=name)
        for name in ("顶层", "顶层丝印层", "顶层阻焊层")
    ]
    canvas.board.texts.clear()
    canvas.board.groups.clear()
    canvas.select(None)
    widget.show()
    app.processEvents()
    canvas.fit_view()
    yield widget
    widget.hide()


def click(window, *, ctrl=False, point=None):
    canvas = window.design_canvas
    point = point or canvas.to_screen(3, 4).toPoint()
    QTest.mouseClick(canvas, Qt.LeftButton, Qt.ControlModifier if ctrl else Qt.NoModifier, point)
    QApplication.processEvents()
    return point


def test_plain_click_same_screen_position_keeps_selection(window):
    point = click(window)
    selected = window.design_canvas.selected
    click(window, point=point)
    assert window.design_canvas.selected is selected


def test_ctrl_click_reaches_all_coincident_layers_then_group_edits_together(window):
    canvas = window.design_canvas
    click(window)
    click(window, ctrl=True)
    assert len(canvas.selection_set()) == 2
    click(window, ctrl=True)
    assert len(canvas.selection_set()) == 3
    group = canvas.group_selection()
    assert len(canvas.board.group_all_members(group)) == 3
    window.group_inspector.width_spin.setValue(60)
    window.group_inspector.x_spin.setValue(7)
    for item in canvas.board.placements:
        assert (item.x_mm, item.width_mm, item.height_mm) == pytest.approx((7, 60, 80))


def test_ctrl_click_empty_space_keeps_selection(window):
    click(window)
    canvas = window.design_canvas
    selected = canvas.selected
    click(window, ctrl=True, point=canvas.to_screen(40, 40).toPoint())
    assert canvas.selected is selected


def test_layer_panel_can_be_opened_and_changed_without_clearing_selection(window):
    click(window)
    canvas = window.design_canvas
    selected = canvas.selected
    pane = show_layers(window, focus=False)
    QApplication.processEvents()
    assert canvas.selected is selected
    assert window.layer_area.isVisible()
    pane._set_current("top_copper")
    assert canvas.selected is selected


def test_ctrl_first_click_creates_a_primary_selection(window):
    click(window, ctrl=True)
    canvas = window.design_canvas
    assert canvas.selected is canvas.board.placements[-1]
    assert len(canvas.selection_set()) == 1


def test_hidden_overlapping_layer_is_not_added(window):
    canvas = window.design_canvas
    canvas.board.layers.set_visible("top_silk", False)
    click(window)
    click(window, ctrl=True)
    assert len(canvas.selection_set()) == 2
    assert all(item.layer_key != "top_silk" for item in canvas.selection_set())


def test_all_overlapping_objects_selected_ctrl_toggles_topmost_off(window):
    canvas = window.design_canvas
    for _ in range(3):
        click(window, ctrl=True)
    assert len(canvas.selection_set()) == 3
    click(window, ctrl=True)
    assert len(canvas.selection_set()) == 2
    assert all(item is not canvas.board.placements[-1] for item in canvas.selection_set())


def test_plain_empty_click_still_clears_selection(window):
    click(window)
    canvas = window.design_canvas
    click(window, point=canvas.to_screen(40, 40).toPoint())
    assert canvas.selection_set() == []


def test_ctrl_selection_does_not_change_member_geometry(window):
    canvas = window.design_canvas
    before = [(item.x_mm, item.y_mm, item.width_mm, item.height_mm)
              for item in canvas.board.placements]
    for _ in range(3):
        click(window, ctrl=True)
    assert [(item.x_mm, item.y_mm, item.width_mm, item.height_mm)
            for item in canvas.board.placements] == before
