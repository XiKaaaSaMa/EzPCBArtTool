"""The group inspector edits the same whole group as a canvas gesture."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from gui_mockup import (  # noqa: E402
    BoardSetupPanel, TemplateContentPanel, activate_project, build_window,
    new_project_tab, show_layers,
)
from pcbart.artboard import (  # noqa: E402
    IRREGULAR_BASES, SHAPE_CHOICES, ImagePlacement, IrregularBase, OutlineShape,
    TextElement,
)
from pcbart.design_layers import layer  # noqa: E402


@pytest.fixture(scope="module")
def app():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(app):
    widget = build_window()
    board = widget.design_canvas.board
    board.placements.clear()
    board.texts.clear()
    board.groups.clear()
    board.add_placement(ImagePlacement(
        x_mm=-10.0, y_mm=2.123456, width_mm=10.0, height_mm=10.0,
        layer=layer("top_silk").name,
    ))
    board.add_placement(ImagePlacement(
        x_mm=20.0, y_mm=2.123456, width_mm=20.0, height_mm=20.0,
        layer=layer("bottom_copper").name,
    ))
    board.make_group(board.placements, name="图案与铜层")
    widget.design_canvas.history.reset(board)
    widget.design_canvas.select(board.placements[0])
    yield widget
    widget.hide()


def test_either_member_opens_the_group_inspector(window):
    canvas = window.design_canvas
    canvas.select(canvas.board.placements[1])

    assert not window.group_inspector_area.isHidden()
    assert window.inspector_area.isHidden()
    assert window.layer_area.isHidden()
    assert window.group_inspector.name_label.text() == "图案与铜层"
    assert window.group_inspector.members_label.text() == "2 个元素 · 2 个图层"
    assert layer("bottom_copper").name in window.group_inspector.layers_label.text()
    assert window.group_inspector.width_spin.value() == pytest.approx(45.0)
    assert window.group_inspector.height_spin.value() == pytest.approx(20.0)
    assert window.group_inspector.aspect_check.isChecked()
    assert not window.group_inspector.aspect_check.isEnabled()


def test_position_field_moves_every_member_and_preserves_the_other_axis(window):
    canvas = window.design_canvas
    first, second = canvas.board.placements
    layers = (first.layer, second.layer)

    window.group_inspector.x_spin.setValue(17.5)

    assert (first.x_mm, second.x_mm) == pytest.approx((0.0, 30.0))
    assert (first.y_mm, second.y_mm) == pytest.approx((2.123456, 2.123456))
    assert (first.layer, second.layer) == layers
    assert canvas.history.depth == 1


@pytest.mark.parametrize("field, value", [("width_spin", 90.0), ("height_spin", 40.0)])
def test_editing_either_dimension_scales_the_layout_uniformly(window, field, value):
    canvas = window.design_canvas
    first, second = canvas.board.placements

    getattr(window.group_inspector, field).setValue(value)

    assert (first.width_mm, first.height_mm) == pytest.approx((20.0, 20.0))
    assert (second.width_mm, second.height_mm) == pytest.approx((40.0, 40.0))
    assert second.x_mm - first.x_mm == pytest.approx(60.0)
    assert (first.y_mm, second.y_mm) == pytest.approx((2.123456, 2.123456))
    assert window.group_inspector.width_spin.value() == pytest.approx(90.0)
    assert window.group_inspector.height_spin.value() == pytest.approx(40.0)
    assert canvas.history.depth == 1


def test_centre_button_centres_the_group_without_stacking_its_members(window):
    canvas = window.design_canvas
    first, second = canvas.board.placements

    window.group_inspector.centre_button.click()

    assert (first.x_mm, second.x_mm) == pytest.approx((-17.5, 12.5))
    assert (first.y_mm, second.y_mm) == pytest.approx((0.0, 0.0))
    assert window.group_inspector.x_spin.value() == pytest.approx(0.0)
    assert window.group_inspector.y_spin.value() == pytest.approx(0.0)


def test_undo_refreshes_the_group_fields_without_recording_another_edit(window):
    canvas = window.design_canvas
    window.group_inspector.width_spin.setValue(90.0)
    assert canvas.undo()

    assert not window.group_inspector_area.isHidden()
    assert window.group_inspector.width_spin.value() == pytest.approx(45.0)
    assert window.group_inspector.height_spin.value() == pytest.approx(20.0)
    assert canvas.history.depth == 0
    assert canvas.board.placements[0].width_mm == pytest.approx(10.0)


def test_ungroup_button_returns_to_individual_properties_and_can_be_undone(window):
    canvas = window.design_canvas
    window.group_inspector.ungroup_button.click()

    assert canvas.board.groups == []
    assert window.group_inspector_area.isHidden()
    assert not window.inspector_area.isHidden()
    assert len(canvas.board.placements) == 2

    assert canvas.undo()
    assert len(canvas.board.groups) == 1
    assert not window.group_inspector_area.isHidden()
    assert window.inspector_area.isHidden()


def test_new_tab_clears_the_group_binding_and_returning_rebinds_it(window):
    canvas = window.design_canvas
    original = canvas.board
    before = [(p.x_mm, p.width_mm) for p in original.placements]
    canvas.extra_selection = [original.placements[1]]
    new_project_tab(window)

    assert window.group_inspector_area.isHidden()
    assert window.group_inspector.name_label.text() == "未选择"
    assert canvas.extra_selection == []
    assert canvas._drag_targets() == []
    window.group_inspector.width_spin.setValue(999.0)
    assert [(p.x_mm, p.width_mm) for p in original.placements] == before

    activate_project(window, 0)
    canvas.select(original.placements[1])
    assert not window.group_inspector_area.isHidden()
    assert window.group_inspector.width_spin.value() == pytest.approx(45.0)


def test_text_members_open_the_group_inspector_and_scale_with_the_image(window):
    canvas = window.design_canvas
    text = TextElement(text="PCB", x_mm=35.0, y_mm=0.0, size_mm=2.0)
    canvas.board.texts.append(text)
    group = canvas.board.make_group([canvas.board.placements[0], text], "图文")
    canvas.history.reset(canvas.board)
    canvas.select(text)

    assert not window.group_inspector_area.isHidden()
    assert window.group_inspector.name_label.text() == "图文"
    before_width = window.group_inspector.width_spin.value()
    window.group_inspector.width_spin.setValue(before_width * 2.0)

    assert text.size_mm == pytest.approx(4.0, rel=0.0001)
    assert canvas.board.group_of(text) is group


def test_fit_to_board_menu_keeps_the_group_layout(window):
    canvas = window.design_canvas
    first, second = canvas.board.placements
    initial_ratio = (second.x_mm - first.x_mm) / first.width_mm
    for action in window.menuBar().actions():
        menu = action.menu()
        if menu is None or action.text() != "编辑":
            continue
        for item in menu.actions():
            if item.text() == "按板框缩放":
                item.trigger()
                break
        else:
            pytest.fail("编辑菜单缺少按板框缩放")
        break
    else:
        pytest.fail("缺少编辑菜单")

    assert (second.x_mm - first.x_mm) / first.width_mm == pytest.approx(initial_ratio)
    assert canvas.history.depth == 1


def test_grouped_text_geometry_is_locked_but_content_and_layer_remain_editable(window):
    canvas = window.design_canvas
    text = TextElement(text="PCB", x_mm=35.123456, y_mm=8.345678, size_mm=2.123456)
    canvas.board.texts.append(text)
    canvas.board.make_group([canvas.board.placements[0], text])
    panel = TemplateContentPanel(window, canvas.board, canvas)
    panel.text_list.setCurrentRow(0)
    geometry = (text.x_mm, text.y_mm, text.size_mm, text.rotation_deg)

    for field in (panel.text_x, panel.text_y, panel.text_size, panel.text_rotation):
        assert not field.isEnabled()
        field.blockSignals(True)
        field.setValue(99.0)
        field.blockSignals(False)
    assert panel.text_edit.isEnabled()
    assert panel.text_layer.isEnabled()
    panel.text_layer.setCurrentText(layer("bottom_mask").name)
    panel._on_text_changed("PCB ART")

    assert (text.x_mm, text.y_mm, text.size_mm, text.rotation_deg) == geometry
    assert text.layer == layer("bottom_mask").name
    assert text.text == "PCB ART"


def test_grouped_text_rechecks_membership_even_when_a_control_was_left_enabled(window):
    canvas = window.design_canvas
    text = TextElement(text="PCB", x_mm=35.0, y_mm=0.0, size_mm=2.0)
    canvas.board.texts.append(text)
    panel = TemplateContentPanel(window, canvas.board, canvas)
    assert panel.text_x.isEnabled()
    group = canvas.board.make_group([canvas.board.placements[0], text])

    panel.text_x.setValue(100.0)

    assert text.x_mm == pytest.approx(35.0)
    assert not panel.text_x.isEnabled()
    canvas.board.dissolve_group(group)
    canvas.document_changed.emit()
    assert panel.text_x.isEnabled()
    panel.text_x.setValue(50.0)
    assert text.x_mm == pytest.approx(50.0)


def test_text_panel_follows_group_transforms_and_membership_changes(window):
    canvas = window.design_canvas
    text = TextElement(text="PCB", x_mm=35.0, y_mm=0.0, size_mm=2.0)
    canvas.board.texts.append(text)
    panel = TemplateContentPanel(window, canvas.board, canvas)
    canvas.select(canvas.board.placements[0])
    canvas.extra_selection = [text]
    canvas.group_selection()

    assert not panel.text_size.isEnabled()
    canvas.scale_group(2.0)
    assert panel.text_size.value() == pytest.approx(4.0)
    assert panel.text_x.value() == pytest.approx(text.x_mm, abs=0.0005)
    canvas.ungroup_selection()
    assert panel.text_size.isEnabled()


@pytest.mark.parametrize("with_image", [True, False])
def test_edit_menu_disables_flip_for_groups_containing_text(window, with_image):
    canvas = window.design_canvas
    text = TextElement(text="PCB")
    canvas.board.texts.append(text)
    other = canvas.board.placements[0] if with_image else TextElement(text="ART")
    if not with_image:
        canvas.board.texts.append(other)
    canvas.board.make_group([other, text])
    canvas.select(other)

    for action in window.menuBar().actions():
        if action.text() == "编辑":
            entries = {entry.text(): entry for entry in action.menu().actions()}
            assert not entries["水平翻转"].isEnabled()
            assert not entries["垂直翻转"].isEnabled()
            assert entries["旋转 90°"].isEnabled()
            break
    else:
        pytest.fail("缺少编辑菜单")


def test_board_setup_cannot_resize_one_group_member(window):
    canvas = window.design_canvas
    panel = BoardSetupPanel(window, canvas.board, canvas)
    image = canvas.board.image
    before = (image.width_mm, image.height_mm, image.keep_aspect)

    for field in (panel.image_width_spin, panel.image_height_spin, panel.image_aspect_check):
        assert not field.isEnabled()
    panel.image_width_spin.setValue(100.0)
    panel.image_height_spin.setValue(70.0)
    panel.image_aspect_check.setChecked(not image.keep_aspect)

    assert (image.width_mm, image.height_mm, image.keep_aspect) == before
    canvas.ungroup_selection()
    assert panel.image_width_spin.isEnabled()


def test_irregular_board_controls_cannot_move_or_resize_one_group_member(window):
    canvas = window.design_canvas
    panel = BoardSetupPanel(window, canvas.board, canvas)
    image = canvas.board.image
    before = (image.x_mm, image.y_mm, image.width_mm, image.height_mm)
    panel.shape_combo.setCurrentIndex(SHAPE_CHOICES.index(OutlineShape.IRREGULAR))
    panel.width_spin.setValue(100.0)
    panel.height_spin.setValue(70.0)
    assert not panel.width_spin.isEnabled()
    assert not panel.height_spin.isEnabled()

    panel.base_combo.setCurrentIndex(IRREGULAR_BASES.index(IrregularBase.RECT))
    assert not panel.image_x_slider.isEnabled()
    panel.image_x_slider.setValue(90)

    assert (image.x_mm, image.y_mm, image.width_mm, image.height_mm) == before


def test_showing_layers_preserves_the_whole_multi_selection(window):
    canvas = window.design_canvas
    canvas.extra_selection = [canvas.board.placements[1]]
    show_layers(window, focus=False)

    assert canvas.selected is canvas.board.placements[0]
    assert canvas.extra_selection == [canvas.board.placements[1]]
    assert len(canvas._drag_targets()) == 2
    assert window.group_inspector_area.isHidden()
