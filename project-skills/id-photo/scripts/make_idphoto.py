import argparse
import os

from PIL import Image

import specs
from crop_and_resize import crop_by_face, crop_to_ratio, draw_measure_grid, find_subject_bbox, resize_to_spec
from cutout import cutout_auto
from layout_sheet import SHEETS, make_sheet

BG_COLORS = {"white": (255, 255, 255), "blue": (67, 142, 219), "red": (215, 0, 15), "light_grey": (240, 240, 240), "light_blue": (200, 220, 240)}


def make_idphoto(src, spec_id, out_dir, bg=None, sheets=("5inch", "6inch"),
                 face_mm=None, chin_px=None, head_top_px=None, top_margin_mm=3.0):
    spec = specs.get_spec(spec_id)
    os.makedirs(out_dir, exist_ok=True)

    if not os.path.isfile(src):
        raise FileNotFoundError(f"源图不存在: {src}")
    img = Image.open(src).convert("RGB")
    if bg is not None:
        img = cutout_auto(img, BG_COLORS[bg])

    face_mm = face_mm if face_mm is not None else spec.get("faceMm")
    if face_mm is not None and chin_px is None:
        raise ValueError(f"规格 {spec['id']} 要求按脸高裁切（faceMm={face_mm}），请用 --chin 指定下巴像素 y")
    if face_mm is None and chin_px is not None:
        raise ValueError("--chin 需配合 --face-mm 或含 faceMm 的规格使用")
    if face_mm is not None:
        if head_top_px is None:
            head_top_px = find_subject_bbox(img)[1]
        img = crop_by_face(img, tuple(spec["px"]), face_mm, spec["dpi"],
                           head_top_px, chin_px, top_margin_mm=top_margin_mm)
    else:
        # 用 px 比例裁切（px 为最终输出尺寸；避免个别规格 mm 与 px 比例不一致时被拉伸）
        img = crop_to_ratio(img, tuple(spec["px"]))
    img = resize_to_spec(img, tuple(spec["px"]))

    base = os.path.splitext(os.path.basename(src))[0]
    result = {}

    single = os.path.join(out_dir, f"{base}_{spec['id']}.png")
    img.save(single, dpi=(spec["dpi"], spec["dpi"]))
    result["single"] = single

    for sheet_key in sheets:
        sheet = make_sheet(img, sheet_key)
        path = os.path.join(out_dir, f"{base}_{spec['id']}_{sheet_key}.png")
        sheet.save(path, dpi=(300, 300))
        result[f"sheet_{sheet_key}"] = path

    return result


def main():
    parser = argparse.ArgumentParser(description="证件照生成器")
    parser.add_argument("--src", required=True, help="源图路径")
    parser.add_argument("--spec", default=None, help="规格 id 或别名，如 xiaotwo / 小二寸")
    default_out = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "assets", "generated"))
    parser.add_argument("--out", default=default_out)
    parser.add_argument("--bg", choices=list(BG_COLORS), default=None)
    parser.add_argument("--sheets", default="5inch,6inch")
    parser.add_argument("--chin", type=int, default=None, help="下巴最下缘的像素 y（原图坐标）；faceMm 规格必填")
    parser.add_argument("--face-mm", type=float, default=None, help="覆盖规格的头顶至下巴毫米数")
    parser.add_argument("--head-top", type=int, default=None, help="头顶像素 y；默认自动探测")
    parser.add_argument("--top-margin-mm", type=float, default=3.0, help="头顶留白毫米数（默认 3mm）")
    parser.add_argument("--measure", action="store_true", help="生成带标尺的 *_measure.png 用于量头顶/下巴坐标")
    args = parser.parse_args()

    if args.measure:
        img = Image.open(args.src).convert("RGB")
        path = os.path.splitext(args.src)[0] + "_measure.png"
        draw_measure_grid(img).save(path)
        print(f"measure: {path}")
        return

    if not args.spec:
        parser.error("--spec 是必填项（仅 --measure 时可不填）")

    sheets = tuple(s for s in args.sheets.split(",") if s in SHEETS)
    result = make_idphoto(args.src, args.spec, args.out, bg=args.bg, sheets=sheets,
                          face_mm=args.face_mm, chin_px=args.chin,
                          head_top_px=args.head_top, top_margin_mm=args.top_margin_mm)
    for k, v in result.items():
        print(f"{k}: {v}")


if __name__ == "__main__":
    main()
