"""A group uses one similarity transform for every member and its spacing."""

from __future__ import annotations

import math

import pytest

from pcbart.artboard import ImagePlacement, TextElement
from pcbart.group_transform import apply_transform, selection_bounds, snapshot


def test_transform_scales_sizes_and_spacing_across_layers():
    a = ImagePlacement(
        x_mm=-12, y_mm=9, width_mm=8, height_mm=6,
        layer="顶层丝印层", rotation_deg=35, keep_aspect=False,
        element_id="one", source_window=(0.1, 0.2, 0.8, 0.9), region="figure",
    )
    b = ImagePlacement(
        x_mm=18, y_mm=-11, width_mm=3, height_mm=14,
        layer="底层", element_id="two", flip_horizontal=True,
    )
    apply_transform(snapshot([a, b]), scale=2.5, origin=(2, -1), offset=(-3, 4))
    assert (a.x_mm, a.y_mm, a.width_mm, a.height_mm) == pytest.approx((-36, 28, 20, 15))
    assert (b.x_mm, b.y_mm, b.width_mm, b.height_mm) == pytest.approx((39, -22, 7.5, 35))
    assert (b.x_mm - a.x_mm, b.y_mm - a.y_mm) == pytest.approx((75, -50))
    assert (a.layer, b.layer) == ("顶层丝印层", "底层")
    assert (a.element_id, b.element_id) == ("one", "two")
    assert (a.rotation_deg, a.keep_aspect, b.flip_horizontal) == (35, False, True)
    assert a.source_window == (0.1, 0.2, 0.8, 0.9)
    assert a.region == "figure"


def test_snapshot_is_reused_without_compounding_and_deduplicates_by_identity():
    a = ImagePlacement(x_mm=3, y_mm=-2, width_mm=8, height_mm=4)
    b = ImagePlacement(x_mm=3, y_mm=-2, width_mm=8, height_mm=4)
    original = snapshot([a, a, b])
    assert len(original) == 2
    apply_transform(original, scale=3)
    apply_transform(original, scale=0.5, offset=(2, 7))
    assert (a.x_mm, a.y_mm, a.width_mm, a.height_mm) == (3.5, 6, 4, 2)
    assert (b.x_mm, b.y_mm, b.width_mm, b.height_mm) == (3.5, 6, 4, 2)


def test_translation_does_not_change_dimensions():
    image = ImagePlacement(x_mm=4, y_mm=7, width_mm=9, height_mm=11)
    text = TextElement(text="ABC", x_mm=-3, y_mm=2, size_mm=1.7, rotation_deg=90)
    apply_transform(snapshot([image, text]), offset=(-4, 12))
    assert (image.x_mm, image.y_mm, image.width_mm, image.height_mm) == (0, 19, 9, 11)
    assert (text.x_mm, text.y_mm, text.size_mm, text.rotation_deg) == (-7, 14, 1.7, 90)


def test_image_bounds_include_rotation():
    image = ImagePlacement(x_mm=2, y_mm=-4, width_mm=8, height_mm=2, rotation_deg=90)
    assert selection_bounds([image]) == pytest.approx((1, -8, 3, 0))
    image.rotation_deg = 45
    half = 5 / math.sqrt(2)
    assert selection_bounds([image]) == pytest.approx((2 - half, -4 - half, 2 + half, -4 + half))


def test_text_bounds_use_the_exporters_font_and_line_box_anchor():
    from pcbart.text_render import render_text_mask

    rendered = render_text_mask("AgW", size_mm=1, px_per_mm=256)
    if rendered is None:
        pytest.skip("No font capable of rendering Latin text")
    text = TextElement(text="AgW", x_mm=5, y_mm=2, size_mm=3, rotation_deg=90)
    cx, cy = rendered.centre_mm
    width, height = rendered.size_mm
    assert selection_bounds([text]) == pytest.approx((
        5 - (cy + height / 2) * 3,
        2 + (cx - width / 2) * 3,
        5 - (cy - height / 2) * 3,
        2 + (cx + width / 2) * 3,
    ))


def test_text_tokens_are_resolved_before_measuring():
    token = TextElement(text="{代号}-{编号}", size_mm=2)
    expected = TextElement(text="Test-A001", size_mm=2)
    assert selection_bounds([token], name="Test", number="A001") == pytest.approx(
        selection_bounds([expected])
    )


def test_missing_font_fallback_still_scales_small_resolved_text(monkeypatch):
    import pcbart.group_transform as geometry

    monkeypatch.setattr(geometry, "_text_box", lambda *args: None)
    text = TextElement(text="{编号}", size_mm=0.02, rotation_deg=90)
    before = selection_bounds([text], number="A1")
    assert before == pytest.approx((-0.02, 0, 0, 0.0248))
    apply_transform(snapshot([text]), scale=0.5)
    assert selection_bounds([text], number="A1") == pytest.approx(
        tuple(value * 0.5 for value in before)
    )


def test_text_and_image_extents_scale_together_about_a_fixed_corner():
    image = ImagePlacement(x_mm=-8, y_mm=4, width_mm=5, height_mm=8, rotation_deg=17)
    text = TextElement(text="Title", x_mm=8, y_mm=-5, size_mm=2, rotation_deg=-30)
    elements = [image, text]
    before = selection_bounds(elements)
    origin = before[:2]
    apply_transform(snapshot(elements), scale=1.8, origin=origin)
    after = selection_bounds(elements)
    assert after == pytest.approx((
        before[0], before[1],
        before[0] + (before[2] - before[0]) * 1.8,
        before[1] + (before[3] - before[1]) * 1.8,
    ))
    assert text.size_mm == pytest.approx(3.6)


@pytest.mark.parametrize("scale", [0, -1, float("inf"), float("nan")])
def test_invalid_scale_is_rejected_before_changing_any_member(scale):
    image = ImagePlacement(x_mm=8, width_mm=6)
    original = snapshot([image])
    with pytest.raises(ValueError, match="scale"):
        apply_transform(original, scale=scale)
    assert snapshot([image]) == original


@pytest.mark.parametrize("key", ["origin", "offset"])
def test_nonfinite_coordinates_are_rejected_without_mutation(key):
    image = ImagePlacement(x_mm=8, width_mm=6)
    original = snapshot([image])
    with pytest.raises(ValueError, match="finite"):
        apply_transform(original, **{key: (float("nan"), 0)})
    assert snapshot([image]) == original


def test_empty_group_and_unsupported_members():
    assert selection_bounds([]) is None
    assert snapshot([]) == ()
    apply_transform(())
    with pytest.raises(TypeError):
        snapshot([object()])
