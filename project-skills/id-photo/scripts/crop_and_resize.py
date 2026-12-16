import numpy as np
from PIL import Image, ImageDraw, ImageFont


def find_subject_bbox(img, tol=30, y_min=None, y_max=None):
    arr = np.asarray(img.convert("RGB")).astype(np.int32)
    # 用顶部两角估计背景色，再按颜色距离判定前景（适配非白/彩色背景）
    c = 10
    corners = np.concatenate([arr[:c, :c].reshape(-1, 3), arr[:c, -c:].reshape(-1, 3)], axis=0)
    bg = corners.mean(axis=0)
    dist = np.sqrt(((arr - bg) ** 2).sum(axis=2))
    mask = dist > tol
    if y_min is not None or y_max is not None:
        rows = np.zeros_like(mask)
        lo = 0 if y_min is None else max(0, int(y_min))
        hi = mask.shape[0] if y_max is None else min(mask.shape[0], int(y_max))
        rows[lo:hi] = mask[lo:hi]
        mask = rows
    ys, xs = np.where(mask)
    if len(xs) == 0:
        return (0, 0, img.width - 1, img.height - 1)
    return (int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max()))


def crop_to_ratio(img, ratio, head_margin=0.08):
    rw, rh = ratio
    W, H = img.size
    x0, y0, x1, _y1 = find_subject_bbox(img)
    cx = (x0 + x1) / 2
    target = rw / rh

    crop_w = W
    crop_h = crop_w / target
    if crop_h > H:
        crop_h = H
        crop_w = crop_h * target

    top = y0 - head_margin * crop_h
    top = max(0, min(top, H - crop_h))
    left = cx - crop_w / 2
    left = max(0, min(left, W - crop_w))

    return img.crop((round(left), round(top), round(left + crop_w), round(top + crop_h)))


def resize_to_spec(img, px):
    return img.resize((int(px[0]), int(px[1])), Image.LANCZOS)


def face_crop_box(px, face_mm, dpi, head_top_px, chin_px, center_x, top_margin_mm=3.0):
    """返回未取整的浮点裁切框 (left, top, crop_w, crop_h)。"""
    if chin_px <= head_top_px:
        raise ValueError(f"chin 必须大于 head_top: {chin_px} <= {head_top_px}")
    face_px = face_mm / 25.4 * dpi
    scale = face_px / (chin_px - head_top_px)
    crop_w = px[0] / scale
    crop_h = px[1] / scale
    top = head_top_px - (top_margin_mm / 25.4 * dpi) / scale
    left = center_x - crop_w / 2
    return (left, top, crop_w, crop_h)


def crop_box_with_pad(img, left, top, crop_w, crop_h, bg=(255, 255, 255)):
    W, H = img.size
    pad_l = max(0, -left)
    pad_t = max(0, -top)
    pad_r = max(0, left + crop_w - W)
    pad_b = max(0, top + crop_h - H)
    if pad_l or pad_t or pad_r or pad_b:
        canvas = Image.new("RGB", (int(W + pad_l + pad_r) + 1, int(H + pad_t + pad_b) + 1), bg)
        canvas.paste(img, (int(pad_l), int(pad_t)))
        left += pad_l
        top += pad_t
        img = canvas
    box = (round(left), round(top), round(left) + int(round(crop_w)), round(top) + int(round(crop_h)))
    return img.crop(box)


def crop_by_face(img, px, face_mm, dpi, head_top_px, chin_px, top_margin_mm=3.0, center_x=None):
    """脸部像素高度 = face_mm/25.4*dpi；chin_px 必须人工提供。"""
    if center_x is None:
        x0, _, x1, _ = find_subject_bbox(img, y_min=head_top_px, y_max=chin_px)
        center_x = (x0 + x1) / 2
    left, top, crop_w, crop_h = face_crop_box(px, face_mm, dpi, head_top_px, chin_px, center_x, top_margin_mm)
    return crop_box_with_pad(img, left, top, crop_w, crop_h)


def draw_measure_grid(img, step=50):
    out = img.copy()
    d = ImageDraw.Draw(out)
    try:
        font = ImageFont.truetype("arial.ttf", 16)
    except OSError:
        font = ImageFont.load_default()
    for y in range(0, out.height, step):
        major = y % (step * 2) == 0
        d.line([(0, y), (out.width, y)], fill=(255, 0, 0) if major else (0, 150, 255), width=1)
        if major:
            d.text((2, y + 1), str(y), fill=(200, 0, 0), font=font)
    for x in range(0, out.width, step):
        d.line([(x, 0), (x, out.height)], fill=(190, 190, 190), width=1)
    return out
