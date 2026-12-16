# -*- coding: utf-8 -*-
"""
从 shapefile 图斑提取保证落在面内的点位，输出经纬度 Excel + 点位 shapefile。

用法:
    python extract_points.py --input 图斑.shp [--outdir 输出目录] [--prefix 文件名前缀]

特性:
- 自动判定坐标系：prj 为 GEOGCS 直接用；prj 为 PROJCS 时用 pyproj 转 WGS84
- 无 prj 时按坐标数值判断（|x|<=180 且 |y|<=90 视为经纬度）
- 用 shapely representative_point 取点，保证落在多边形内部（凹面、多部件、带洞均安全）
- 输出校验列，逐点自检是否在面内
"""
import argparse
import os
import shutil
import sys

import shapefile
from shapely.geometry import shape, Polygon, MultiPolygon
from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, PatternFill


def read_prj(shp_path):
    prj_path = os.path.splitext(shp_path)[0] + ".prj"
    if os.path.exists(prj_path):
        with open(prj_path, "r", encoding="utf-8", errors="ignore") as f:
            return f.read().strip()
    return ""


def detect_crs(prj, bbox):
    """返回 geographic / projected"""
    upper = prj.upper()
    if "PROJCS" in upper:
        return "projected"
    if "GEOGCS" in upper:
        return "geographic"
    if bbox:
        xmin, ymin, xmax, ymax = bbox
        if -180 <= xmin and xmax <= 180 and -90 <= ymin and ymax <= 90:
            return "geographic"
    return "projected"


def make_transformer(prj):
    """投影坐标 -> WGS84 经纬度，需要 pyproj"""
    try:
        from pyproj import CRS, Transformer
    except ImportError:
        print("错误：输入是投影坐标，需要 pyproj。安装：uv pip install pyproj", file=sys.stderr)
        sys.exit(4)
    if not prj:
        print("错误：投影坐标但缺少 .prj，无法确定坐标系", file=sys.stderr)
        sys.exit(4)
    crs = CRS.from_wkt(prj)
    return Transformer.from_crs(crs, "EPSG:4326", always_xy=True)


def field_lookup(fields, *names):
    """按多个候选名称找字段下标（兼容 10 字符截断）"""
    lowered = {f.lower(): i for i, f in enumerate(fields)}
    for n in names:
        if n.lower() in lowered:
            return lowered[n.lower()]
    for n in names:
        for f, i in lowered.items():
            if f.startswith(n.lower()[:8]):
                return i
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True, help="输入 shapefile 路径")
    ap.add_argument("--outdir", default=None, help="输出目录，默认与输入同目录")
    ap.add_argument("--prefix", default=None, help="输出文件名前缀，默认用 shp 文件名")
    args = ap.parse_args()

    shp_path = os.path.abspath(args.input)
    outdir = args.outdir or os.path.dirname(shp_path)
    prefix = args.prefix or os.path.splitext(os.path.basename(shp_path))[0]
    os.makedirs(outdir, exist_ok=True)

    prj = read_prj(shp_path)
    reader = shapefile.Reader(os.path.splitext(shp_path)[0], encoding="utf-8")
    crs_kind = detect_crs(prj, reader.bbox)
    transformer = make_transformer(prj) if crs_kind == "projected" else None
    print(f"坐标系: {crs_kind} | 要素数: {len(reader)} | 外包框: {reader.bbox}")

    fields = [f[0] for f in reader.fields[1:]]
    i_tb = field_lookup(fields, "图斑编号", "图斑编", "TBBH", "XSBH")
    i_county = field_lookup(fields, "县名称", "县名", "QNAME", "XIAN")
    i_area = field_lookup(fields, "面积", "MJ", "Shape_Area")

    def attr(rec, idx):
        if idx is None:
            return ""
        v = rec[idx]
        return "" if v is None else v

    rows = []
    bad = []
    for n, sr in enumerate(reader.iterShapeRecords()):
        geom = shape(sr.shape.__geo_interface__)
        if geom.is_empty:
            bad.append((n, "空几何"))
            continue
        if not geom.is_valid:
            geom = geom.buffer(0)

        if transformer is not None:
            def conv(coords):
                return [transformer.transform(x, y) for x, y in coords]
            if geom.geom_type == "Polygon":
                geom = Polygon(conv(geom.exterior.coords), [conv(r.coords) for r in geom.interiors])
            elif geom.geom_type == "MultiPolygon":
                geom = MultiPolygon([Polygon(conv(p.exterior.coords), [conv(r.coords) for r in p.interiors]) for p in geom.geoms])

        pt = geom.representative_point()
        inside = geom.contains(pt) or geom.touches(pt)
        if not inside:
            bad.append((n, "点在面外"))

        rec = sr.record.as_dict()
        rows.append({
            "序号": n + 1,
            "图斑编号": attr(sr.record, i_tb),
            "县名称": attr(sr.record, i_county),
            "面积": attr(sr.record, i_area),
            "经度": round(pt.x, 8),
            "纬度": round(pt.y, 8),
            "点是否在面内": "是" if inside else "否",
            "原属性": rec,
        })

    # Excel
    xlsx_path = os.path.join(outdir, f"{prefix}_图斑内部点_经纬度.xlsx")
    wb = Workbook()
    ws = wb.active
    ws.title = "图斑内部点"
    base_cols = ["序号", "图斑编号", "县名称", "面积", "经度", "纬度", "点是否在面内"]
    all_fields = []
    for r in rows:
        for k in r["原属性"]:
            if k not in all_fields:
                all_fields.append(k)
    headers = base_cols + [f for f in all_fields if f not in base_cols]
    ws.append(headers)
    for c in ws[1]:
        c.font = Font(bold=True)
        c.fill = PatternFill("solid", fgColor="DDEBF7")
        c.alignment = Alignment(horizontal="center", vertical="center")
    for r in rows:
        line = [r.get(h, "") for h in base_cols] + [r["原属性"].get(h, "") for h in headers[len(base_cols):]]
        ws.append(line)
    for i, h in enumerate(headers, 1):
        width = 16 if h in ("经度", "纬度") else (22 if h in ("图斑编号", "项目名") else 12)
        ws.column_dimensions[ws.cell(1, i).column_letter].width = width
    ws.freeze_panes = "A2"
    wb.save(xlsx_path)

    # 点位 shapefile
    shp_out = os.path.join(outdir, f"{prefix}_图斑内部点")
    w = shapefile.Writer(shp_out, shapeType=shapefile.POINT, encoding="utf-8")
    w.field("TBBIAN", "C", 40)
    w.field("XIAN", "C", 30)
    w.field("LON", "N", 18, 8)
    w.field("LAT", "N", 18, 8)
    for r in rows:
        w.point(r["经度"], r["纬度"])
        w.record(str(r["图斑编号"]), str(r["县名称"]), r["经度"], r["纬度"])
    w.close()
    if prj:
        with open(shp_out + ".prj", "w", encoding="utf-8") as f:
            f.write(prj)
    with open(shp_out + ".cpg", "w", encoding="utf-8") as f:
        f.write("UTF-8")

    print(f"\n生成 {len(rows)} 个点 | 异常: {bad if bad else '无'}")
    print("经度范围:", min(r['经度'] for r in rows), "-", max(r['经度'] for r in rows))
    print("纬度范围:", min(r['纬度'] for r in rows), "-", max(r['纬度'] for r in rows))
    print("Excel:", xlsx_path)
    print("SHP:", shp_out + ".shp")
    if bad:
        sys.exit(5)


if __name__ == "__main__":
    main()
