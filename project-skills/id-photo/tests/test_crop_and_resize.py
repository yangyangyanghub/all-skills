import os
import sys

from PIL import Image

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import crop_and_resize as cr


def make_img():
    im = Image.new("RGB", (300, 400), "white")
    for x in range(100, 200):
        for y in range(50, 300):
            im.putpixel((x, y), (200, 0, 0))
    return im


def test_find_subject_bbox():
    assert cr.find_subject_bbox(make_img()) == (100, 50, 199, 299)


def test_crop_to_ratio_has_target_ratio():
    out = cr.crop_to_ratio(make_img(), (35, 45))
    w, h = out.size
    assert abs(w / h - 35 / 45) < 0.01


def test_resize_to_spec_exact():
    out = cr.resize_to_spec(make_img(), (413, 531))
    assert out.size == (413, 531)


def test_face_crop_box_matches_face_mm():
    _, top, w, h = cr.face_crop_box((402, 461), 28, 300, head_top_px=83, chin_px=818, center_x=645, top_margin_mm=3)
    scale = 461 / h
    face_px = 28 / 25.4 * 300
    assert abs((818 - 83) * scale - face_px) < 0.1
    assert abs((83 - top) * scale - 3 / 25.4 * 300) < 0.1
    assert abs(w / h - 402 / 461) < 1e-6


def test_crop_by_face_keeps_target_ratio():
    out = cr.crop_by_face(make_img(), (402, 461), 28, 300, head_top_px=50, chin_px=299, center_x=150)
    assert abs(out.size[0] / out.size[1] - 402 / 461) < 0.01


def test_face_crop_box_rejects_inverted_face():
    import pytest
    with pytest.raises(ValueError):
        cr.face_crop_box((402, 461), 28, 300, head_top_px=300, chin_px=100, center_x=150)
