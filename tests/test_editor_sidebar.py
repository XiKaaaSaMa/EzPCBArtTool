"""Editor-style sidebar navigation keeps document selection and edits intact."""
import pytest

pytest.importorskip('PySide6')
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from pcbart.artboard import ImagePlacement
from pcbart.design_layers import LAYER_KEYS
from tools.gui_mockup import build_window


@pytest.fixture
def window():
    app = QApplication.instance() or QApplication([])
    window = build_window()
    window.setAttribute(Qt.WA_DontShowOnScreen)
    window.resize(1400, 900)
    window.show()
    app.processEvents()
    yield window
    window.hide()


def test_sidebar_only_has_layer_and_property_tabs(window):
    assert tuple(window.sidebar_buttons) == ('layers', 'properties')
    assert tuple(window.layer_panel._rows) == LAYER_KEYS
    assert all(row.height() == 24 for row in window.layer_panel._rows.values())


def test_tabs_preserve_selection_and_show_correct_page(window):
    canvas = window.design_canvas
    item = ImagePlacement(width_mm=20, height_mm=30)
    canvas.board.add_placement(item)
    canvas.history.reset(canvas.board)
    canvas.select(item)
    assert window.sidebar_page == 'properties'
    QTest.mouseClick(window.sidebar_buttons['layers'], Qt.LeftButton)
    assert window.layer_area.isVisible()
    assert canvas.selected is item
    QTest.mouseClick(window.sidebar_buttons['properties'], Qt.LeftButton)
    assert window.inspector_area.isVisible()
    assert canvas.selected is item
    window.image_inspector.x_spin.setValue(12)
    assert item.x_mm == 12
    assert canvas.undo()
    assert item.x_mm == 0


def test_empty_property_page_has_no_stale_image_editor(window):
    window.set_sidebar_page('properties')
    assert window.inspector_area.isHidden()
    assert window.group_inspector_area.isHidden()
    assert window.sidebar_buttons['properties'].isChecked()


def test_layer_filter_and_collapsible_groups(window):
    pane = window.layer_panel
    QTest.mouseClick(pane.filter_buttons['copper'], Qt.LeftButton)
    assert {key for key, row in pane._rows.items() if not row.isHidden()} == {
        'top_copper', 'bottom_copper'}
    QTest.mouseClick(pane.filter_buttons['other'], Qt.LeftButton)
    assert pane._rows['top_copper'].isHidden()
    assert not pane._rows['outline'].isHidden()
    QTest.mouseClick(pane.filter_buttons['all'], Qt.LeftButton)
    header, body = pane._groups['top']
    QTest.mouseClick(header, Qt.LeftButton)
    assert body.isHidden()
    QTest.mouseClick(header, Qt.LeftButton)
    assert body.isVisible()


def test_current_pencil_is_unique_across_layer_groups(window):
    pane = window.layer_panel
    for key in LAYER_KEYS:
        QTest.mouseClick(pane._radios[key], Qt.LeftButton)
        assert [key for key, radio in pane._radios.items() if radio.isChecked()] == [key]


def test_eye_controls_visibility(window):
    pane = window.layer_panel
    QTest.mouseClick(pane._checks['top_silk'], Qt.LeftButton)
    assert not pane._board.layers.is_visible('top_silk')
    QTest.mouseClick(pane._checks['top_silk'], Qt.LeftButton)
    assert pane._board.layers.is_visible('top_silk')


def test_property_section_collapses_without_changing_values(window):
    item = ImagePlacement(width_mm=20, height_mm=30)
    window.design_canvas.board.add_placement(item)
    window.design_canvas.select(item)
    button = window.image_inspector.section_buttons[0]
    QTest.mouseClick(button, Qt.LeftButton)
    assert not button.isChecked()
    assert not window.image_inspector.x_spin.isVisible()
    assert (item.width_mm, item.height_mm) == (20, 30)
    QTest.mouseClick(button, Qt.LeftButton)
    assert window.image_inspector.x_spin.isVisible()


def test_group_and_all_visibility_controls(window):
    pane = window.layer_panel
    QTest.mouseClick(pane._group_eyes['top'], Qt.LeftButton)
    assert all(not pane._board.layers.is_visible(key) for key in ('top_copper', 'top_silk', 'top_mask'))
    assert pane._board.layers.is_visible('bottom_copper')
    assert not pane.all_eye.isChecked()
    QTest.mouseClick(pane.all_eye, Qt.LeftButton)
    assert all(pane._board.layers.is_visible(key) for key in LAYER_KEYS)
    QTest.mouseClick(pane.all_eye, Qt.LeftButton)
    assert all(not pane._board.layers.is_visible(key) for key in LAYER_KEYS)


def test_narrow_inspector_keeps_fields_inside_scroll_viewport(window):
    canvas = window.design_canvas
    item = ImagePlacement(width_mm=20, height_mm=30)
    canvas.board.add_placement(item)
    canvas.select(item)
    window.editor_sidebar.setFixedWidth(252)
    QApplication.processEvents()
    viewport = window.inspector_area.viewport()
    for field in (window.image_inspector.width_spin, window.image_inspector.x_spin,
                  window.image_inspector.rotation_spin, window.image_inspector.layer_combo):
        assert field.mapTo(viewport, field.rect().topRight()).x() < viewport.width()
